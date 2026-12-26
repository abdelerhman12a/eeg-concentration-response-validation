"""Round 29: the gates are asked the same question at every offset the customer allows.

The point of the sweep is not that an epoch moved. It is whether the answer moves. A shift
that changes no gate has cost nothing; a shift that changes one is the difference between a
pass and a fail, and no single alignment of the clocks can then be reported as the answer.
"""
import csv
import json
import math
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def cli(*args):
    return subprocess.run([sys.executable, "-m", "cnseeg_audit.cli"] + [str(a) for a in args],
                          capture_output=True, text=True, cwd=str(ROOT))


def recording(path, seconds=120.0, fs=25.0):
    def pad(text, width):
        return text.encode("latin-1")[:width].ljust(width, b" ")

    count = int(seconds * fs)
    values = [int(1000 * math.sin(2 * math.pi * 10.0 * index / fs)) for index in range(count)]
    header = (pad("0", 8) + pad("X X X X", 80) + pad("start", 80) + pad("01.01.26", 8)
              + pad("00.00.00", 8) + pad("512", 8) + pad("", 44) + pad("1", 8)
              + pad(str(count / fs), 8) + pad("1", 4))
    block = (pad("EEG Fpz-Cz", 16) + pad("AgAg", 80) + pad("uV", 8)
             + pad("-100", 8) + pad("100", 8) + pad("-32768", 8) + pad("32767", 8)
             + pad("HP:0.1Hz LP:45Hz", 80) + pad(str(count), 8) + pad("", 32))
    path.write_bytes(header + block + struct.pack("<%dh" % count, *values))
    return path


def fixtures(tmp_path, rising=True, margin=60):
    dosing_path = tmp_path / "d.csv"
    rows = ["time_s,concentration"]
    span = 120.0 + 2 * margin
    for second in range(-margin, 125 + margin, 5):
        value = (0.2 + 1.6 * (second + margin) / span) if rising else 1.0
        rows.append("%g,%g" % (second, value))
    dosing_path.write_text("\n".join(rows) + "\n")
    table = tmp_path / "e.csv"
    assert cli("epochs", "--file", recording(tmp_path / "r.edf"), "--channel", "EEG Fpz-Cz",
               "--dosing", dosing_path, "--out", table).returncode == 0
    predictions = tmp_path / "p.csv"
    with open(table) as handle, open(predictions, "w") as target:
        target.write("case_id,t,prediction\n")
        for row in csv.DictReader(handle):
            target.write("r,%s,%s\n" % (row["t"], 1.0 + float(row["ce"])))
    return tmp_path / "r.edf", dosing_path, predictions


def test_a_small_offset_leaves_the_answer_alone(tmp_path):
    """The uncertainty is only a warning where it changes something."""
    recording_path, dosing_path, predictions = fixtures(tmp_path, rising=True)
    proc = cli("sweep", "--file", recording_path, "--channel", "EEG Fpz-Cz",
               "--dosing", dosing_path, "--predictions", predictions, "--clock-uncertainty", "2")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "every shift gives the same answer" in proc.stdout


def test_an_offset_the_record_cannot_cover_changes_the_answer(tmp_path):
    """At an offset the record no longer covers, there is no run at all - so no verdict stands."""
    recording_path, dosing_path, predictions = fixtures(tmp_path, rising=True, margin=0)
    proc = cli("sweep", "--file", recording_path, "--channel", "EEG Fpz-Cz",
               "--dosing", dosing_path, "--predictions", predictions, "--clock-uncertainty", "30",
               "--json")
    assert proc.returncode == 3, proc.stderr
    report = json.loads(proc.stdout)
    assert report["sensitive"] is True
    assert report["differing_shifts"]
    assert any("refused" in answer for answer in report["shifts"].values())
    assert set(report["shifts"]) == {"+0", "+15", "+30", "-15", "-30"}


def test_a_nonsense_uncertainty_is_refused(tmp_path):
    recording_path, dosing_path, predictions = fixtures(tmp_path, rising=True)
    proc = cli("sweep", "--file", recording_path, "--channel", "EEG Fpz-Cz",
               "--dosing", dosing_path, "--predictions", predictions, "--clock-uncertainty", "0")
    assert proc.returncode == 2
    assert "positive number of seconds" in proc.stderr
