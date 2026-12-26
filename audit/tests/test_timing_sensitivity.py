"""Round 27: the clock is the harness's blind spot.

All three reviewers put the same fault first: the recording's clock and the pump's clock
are different clocks, and a dosing record shifted by a minute still covers the recording,
still interpolates cleanly, and still produces a believable curve - with every epoch
attached to the wrong concentration. The harness cannot know the offset, so it is told
how far the clocks may disagree and reports what that would move.
"""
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


def dosing(path, rising=True, margin=0):
    """A dosing record. `margin` extends it beyond the recording so a shift still covers."""
    rows = ["time_s,concentration"]
    for second in range(-margin, 125 + margin, 5):
        rows.append("%g,%g" % (second, (0.2 + 1.6 * second / 120.0) if rising else 1.0))
    path.write_text("\n".join(rows) + "\n")
    return path


def test_a_rising_record_is_timing_sensitive(tmp_path):
    out = tmp_path / "e.csv"
    proc = cli("epochs", "--file", recording(tmp_path / "r.edf"), "--channel", "EEG Fpz-Cz",
               "--dosing", dosing(tmp_path / "d.csv"), "--out", out, "--clock-uncertainty", "30")
    assert proc.returncode == 0, proc.stderr
    timing = json.loads(Path(str(out) + ".context.json").read_text())["timing"]
    assert timing["sensitive"] is True
    assert timing["shifts"]["+30"]["epochs_moved"] > 0
    assert "clock uncertainty" in proc.stdout


def test_a_flat_record_is_not_timing_sensitive(tmp_path):
    out = tmp_path / "e.csv"
    proc = cli("epochs", "--file", recording(tmp_path / "r.edf"), "--channel", "EEG Fpz-Cz",
               "--dosing", dosing(tmp_path / "d.csv", rising=False, margin=60), "--out", out,
               "--clock-uncertainty", "30")
    assert proc.returncode == 0, proc.stderr
    timing = json.loads(Path(str(out) + ".context.json").read_text())["timing"]
    assert timing["sensitive"] is False


def test_the_flag_does_not_change_the_table(tmp_path):
    """The report is a warning about the table, not a different table."""
    plain = tmp_path / "plain.csv"
    warned = tmp_path / "warned.csv"
    args = ["--file", recording(tmp_path / "r.edf"), "--channel", "EEG Fpz-Cz",
            "--dosing", dosing(tmp_path / "d.csv")]
    assert cli("epochs", *args, "--out", plain).returncode == 0
    assert cli("epochs", *args, "--out", warned, "--clock-uncertainty", "30").returncode == 0
    assert plain.read_bytes() == warned.read_bytes()


def test_a_nonsense_uncertainty_is_refused(tmp_path):
    proc = cli("epochs", "--file", recording(tmp_path / "r.edf"), "--channel", "EEG Fpz-Cz",
               "--dosing", dosing(tmp_path / "d.csv"), "--out", tmp_path / "e.csv",
               "--clock-uncertainty", "0")
    assert proc.returncode == 2
    assert "positive number of seconds" in proc.stderr
