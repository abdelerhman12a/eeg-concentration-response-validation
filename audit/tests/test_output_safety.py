"""Round 25: the output path must not be able to eat the evidence.

All three reviewers landed on the same boundary from different sides. Claude named the
one that was already true in the code: an --out that is one of the inputs passes every
writability check, because an input is an existing writable file, and the run then
overwrites customer data. The other two named the other half: a write that fails halfway
leaves a truncated table where the last good one used to be.
"""
import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def cli(*args):
    return subprocess.run([sys.executable, "-m", "cnseeg_audit.cli"] + [str(a) for a in args],
                          capture_output=True, text=True, cwd=str(ROOT))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def inputs(tmp_path):
    example = tmp_path / "ex"
    assert cli("example", "--out", example).returncode == 0
    dosing_path = tmp_path / "d.csv"
    dosing_path.write_text("time_s,concentration\n0,0.2\n30,0.9\n60,1.4\n")
    return example, dosing_path


def test_the_output_may_not_be_one_of_the_inputs(tmp_path):
    example, dosing_path = inputs(tmp_path)
    before = digest(dosing_path)

    run = cli("epochs", "--file", example / "epochs.csv", "--channel", "c1",
              "--dosing", dosing_path, "--out", dosing_path)
    assert run.returncode == 2
    assert "would destroy the input" in run.stderr
    assert digest(dosing_path) == before, "the dosing record was overwritten"

    # a second spelling of the same file is the same file
    alias = tmp_path / "alias.csv"
    alias.symlink_to(dosing_path)
    through_alias = cli("epochs", "--file", example / "epochs.csv", "--channel", "c1",
                        "--dosing", dosing_path, "--out", alias)
    assert through_alias.returncode == 2
    assert "would destroy the input" in through_alias.stderr
    assert digest(dosing_path) == before


def test_the_doctor_refuses_the_same_output_as_the_run_does(tmp_path):
    example, dosing_path = inputs(tmp_path)
    doctor = cli("doctor", "--file", example / "epochs.csv", "--channel", "c1",
                 "--dosing", dosing_path, "--out", dosing_path)
    assert doctor.returncode == 1
    assert "would destroy the input" in doctor.stdout


def test_a_failed_write_leaves_the_previous_table_intact(tmp_path):
    """The table is renamed into place, so a failure cannot leave half a file behind."""
    from cnseeg_audit import dosing

    target = tmp_path / "epochs.csv"
    target.write_text("case_id,t,ce,observed,artifact\nold,0,1,1,0\n")
    before = digest(target)

    def rows():
        yield {"case_id": "r", "t": 0.0, "ce": 0.2, "observed": 1.0, "artifact": 0}
        raise RuntimeError("the disk went away")

    try:
        dosing.write_table(rows(), target)
    except RuntimeError:
        pass
    else:
        raise AssertionError("the failed write was swallowed")
    assert digest(target) == before
    assert not (tmp_path / "epochs.csv.part").exists()


def test_a_symlinked_output_stays_a_symlink(tmp_path):
    """Renaming onto a link replaces the link and leaves its target stale."""
    from cnseeg_audit import dosing

    real = tmp_path / "real.csv"
    real.write_text("old\n")
    link = tmp_path / "link.csv"
    link.symlink_to(real)

    dosing.write_table([{"case_id": "r", "t": 0.0, "ce": 0.2, "observed": 1.0, "artifact": 0}],
                       link)
    assert link.is_symlink(), "the link was replaced by a regular file"
    assert real.read_text().startswith("case_id,t,ce")


def test_a_private_output_stays_private(tmp_path):
    """A rename carries the temporary file's permissions, not the destination's."""
    import stat

    from cnseeg_audit import dosing

    target = tmp_path / "epochs.csv"
    target.write_text("old\n")
    target.chmod(0o600)

    dosing.write_table([{"case_id": "r", "t": 0.0, "ce": 0.2, "observed": 1.0, "artifact": 0}],
                       target)
    mode = stat.S_IMODE(target.stat().st_mode)
    assert mode == 0o600, oct(mode)
