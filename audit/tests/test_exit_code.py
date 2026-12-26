"""A run that decided nothing is not a pass.

Rounds 41: every reviewer landed on the exit code. The report can say "do not use it as a
release check" in a gate's reason, and a CI job that reads only the status code will still see
zero. The code now follows the run's own numbers.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def cli(*args):
    return subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", *args],
                          cwd=str(ROOT), capture_output=True, text=True)


def example(tmp_path, cases):
    out = tmp_path / ("customer-%d" % cases)
    assert cli("example", "--cases", str(cases), "--out", str(out)).returncode == 0
    return out


def run(tmp_path, out, name="run"):
    return cli("run", "--clock-uncertainty", "0", "--data", str(out / "epochs.csv"),
               "--predictions", str(out / "predictions.csv"), "--out", str(tmp_path / name),
               "--provenance", "customer", "--threshold", "0.02")


def test_an_all_pass_run_exits_zero(tmp_path):
    out = example(tmp_path, 6)
    proc = run(tmp_path, out)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    summary = json.loads((tmp_path / "run" / "gates.json").read_text())["summary"]
    assert summary["indeterminate"] == 0


def test_a_run_with_an_undecided_gate_does_not_exit_zero(tmp_path):
    out = example(tmp_path, 3)
    proc = run(tmp_path, out)
    assert proc.returncode == 4, proc.stdout + proc.stderr
    assert "run state: undecided (exit 4)" in proc.stdout
    summary = json.loads((tmp_path / "run" / "gates.json").read_text())["summary"]
    assert summary["failed"] == 0
    assert summary["indeterminate"] >= 1


def test_a_refused_table_exits_two_not_one(tmp_path):
    out = example(tmp_path, 6)
    broken = tmp_path / "broken.csv"
    broken.write_text("case_id,t,observed\nA,1,2\n")
    proc = cli("run", "--clock-uncertainty", "0", "--data", str(broken), "--amplitude", "6",
               "--out", str(tmp_path / "refused"), "--provenance", "customer")
    assert proc.returncode == 2, proc.stdout + proc.stderr


def test_a_failed_gate_exits_one(tmp_path):
    out = example(tmp_path, 6)
    proc = cli("run", "--clock-uncertainty", "0", "--data", str(out / "epochs.csv"),
               "--predictions", str(out / "predictions_inverted.csv"),
               "--out", str(tmp_path / "bad"), "--provenance", "customer", "--threshold", "0.02")
    assert proc.returncode == 1, proc.stdout + proc.stderr


def test_an_internal_error_does_not_read_as_a_failed_model(tmp_path, monkeypatch, capsys):
    from cnseeg_audit import cli

    def boom(parser, args):
        raise RuntimeError("injected")

    monkeypatch.setattr(cli, "_dispatch", boom)
    code = cli.main(["version"])
    assert code == 70
    captured = capsys.readouterr()
    assert "not judged: internal error" in captured.err
    assert "RuntimeError" in captured.err


def test_the_three_places_agree_about_the_run(tmp_path):
    for cases, expected in ((6, "passed"), (3, "undecided")):
        out = example(tmp_path, cases)
        name = "run-%d" % cases
        proc = run(tmp_path, out, name)
        summary = json.loads((tmp_path / name / "gates.json").read_text())["summary"]
        assert summary["state"] == expected
        assert summary["exit_code"] == proc.returncode
        assert "run state: %s (exit %d)" % (expected, proc.returncode) in proc.stdout


def test_a_refused_rerun_does_not_leave_yesterdays_pass(tmp_path):
    """Claude's round 43 point: a refusal used to return before touching the output directory."""
    out = example(tmp_path, 6)
    run_dir = tmp_path / "same"
    good = cli("run", "--clock-uncertainty", "0", "--data", str(out / "epochs.csv"),
               "--predictions", str(out / "predictions.csv"), "--out", str(run_dir),
               "--provenance", "customer", "--threshold", "0.02")
    assert good.returncode == 0
    assert (run_dir / "gates.json").exists()

    broken = tmp_path / "broken.csv"
    broken.write_text("case_id,t,observed\nA,1,2\n")
    refused = cli("run", "--clock-uncertainty", "0", "--data", str(broken), "--amplitude", "6",
                  "--out", str(run_dir), "--provenance", "customer")
    assert refused.returncode == 2
    assert "still holds" in refused.stderr
    marker = json.loads((run_dir / "refused.json").read_text())
    assert marker["state"] == "refused"
    assert marker["exit_code"] == 2
    assert "gates.json" in marker["stale_artefacts"]
    assert "does not describe this input" in marker["statement"]
    # Naming the leftovers is not enough: yesterday's verdict must not sit at today's path.
    assert not (run_dir / "gates.json").exists()
    assert not (run_dir / "report.md").exists()
    assert (run_dir / marker["superseded_dir"] / "gates.json").exists()
    assert "gates.json" in marker["moved_aside"]
    assert marker["superseded_dir"].startswith("superseded-by-refusal/")


def test_a_third_use_of_the_directory_keeps_both_quarantines(tmp_path):
    """Round 49, all three: a fixed quarantine folder overwrites or nests on a second refusal."""
    out = example(tmp_path, 6)
    run_dir = tmp_path / "reused"
    broken = tmp_path / "broken.csv"
    broken.write_text("case_id,t,observed\nA,1,2\n")

    def good(name):
        return cli("run", "--clock-uncertainty", "0", "--data", str(out / "epochs.csv"),
                   "--predictions", str(out / "predictions.csv"), "--out", str(run_dir),
                   "--provenance", "customer", "--threshold", "0.02")

    def refused():
        return cli("run", "--clock-uncertainty", "0", "--data", str(broken), "--amplitude", "6",
                   "--out", str(run_dir), "--provenance", "customer")

    assert good("first").returncode == 0
    assert refused().returncode == 2
    first = json.loads((run_dir / "refused.json").read_text())["superseded_dir"]
    assert good("second").returncode == 0
    assert refused().returncode == 2
    second = json.loads((run_dir / "refused.json").read_text())["superseded_dir"]

    assert first != second, "each refusal needs its own folder"
    for folder in (first, second):
        assert (run_dir / folder / "gates.json").exists()
    assert not (run_dir / "gates.json").exists()
    # nothing nested itself inside an earlier quarantine
    assert not (run_dir / first / "superseded-by-refusal").exists()
