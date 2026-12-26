"""Round 14's tests: the concentration column is interpolated, and says so.

The two that matter: `test_the_midpoint_concentration_is_the_linear_one` (the
arithmetic), and `test_a_gap_in_the_dosing_record_is_not_interpolated_across`
(a straight line drawn through a period nobody recorded is an invented number).
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from cnseeg_audit import dosing, edf


def _pad(text, width):
    raw = text.encode("latin-1")
    return raw[:width].ljust(width, b" ")


def write_edf(path, values, physical_min=-100.0, physical_max=100.0, dig_min=-2048, dig_max=2047,
              record_duration=1.0, n_records=None):
    """One channel, values repeated per record, so sample count is easy to reason about."""
    per_record = len(values)
    n_records = n_records if n_records is not None else 1
    header_bytes = 512
    fixed = b"".join([
        _pad("0", 8), _pad("X X X X", 80), _pad("Startdate 01-JAN-2026", 80),
        _pad("01.01.26", 8), _pad("00.00.00", 8), _pad(str(header_bytes), 8), _pad("", 44),
        _pad(str(n_records), 8), _pad(str(record_duration), 8), _pad("1", 4),
    ])
    block = b"".join([
        _pad("EEG Fpz-Cz", 16), _pad("AgAg", 80), _pad("uV", 8),
        _pad(str(physical_min), 8), _pad(str(physical_max), 8),
        _pad(str(dig_min), 8), _pad(str(dig_max), 8),
        _pad("", 80), _pad(str(per_record), 8), _pad("", 32),
    ])
    import struct
    data = b"".join(struct.pack("<%dh" % per_record, *values) for _ in range(n_records))
    Path(path).write_bytes(fixed + block + data)
    return path


def write_dosing(path, rows):
    text = "time_s,concentration\n" + "\n".join("%s,%s" % row for row in rows) + "\n"
    Path(path).write_text(text)
    return path


def test_the_midpoint_concentration_is_the_linear_one(tmp_path):
    points = write_dosing(tmp_path / "d.csv", [(0, 0.0), (100, 10.0)])
    parsed = dosing.read_dosing(points)
    rows = dosing.build_epochs([1.0] * 400, 4.0, parsed, 40.0, "c1", allow_tail=True)
    assert [row["ce"] for row in rows] == [2.0, 6.0]
    assert [row["t"] for row in rows] == [0.0, 40.0]


def test_a_recording_that_does_not_fill_its_last_epoch_is_refused(tmp_path):
    points = dosing.read_dosing(write_dosing(tmp_path / "d.csv", [(0, 0.0), (200, 10.0)]))
    with pytest.raises(dosing.DosingError) as exc:
        dosing.build_epochs([1.0] * 404, 4.0, points, 40.0, "c1")
    assert "no epoch covers" in str(exc.value)
    rows = dosing.build_epochs([1.0] * 404, 4.0, points, 40.0, "c1", allow_tail=True)
    assert len(rows) == 2


def test_a_recording_longer_than_the_dosing_is_refused_by_name(tmp_path):
    points = dosing.read_dosing(write_dosing(tmp_path / "d.csv", [(0, 0.0), (100, 10.0)]))
    with pytest.raises(dosing.DosingError) as exc:
        dosing.build_epochs([1.0] * 640, 4.0, points, 40.0, "c1")
    assert "invented concentrations" in str(exc.value)


def test_a_gap_in_the_dosing_record_is_not_interpolated_across(tmp_path):
    points = dosing.read_dosing(write_dosing(tmp_path / "d.csv", [(0, 1.0), (10, 1.0), (60, 2.0)]))
    with pytest.raises(dosing.DosingError) as exc:
        dosing.build_epochs([1.0] * 160, 4.0, points, 40.0, "c1", max_gap_seconds=10.0)
    assert "gap" in str(exc.value)
    # with a gap allowance wide enough, the same file is accepted, which shows the refusal is the rule
    rows = dosing.build_epochs([1.0] * 160, 4.0, points, 40.0, "c1", max_gap_seconds=60.0)
    assert len(rows) == 1


def test_a_dosing_record_that_goes_backwards_is_refused(tmp_path):
    with pytest.raises(dosing.DosingError) as exc:
        dosing.read_dosing(write_dosing(tmp_path / "d.csv", [(0, 1.0), (30, 2.0), (20, 3.0)]))
    assert "strictly increasing" in str(exc.value)


def test_a_non_finite_or_negative_concentration_is_refused(tmp_path):
    with pytest.raises(dosing.DosingError):
        dosing.read_dosing(write_dosing(tmp_path / "d.csv", [(0, 1.0), (30, "nan")]))
    with pytest.raises(dosing.DosingError):
        dosing.read_dosing(write_dosing(tmp_path / "d.csv", [(0, 1.0), (30, -2.0)]))


def test_the_observed_column_is_the_root_mean_square_of_its_own_epoch(tmp_path):
    # 4 samples per record at 4 Hz is a 1 s record; two records of a 2 V square wave
    path = write_edf(tmp_path / "a.edf", [2047, 2047, -2048, -2048], record_duration=1.0, n_records=4)
    data = edf.read_channel(path, "EEG Fpz-Cz")
    points = dosing.read_dosing(write_dosing(tmp_path / "d.csv", [(0, 1.0), (10, 1.0)]))
    rows = dosing.build_epochs(data["samples"], data["sampling_rate_hz"], points, 1.0, "c1")
    assert len(rows) == 4
    assert rows[0]["observed"] == pytest.approx(100.0, abs=1e-6)


def test_the_command_writes_a_table_the_harness_can_read(tmp_path):
    path = write_edf(tmp_path / "a.edf", [100, 100, -100, -100], record_duration=1.0, n_records=20)
    points = write_dosing(tmp_path / "d.csv", [(0, 0.5), (20, 4.5)])
    out = tmp_path / "epochs.csv"
    proc = subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "epochs", "--file", str(path),
                           "--channel", "EEG Fpz-Cz", "--dosing", str(points),
                           "--epoch-seconds", "4", "--out", str(out), "--json"],
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    summary = json.loads(proc.stdout)
    assert summary["epochs"] == 5
    assert "interpolated" in summary["concentration_note"]
    header = out.read_text().splitlines()[0]
    assert header == "case_id,t,ce,observed,artifact"


def test_the_command_refuses_an_uncovered_recording_with_exit_two(tmp_path):
    path = write_edf(tmp_path / "a.edf", [100, 100, -100, -100], record_duration=1.0, n_records=40)
    points = write_dosing(tmp_path / "d.csv", [(0, 0.5), (10, 4.5)])
    proc = subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "epochs", "--file", str(path),
                           "--channel", "EEG Fpz-Cz", "--dosing", str(points),
                           "--epoch-seconds", "4", "--out", str(tmp_path / "x.csv")],
                          capture_output=True, text=True)
    assert proc.returncode == 2
    assert "invented concentrations" in proc.stderr
