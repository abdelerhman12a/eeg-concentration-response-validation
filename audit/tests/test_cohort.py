"""Round 18's tests: a cohort is refused, not quietly shortened or mixed.

The one that matters most is `test_a_case_measured_differently_is_refused`: a cohort
whose cases were measured with different settings reads as one comparable group and
is not one, and nothing downstream would catch it.
"""
import json
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from cnseeg_audit import cohort

ROOT = Path(__file__).resolve().parent.parent


def _pad(text, width):
    return text.encode("latin-1")[:width].ljust(width, b" ")


def write_edf(path, seconds=120.0, fs=256.0, freq=10.0):
    time = np.arange(0, seconds, 1.0 / fs)
    values = 20.0 * np.sin(2 * np.pi * freq * time)
    per_record = len(values)
    fixed = b"".join([
        _pad("0", 8), _pad("X X X X", 80), _pad("Startdate 01-JAN-2026", 80),
        _pad("01.01.26", 8), _pad("00.00.00", 8), _pad("512", 8), _pad("", 44),
        _pad("1", 8), _pad(str(per_record / fs), 8), _pad("1", 4),
    ])
    block = b"".join([
        _pad("EEG Fpz-Cz", 16), _pad("AgAgCl", 80), _pad("uV", 8),
        _pad("-100", 8), _pad("100", 8), _pad("-32768", 8), _pad("32767", 8),
        _pad("HP:0.1Hz LP:45Hz", 80), _pad(str(per_record), 8), _pad("", 32),
    ])
    gain = 200.0 / (32767 + 32768)
    digital = [max(-32768, min(32767, int(round(value / gain)))) for value in values]
    Path(path).write_bytes(fixed + block + struct.pack("<%dh" % per_record, *digital))
    return path


def write_dosing(path, seconds=120.0):
    path.write_text("time_s,concentration\n" + "\n".join(
        "%g,%g" % (second, 0.2 + 1.6 * second / seconds)
        for second in range(0, int(seconds) + 1, 5)) + "\n")
    return path


def make(tmp_path, case_id="c1", band="alpha", epoch_seconds=4.0):
    # Each case gets its own signal, the way two recordings differ in life; identical
    # bytes under two case ids are refused on purpose.
    freq = 9.0 + (ord(case_id[-1]) % 7)
    recording = write_edf(tmp_path / ("%s.edf" % case_id), freq=freq)
    dosing = write_dosing(tmp_path / ("%s-dosing.csv" % case_id))
    return {"case_id": case_id, "recording": recording.name, "channel": "EEG Fpz-Cz",
            "dosing": dosing.name, "band": band, "epoch_seconds": epoch_seconds}


def manifest(tmp_path, cases, name="cohort.json"):
    path = tmp_path / name
    path.write_text(json.dumps(cases))
    return path


def test_a_cohort_of_two_cases_builds_one_table(tmp_path):
    cases = [make(tmp_path, "c1"), make(tmp_path, "c2")]
    built = cohort.build_cohort(manifest(tmp_path, cases), band="alpha")
    assert len(built["contexts"]) == 2
    assert {row["case_id"] for row in built["rows"]} == {"c1", "c2"}
    assert len(built["rows"]) == 60  # 120 s at 4 s epochs, twice
    assert built["contexts"]["c1"]["band"] == "alpha"


def test_a_duplicate_case_id_is_refused(tmp_path):
    cases = [make(tmp_path, "c1"), make(tmp_path, "c1")]
    with pytest.raises(cohort.CohortError) as exc:
        cohort.build_cohort(manifest(tmp_path, cases), band="alpha")
    assert "appears twice" in str(exc.value)


def test_a_case_measured_differently_is_refused(tmp_path):
    cases = [make(tmp_path, "c1", band="alpha"), make(tmp_path, "c2", band="beta")]
    with pytest.raises(cohort.CohortError) as exc:
        cohort.build_cohort(manifest(tmp_path, cases))
    assert "not a cohort" in str(exc.value)
    assert "band" in str(exc.value)


def test_a_case_with_a_different_epoch_length_is_refused(tmp_path):
    cases = [make(tmp_path, "c1"), make(tmp_path, "c2", epoch_seconds=8.0)]
    with pytest.raises(cohort.CohortError) as exc:
        cohort.build_cohort(manifest(tmp_path, cases), band="alpha")
    assert "epoch_seconds" in str(exc.value)


def test_a_broken_case_is_named_and_not_dropped(tmp_path):
    cases = [make(tmp_path, "c1"), make(tmp_path, "c2")]
    (tmp_path / "c2.edf").write_bytes(b"not an edf file")
    with pytest.raises(cohort.CohortError) as exc:
        cohort.build_cohort(manifest(tmp_path, cases), band="alpha")
    assert "case 'c2'" in str(exc.value)


def test_a_manifest_missing_a_field_says_which(tmp_path):
    path = tmp_path / "cohort.json"
    path.write_text(json.dumps([{"case_id": "c1", "recording": "x.edf"}]))
    with pytest.raises(cohort.CohortError) as exc:
        cohort.build_cohort(path)
    assert "missing channel" in str(exc.value)


def test_the_command_writes_a_table_and_a_context_per_case(tmp_path):
    cases = [make(tmp_path, "c1"), make(tmp_path, "c2")]
    path = manifest(tmp_path, cases)
    out = tmp_path / "epochs.csv"
    proc = subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "epochs", "--cohort", str(path),
                           "--band", "alpha", "--out", str(out), "--json"],
                          capture_output=True, text=True, cwd=str(ROOT))
    assert proc.returncode == 0, proc.stderr
    summary = json.loads(proc.stdout)
    assert summary["cases"] == 2
    assert summary["per_case_epochs"] == {"c1": 30, "c2": 30}
    context = json.loads(Path(str(out) + ".context.json").read_text())
    assert set(context["cases"]) == {"c1", "c2"}
    assert len(context["sources"]) == 4  # a recording and a dosing file per case


def test_the_command_refuses_a_mixed_cohort_with_exit_two(tmp_path):
    cases = [make(tmp_path, "c1", band="alpha"), make(tmp_path, "c2", band="beta")]
    proc = subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "epochs",
                           "--cohort", str(manifest(tmp_path, cases)),
                           "--out", str(tmp_path / "epochs.csv")],
                          capture_output=True, text=True, cwd=str(ROOT))
    assert proc.returncode == 2
    assert "not a cohort" in proc.stderr
    assert not (tmp_path / "epochs.csv").exists()


def test_a_case_with_a_different_prefilter_header_is_refused(tmp_path):
    """The manifest can promise a uniform cohort; the recordings' own headers decide."""
    cases = [make(tmp_path, "c1"), make(tmp_path, "c2"), make(tmp_path, "c3")]
    raw = bytearray((tmp_path / "c3.edf").read_bytes())
    # the single signal header starts at byte 256; prefilter is its 136..216
    raw[256 + 136:256 + 216] = _pad("HP:1Hz LP:30Hz", 80)
    (tmp_path / "c3.edf").write_bytes(bytes(raw))
    out = tmp_path / "epochs.csv"
    proc = subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "epochs",
                           "--cohort", str(manifest(tmp_path, cases)), "--band", "alpha",
                           "--out", str(out)], capture_output=True, text=True, cwd=str(ROOT))
    assert proc.returncode == 2
    assert "'c3'" in proc.stderr and "prefilter" in proc.stderr
    assert "HP:1Hz LP:30Hz" in proc.stderr
    assert not out.exists()
    assert not Path(str(out) + ".context.json").exists()


def test_the_same_recording_under_two_case_ids_is_refused(tmp_path):
    first = make(tmp_path, "c1")
    second = dict(first, case_id="c2")
    with pytest.raises(cohort.CohortError) as exc:
        cohort.build_cohort(manifest(tmp_path, [first, second]), band="alpha")
    assert "same recording" in str(exc.value)


def test_recordings_the_manifest_does_not_name_are_reported(tmp_path):
    cases = [make(tmp_path, "c1")]
    write_edf(tmp_path / "forgotten.edf")
    built = cohort.build_cohort(manifest(tmp_path, cases), band="alpha")
    assert built["unreferenced"] == ["forgotten.edf"]
