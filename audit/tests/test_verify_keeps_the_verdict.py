"""Reproducing a run is not the same as passing it.

Round 46, Claude's point: verify exited 0 whenever the numbers reproduced, so a buyer's CI could
run `verify && release` on a run that failed a gate, had its verdict withheld, or left a gate
undecided. verify now answers with the run's own recorded exit code.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def cli(*args):
    return subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", *args],
                          cwd=str(ROOT), capture_output=True, text=True)


def example(tmp_path, cases):
    out = tmp_path / ("customer-%d" % cases)
    assert cli("example", "--cases", str(cases), "--out", str(out)).returncode == 0
    return out


def make_run(tmp_path, cases, predictions="predictions.csv", name="run"):
    out = example(tmp_path, cases)
    run_dir = tmp_path / name
    proc = cli("run", "--clock-uncertainty", "0", "--data", str(out / "epochs.csv"),
               "--predictions", str(out / predictions), "--out", str(run_dir),
               "--provenance", "customer", "--threshold", "0.02")
    return run_dir, proc


@pytest.mark.parametrize("cases, expected", [(6, 0), (3, 4)])
def test_verify_answers_with_the_runs_own_code(tmp_path, cases, expected):
    run_dir, ran = make_run(tmp_path, cases)
    assert ran.returncode == expected, ran.stdout + ran.stderr
    proc = cli("verify", "--run-dir", str(run_dir))
    assert proc.returncode == expected, proc.stdout + proc.stderr
    assert "reproduced every recorded number and verdict" in proc.stdout
    assert "the run itself: " in proc.stdout


def test_a_failing_run_does_not_verify_green(tmp_path):
    run_dir, ran = make_run(tmp_path, 6, predictions="predictions_inverted.csv")
    assert ran.returncode == 1, ran.stdout + ran.stderr
    proc = cli("verify", "--run-dir", str(run_dir))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    summary = json.loads((run_dir / "gates.json").read_text())["summary"]
    assert summary["state"] == "failed"


def test_a_run_records_the_interpreter_and_the_numeric_stack(tmp_path):
    run_dir, ran = make_run(tmp_path, 6)
    result = json.loads((run_dir / "gates.json").read_text())
    assert result["runtime"]["python"]
    assert result["runtime"]["numpy"]


def test_verify_names_an_environment_difference_without_refusing(tmp_path):
    # Gemini's and Claude's round 47 point: when numpy differs, a moved number is the stack, not
    # the data, and verify has to say so rather than let it read as tampering.
    run_dir, ran = make_run(tmp_path, 6)
    path = run_dir / "gates.json"
    result = json.loads(path.read_text())
    result["runtime"]["numpy"] = "0.0.0-other"
    path.write_text(json.dumps(result, indent=2))
    proc = cli("verify", "--run-dir", str(run_dir))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "environment differs" in proc.stdout
    assert "numpy recorded 0.0.0-other" in proc.stdout
    assert "not the data" in proc.stdout
