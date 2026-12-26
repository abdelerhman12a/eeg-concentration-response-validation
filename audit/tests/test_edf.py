"""Round 13's tests: read what the file declares, refuse what it cannot support.

The one that matters most is `test_a_truncated_file_is_refused_rather_than_shortened`:
a reader that returns fewer epochs than the header promised turns a damaged file
into a plausible result, which is the exact failure this product exists to catch.
"""
import json
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from cnseeg_audit import edf


def _pad(text, width):
    raw = text.encode("latin-1")
    return raw[:width].ljust(width, b" ")


def write_edf(path, signals, n_records=2, record_duration=1.0, patient="X X X X", truncate=0):
    """A minimal but valid EDF file, written the way the standard says."""
    n_signals = len(signals)
    header_bytes = 256 * (n_signals + 1)
    fixed = b"".join([
        _pad("0", 8), _pad(patient, 80), _pad("Startdate 01-JAN-2026", 80),
        _pad("01.01.26", 8), _pad("00.00.00", 8),
        _pad(str(header_bytes), 8), _pad("", 44),
        _pad(str(n_records), 8), _pad(str(record_duration), 8), _pad(str(n_signals), 4),
    ])
    blocks = []
    for signal in signals:
        blocks.append(b"".join([
            _pad(signal["label"], 16), _pad("AgAg", 80), _pad(signal.get("unit", "uV"), 8),
            _pad(str(signal["physical_min"]), 8), _pad(str(signal["physical_max"]), 8),
            _pad(str(signal["digital_min"]), 8), _pad(str(signal["digital_max"]), 8),
            _pad("", 80), _pad(str(len(signal["values"])), 8), _pad("", 32),
        ]))
    data = b""
    for _record in range(n_records):
        for signal in signals:
            data += struct.pack("<%dh" % len(signal["values"]), *signal["values"])
    payload = fixed + b"".join(blocks) + data
    if truncate:
        payload = payload[:-truncate]
    Path(path).write_bytes(payload)
    return path


def basic_signals():
    return [
        {"label": "EEG Fpz-Cz", "physical_min": -500.0, "physical_max": 500.0,
         "digital_min": -2048, "digital_max": 2047, "values": [-2048, 0, 2047, 1024]},
        {"label": "EDF Annotations", "physical_min": -1.0, "physical_max": 1.0,
         "digital_min": -32768, "digital_max": 32767, "values": [0, 0], "unit": ""},
    ]


def test_the_header_is_read_as_declared(tmp_path):
    path = write_edf(tmp_path / "a.edf", basic_signals(), n_records=3, record_duration=2.0)
    header = edf.read_header(path)
    assert header["records"] == 3
    assert header["record_duration_seconds"] == 2.0
    assert header["duration_seconds"] == 6.0
    assert edf.channel_names(header) == ["EEG Fpz-Cz"]
    assert header["annotation_channel"] is True


def test_samples_are_scaled_by_the_header(tmp_path):
    path = write_edf(tmp_path / "a.edf", basic_signals(), n_records=1)
    data = edf.read_channel(path, "EEG Fpz-Cz")
    gain = (500.0 - (-500.0)) / (2047 - (-2048))
    expected = [-500.0 + (value + 2048) * gain for value in (-2048, 0, 2047, 1024)]
    assert data["samples"] == pytest.approx(expected)
    assert data["samples"][0] == pytest.approx(-500.0)
    assert data["samples"][2] == pytest.approx(500.0)


def test_a_truncated_file_is_refused_rather_than_shortened(tmp_path):
    path = write_edf(tmp_path / "a.edf", basic_signals(), n_records=3, truncate=8)
    with pytest.raises(edf.EdfError) as exc:
        edf.read_header(path)
    assert "Truncated or padded" in str(exc.value)


def test_a_wrong_header_size_is_refused(tmp_path):
    path = write_edf(tmp_path / "a.edf", basic_signals())
    raw = bytearray(Path(path).read_bytes())
    raw[184:192] = _pad("999", 8)
    Path(path).write_bytes(bytes(raw))
    with pytest.raises(edf.EdfError) as exc:
        edf.read_header(path)
    assert "wrong offset" in str(exc.value)


def test_a_channel_that_cannot_be_scaled_is_refused(tmp_path):
    signals = basic_signals()
    signals[0]["digital_max"] = signals[0]["digital_min"] = 0
    path = write_edf(tmp_path / "a.edf", signals)
    with pytest.raises(edf.EdfError) as exc:
        edf.read_channel(path, "EEG Fpz-Cz")
    assert "no physical value" in str(exc.value)


def test_a_missing_channel_names_the_ones_that_exist(tmp_path):
    path = write_edf(tmp_path / "a.edf", basic_signals())
    with pytest.raises(edf.EdfError) as exc:
        edf.read_channel(path, "EEG Cz-Oz")
    assert "EEG Fpz-Cz" in str(exc.value)


def test_the_description_refuses_to_pretend_the_gates_can_run(tmp_path):
    path = write_edf(tmp_path / "a.edf", basic_signals())
    described = edf.describe(path, "EEG Fpz-Cz")
    assert described["concentration"] is None
    assert described["gates_runnable"] is False
    assert "will not fill a concentration column" in described["concentration_note"]
    assert described["channel"]["samples"] == 8


def test_the_command_reports_and_exits_zero(tmp_path):
    path = write_edf(tmp_path / "a.edf", basic_signals())
    proc = subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "edf", "--file", str(path),
                           "--channel", "EEG Fpz-Cz", "--json"], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    body = json.loads(proc.stdout)
    assert body["gates_runnable"] is False
    assert body["channels"] == ["EEG Fpz-Cz"]


def test_the_command_refuses_a_broken_file_with_exit_two(tmp_path):
    path = write_edf(tmp_path / "a.edf", basic_signals(), truncate=8)
    proc = subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "edf", "--file", str(path)],
                          capture_output=True, text=True)
    assert proc.returncode == 2
    assert "Truncated or padded" in proc.stderr


def test_a_recording_that_was_never_closed_is_refused(tmp_path):
    path = write_edf(tmp_path / "a.edf", basic_signals(), n_records=-1)
    with pytest.raises(edf.EdfError) as exc:
        edf.read_header(path)
    assert "never fixed" in str(exc.value)


def test_a_discontinuous_recording_is_refused_rather_than_mis_timed(tmp_path):
    path = write_edf(tmp_path / "a.edf", basic_signals())
    raw = bytearray(Path(path).read_bytes())
    raw[192:236] = _pad("EDF+D", 44)
    Path(path).write_bytes(bytes(raw))
    header = edf.read_header(path)
    assert header["discontinuous"] is True
    with pytest.raises(edf.EdfError) as exc:
        edf.read_channel(path, "EEG Fpz-Cz")
    assert "discontinuous" in str(exc.value)


def test_a_millivolt_channel_says_what_its_unit_is_worth(tmp_path):
    signals = basic_signals()
    signals[0]["unit"] = "mV"
    path = write_edf(tmp_path / "a.edf", signals)
    described = edf.describe(path, "EEG Fpz-Cz")
    assert described["channel"]["microvolts_per_unit"] == 1000.0
    assert "1000 microvolts" in described["channel"]["unit_note"]
    assert edf.unit_scale("uV") == 1.0 and edf.unit_scale("mV") == 1000.0
    assert edf.unit_scale("bananas") is None
