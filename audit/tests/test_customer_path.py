"""Round 17: the whole customer path, end to end, in one test.

Every piece has its own tests. This one exists because a chain of correct parts can
still drop something between the links: the acquisition context, the provenance, the
input hashes, or the fact that the archive a reviewer gets can be re-executed.
"""
import json
import shutil
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent


def cli(*args, expect=0, cwd=None):
    """Run the CLI. `expect=None` accepts any exit code, for commands whose verdict may fail."""
    proc = subprocess.run([sys.executable, "-m", "cnseeg_audit.cli"] + [str(a) for a in args],
                          capture_output=True, text=True, cwd=str(cwd or ROOT))
    if expect is not None:
        assert proc.returncode == expect, (proc.returncode, proc.stdout[-800:], proc.stderr[-800:])
    return proc


def _pad(text, width):
    return text.encode("latin-1")[:width].ljust(width, b" ")


def write_edf(path, values, fs=256.0, physical_min=-100.0, physical_max=100.0):
    per_record = len(values)
    n_records = 1
    fixed = b"".join([
        _pad("0", 8), _pad("X X X X", 80), _pad("Startdate 01-JAN-2026", 80),
        _pad("01.01.26", 8), _pad("00.00.00", 8), _pad("512", 8), _pad("", 44),
        _pad("1", 8), _pad(str(per_record / fs), 8), _pad("1", 4),
    ])
    block = b"".join([
        _pad("EEG Fpz-Cz", 16), _pad("AgAgCl", 80), _pad("uV", 8),
        _pad(str(physical_min), 8), _pad(str(physical_max), 8),
        _pad("-32768", 8), _pad("32767", 8),
        _pad("HP:0.1Hz LP:45Hz", 80), _pad(str(per_record), 8), _pad("", 32),
    ])
    gain = (physical_max - physical_min) / (32767 + 32768)
    digital = [int(round(value / gain)) for value in values]
    digital = [max(-32768, min(32767, value)) for value in digital]
    Path(path).write_bytes(fixed + block + struct.pack("<%dh" % per_record, *digital))
    return path


def test_the_customer_path_holds_together(tmp_path):
    fs = 256.0
    seconds = 120.0
    time = np.arange(0, seconds, 1.0 / fs)
    signal = 20.0 * np.sin(2 * np.pi * 10.0 * time)
    recording = write_edf(tmp_path / "recording.edf", signal, fs=fs)

    dosing = tmp_path / "dosing.csv"
    dosing.write_text("time_s,concentration\n" + "\n".join(
        "%g,%g" % (second, 0.2 + 1.6 * second / seconds) for second in range(0, 121, 5)) + "\n")

    epochs = tmp_path / "epochs.csv"
    cli("epochs", "--file", recording, "--channel", "EEG Fpz-Cz", "--dosing", dosing,
        "--epoch-seconds", "4", "--band", "alpha", "--out", epochs)
    context = Path(str(epochs) + ".context.json")
    assert context.exists()
    described = json.loads(context.read_text())
    assert described["band"] == "alpha"
    assert described["prefilter"] == "HP:0.1Hz LP:45Hz"

    # A prediction export keyed by time, the way a customer's model would write one.
    rows = epochs.read_text().strip().splitlines()[1:]
    predictions = tmp_path / "predictions.csv"
    lines = ["case_id,t,prediction"]
    for row in rows:
        case_id, t, ce = row.split(",")[:3]
        value = 2.0 + 8.0 * float(ce) / (1.0 + float(ce))
        lines.append("%s,%s,%.6f" % (case_id, t, value))
    predictions.write_text("\n".join(reversed(lines[1:])) + "\n")
    predictions.write_text("\n".join([lines[0]] + list(reversed(lines[1:]))) + "\n")

    run = tmp_path / "run"
    proc = cli("run", "--clock-uncertainty", "0", "--data", epochs, "--predictions", predictions, "--context", context,
               "--out", run, expect=None)
    # The run's own verdict may fail on data this simple; what matters here is the chain.
    assert proc.returncode in (0, 1, 2, 3, 4), proc.stderr
    assert "matched to epochs by timestamp" in proc.stdout

    gates = json.loads((run / "gates.json").read_text())
    assert gates["acquisition"]["band"] == "alpha", "the acquisition context was lost in the run"
    assert gates["acquisition"]["prefilter"] == "HP:0.1Hz LP:45Hz"
    assert gates["schema_version"] and gates["harness_version"]
    assert len(gates["inputs"]) == 2
    assert gates["synthetic_only"] is True

    cli("render", "--run-dir", run)
    report = (run / "rendered" / "report.md").read_text()
    assert "## Acquisition" in report
    assert "prefilter: HP:0.1Hz LP:45Hz" in report
    assert "band: alpha" in report

    # verify answers with the run's own verdict: reproducing an undecided run does not make it
    # a pass, and a CI job that reads only the code must not be told otherwise.
    cli("verify", "--run-dir", run, expect=gates["summary"]["exit_code"])
    cli("bundle", "--run-dir", run, "--include-inputs", "--out", tmp_path / "evidence.zip")

    reviewer = tmp_path / "reviewer"
    reviewer.mkdir()
    with zipfile.ZipFile(tmp_path / "evidence.zip") as archive:
        archive.extractall(reviewer)
    shutil.rmtree(run)
    epochs.unlink()
    predictions.unlink()
    recording.unlink()
    context.unlink()

    proc = cli("verify", "--run-dir", reviewer, "--inputs-dir", reviewer / "inputs",
               expect=gates["summary"]["exit_code"])
    assert "reproduced every recorded number and verdict" in proc.stdout
    extracted = json.loads((reviewer / "gates.json").read_text())
    assert extracted["acquisition"]["band"] == "alpha"
    assert "## Acquisition" in (reviewer / "report.md").read_text()


def test_a_changed_recording_under_a_finished_run_is_caught(tmp_path):
    """The hash chain must reach the raw recording, not stop at the epoch table."""
    fs = 256.0
    time = np.arange(0, 120.0, 1.0 / fs)
    recording = write_edf(tmp_path / "recording.edf", 20.0 * np.sin(2 * np.pi * 10.0 * time), fs=fs)
    dosing = tmp_path / "dosing.csv"
    dosing.write_text("time_s,concentration\n" + "\n".join(
        "%g,%g" % (second, 0.2 + 1.6 * second / 120.0) for second in range(0, 121, 5)) + "\n")
    epochs = tmp_path / "epochs.csv"
    cli("epochs", "--file", recording, "--channel", "EEG Fpz-Cz", "--dosing", dosing,
        "--epoch-seconds", "4", "--band", "alpha", "--out", epochs)
    context = Path(str(epochs) + ".context.json")
    assert json.loads(context.read_text())["sources"][0]["role"] == "recording"

    rows = epochs.read_text().strip().splitlines()[1:]
    predictions = tmp_path / "predictions.csv"
    lines = ["case_id,t,prediction"]
    for row in rows:
        case_id, t, ce = row.split(",")[:3]
        lines.append("%s,%s,%.6f" % (case_id, t, 2.0 + 8.0 * float(ce) / (1.0 + float(ce))))
    predictions.write_text("\n".join(lines) + "\n")

    run = tmp_path / "run"
    cli("run", "--clock-uncertainty", "0", "--data", epochs, "--predictions", predictions, "--context", context,
        "--out", run, expect=None)
    cli("verify", "--run-dir", run, expect=json.loads((run / "gates.json").read_text())["summary"]["exit_code"])

    # the recording changes after the table was built: the run no longer describes it
    write_edf(recording, 20.0 * np.sin(2 * np.pi * 6.0 * time), fs=fs)
    proc = cli("verify", "--run-dir", run, expect=2)
    assert "raw inputs have changed" in proc.stderr
    assert "recording" in proc.stderr
