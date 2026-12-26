"""Round 23's second half: the doctor and the run must agree on every kind of refusal.

One fixture per refusal, and the pair of assertions that matter: the doctor exits non-zero
exactly when the run does, and the doctor leaves the directory exactly as it found it
(paths and hashes), so a pre-flight check can never be the thing that changed the evidence.
"""
import hashlib
import struct
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def cli(*args):
    return subprocess.run([sys.executable, "-m", "cnseeg_audit.cli"] + [str(a) for a in args],
                          capture_output=True, text=True, cwd=str(ROOT))


def pad(text, width):
    return text.encode("latin-1")[:width].ljust(width, b" ")


def write_edf(path, seconds=120.0, fs=25.0, truncate=0, all_zero=False):
    values = [0] * int(seconds * fs) if all_zero else [
        int(1000 * __import__("math").sin(2 * 3.141592653589793 * 10.0 * index / fs))
        for index in range(int(seconds * fs))]
    per_record = len(values)
    header = (pad("0", 8) + pad("X X X X", 80) + pad("start", 80) + pad("01.01.26", 8)
              + pad("00.00.00", 8) + pad("512", 8) + pad("", 44) + pad("1", 8)
              + pad(str(per_record / fs), 8) + pad("1", 4))
    block = (pad("EEG Fpz-Cz", 16) + pad("AgAg", 80) + pad("uV", 8)
             + pad("-100", 8) + pad("100", 8) + pad("-32768", 8) + pad("32767", 8)
             + pad("HP:0.1Hz LP:45Hz", 80) + pad(str(per_record), 8) + pad("", 32))
    payload = header + block + struct.pack("<%dh" % per_record, *values)
    if truncate:
        payload = payload[:-truncate]
    Path(path).write_bytes(payload)
    return path


def write_dosing(path, seconds=120.0, gap=None):
    rows = []
    for second in range(0, int(seconds) + 1, 5):
        if gap and gap[0] <= second <= gap[1]:
            continue
        rows.append("%g,%g" % (second, 0.2 + 1.6 * second / seconds))
    path.write_text("time_s,concentration\n" + "\n".join(rows) + "\n")
    return path


def snapshot(root):
    out = {}
    for path in sorted(Path(root).rglob("*")):
        if path.is_file():
            out[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def build(kind, tmp_path):
    """One directory per refusal kind: the inputs only, nothing else."""
    work = tmp_path / kind
    work.mkdir()
    recording = write_edf(work / "r.edf", truncate=8 if kind == "truncated" else 0)
    dosing_path = write_dosing(work / "d.csv", gap=(40, 70) if kind == "dosing_gap" else None)
    predictions = None
    if kind in ("prediction_gap", "valid", "fully_masked"):
        lines = ["case_id,t,prediction"]
        for index in range(30):
            if kind == "prediction_gap" and index in (5, 6):
                continue
            lines.append("r,%g,%g" % (index * 4.0, 1.0 + index / 10.0))
        predictions = work / "p.csv"
        predictions.write_text("\n".join(lines) + "\n")
    if kind == "fully_masked":
        recording = write_edf(work / "r.edf", all_zero=True)
    return {"file": recording, "channel": "EEG Fpz-Cz", "dosing": dosing_path,
            "predictions": predictions}


KINDS = ["valid", "truncated", "dosing_gap", "prediction_gap", "fully_masked"]


@pytest.mark.parametrize("kind", KINDS)
def test_the_doctor_and_the_run_agree_on_every_kind(kind, tmp_path):
    inputs = build(kind, tmp_path)
    before = snapshot(tmp_path / kind)

    doctor = cli("doctor", "--file", inputs["file"], "--channel", inputs["channel"],
                 "--dosing", inputs["dosing"], "--epoch-seconds", "4",
                 *(["--predictions", inputs["predictions"]] if inputs["predictions"] else []))

    (tmp_path / "out").mkdir()
    epochs = tmp_path / "out" / "epochs.csv"
    # A predictions check belongs to `run`, which is the command that reads predictions;
    # comparing it with `epochs` would be comparing it with the wrong thing.
    produced = False
    if inputs["predictions"]:
        table = cli("epochs", "--file", inputs["file"], "--channel", inputs["channel"],
                    "--dosing", inputs["dosing"], "--epoch-seconds", "4", "--out", epochs)
        if table.returncode != 0:
            run = table
        else:
            run = cli("run", "--clock-uncertainty", "0", "--data", epochs, "--predictions", inputs["predictions"],
                      "--out", tmp_path / "out" / "run")
            produced = (tmp_path / "out" / "run" / "gates.json").exists()
    else:
        run = cli("epochs", "--file", inputs["file"], "--channel", inputs["channel"],
                  "--dosing", inputs["dosing"], "--epoch-seconds", "4", "--out", epochs)
        produced = epochs.exists()

    # A run that starts and then fails a gate has not refused anything: the doctor's
    # question is whether the run would get as far as producing its auditable output.
    assert (doctor.returncode == 0) == produced, (
        "doctor said %d, produced=%s\n%s\n%s" % (doctor.returncode, produced,
                                                 doctor.stdout, run.stderr[-300:]))
    if not produced:
        first_refusal = [line for line in doctor.stdout.splitlines() if line.strip().startswith("fail:")]
        assert first_refusal, doctor.stdout
        reason = first_refusal[0].split("fail:", 1)[1].strip().split(":")[0]
        assert reason in run.stderr, "doctor said %r, run said %r" % (reason, run.stderr[:200])

    # the doctor must not have changed the inputs it inspected
    assert snapshot(tmp_path / kind) == before
