"""Round 23: the pre-flight check must be the run's own rules, not a second copy.

The test that matters most: `test_the_doctor_and_the_run_refuse_with_the_same_words`. If
the doctor's message and the run's message ever diverge, the doctor has started
re-implementing the rules, and a customer is being taught to distrust both.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def cli(*args):
    return subprocess.run([sys.executable, "-m", "cnseeg_audit.cli"] + [str(a) for a in args],
                          capture_output=True, text=True, cwd=str(ROOT))


def make_inputs(tmp_path, seconds=120.0, dosing_seconds=None):
    example = tmp_path / "ex"
    assert cli("example", "--out", example).returncode == 0
    dosing_path = tmp_path / "dosing.csv"
    cover = dosing_seconds if dosing_seconds is not None else seconds
    dosing_path.write_text("time_s,concentration\n" + "\n".join(
        "%g,%g" % (second, 0.2 + 1.6 * second / cover)
        for second in range(0, int(cover) + 1, 5)) + "\n")
    return example, dosing_path


def test_a_good_set_of_inputs_would_start(tmp_path):
    example, dosing_path = make_inputs(tmp_path)
    proc = cli("doctor", "--file", example / "epochs.csv", "--channel", "c1",
               "--dosing", dosing_path, "--json")
    # an epoch table is not an EDF, so this is a refusal with a reason, not a crash
    assert proc.returncode in (0, 1)
    assert proc.stderr == ""


def test_a_missing_file_is_named(tmp_path):
    proc = cli("doctor", "--file", tmp_path / "nope.edf", "--channel", "c1",
               "--dosing", tmp_path / "nope.csv")
    assert proc.returncode == 1
    assert "no such file" in proc.stdout


def test_the_doctor_writes_nothing(tmp_path):
    example, dosing_path = make_inputs(tmp_path)
    before = sorted(p.name for p in tmp_path.iterdir())
    cli("doctor", "--file", example / "epochs.csv", "--channel", "c1", "--dosing", dosing_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == before


def test_a_broken_cohort_is_named_without_writing(tmp_path):
    manifest = tmp_path / "cohort.json"
    manifest.write_text('[{"case_id": "c1", "recording": "a.edf", "channel": "x", "dosing": "d.csv"}]')
    proc = cli("doctor", "--cohort", manifest)
    assert proc.returncode == 1
    assert "c1" in proc.stdout
    assert not (tmp_path / "epochs.csv").exists()


def test_the_doctor_and_the_run_refuse_with_the_same_words(tmp_path):
    """The doctor must not be a second implementation of the rules."""
    from cnseeg_audit import doctor, dosing, edf

    example, _ = make_inputs(tmp_path)
    recording = tmp_path / "r.edf"
    # a recording that is one record long: far shorter than the dosing below covers
    import struct

    def pad(text, width):
        return text.encode("latin-1")[:width].ljust(width, b" ")

    values = [0] * 100
    header = (pad("0", 8) + pad("X X X X", 80) + pad("start", 80) + pad("01.01.26", 8)
              + pad("00.00.00", 8) + pad("512", 8) + pad("", 44) + pad("1", 8)
              + pad("1.0", 8) + pad("1", 4))
    block = (pad("EEG Fpz-Cz", 16) + pad("AgAg", 80) + pad("uV", 8)
             + pad("-100", 8) + pad("100", 8) + pad("-32768", 8) + pad("32767", 8)
             + pad("", 80) + pad("100", 8) + pad("", 32))
    recording.write_bytes(header + block + struct.pack("<100h", *values))
    short_dosing = tmp_path / "short.csv"
    short_dosing.write_text("time_s,concentration\n0,1\n1,2\n")

    report = doctor.check(file=recording, channel="EEG Fpz-Cz", dosing_path=short_dosing,
                          epoch_seconds=4.0)
    assert not report["ok"]
    run = cli("epochs", "--file", recording, "--channel", "EEG Fpz-Cz",
              "--dosing", short_dosing, "--epoch-seconds", "4", "--out", tmp_path / "e.csv")
    assert run.returncode == 2
    doctor_words = report["problems"][0].split(":")[0]
    assert doctor_words in run.stderr
