"""The worked example in examples/README.md, executed as written.

A README is a claim about what the software does. This test runs the commands the
README gives and asserts the outcome the README promises.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def cli(*args):
    return subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", *args],
                          cwd=str(ROOT), capture_output=True, text=True)


def test_the_example_writes_three_files(tmp_path):
    out = tmp_path / "customer"
    proc = cli("example", "--out", str(out))
    assert proc.returncode == 0, proc.stderr
    for name in ("epochs.csv", "predictions.csv", "predictions_inverted.csv"):
        assert (out / name).exists(), name


def test_the_documented_good_run_passes(tmp_path):
    out = tmp_path / "customer"
    cli("example", "--out", str(out))
    run = cli("run", "--clock-uncertainty", "0", "--data", str(out / "epochs.csv"), "--predictions", str(out / "predictions.csv"),
              "--out", str(tmp_path / "good"), "--provenance", "customer", "--threshold", "0.02")
    assert run.returncode == 0, run.stdout + run.stderr
    result = json.loads((tmp_path / "good" / "gates.json").read_text())
    assert result["cases"] == 6
    assert result["summary"]["failed"] == 0
    assert result["summary"]["indeterminate"] == 0


def test_the_documented_inverted_run_fails(tmp_path):
    out = tmp_path / "customer"
    cli("example", "--out", str(out))
    run = cli("run", "--clock-uncertainty", "0", "--data", str(out / "epochs.csv"), "--predictions", str(out / "predictions_inverted.csv"),
              "--out", str(tmp_path / "lagged"), "--provenance", "customer", "--threshold", "0.02")
    assert run.returncode != 0
    result = json.loads((tmp_path / "lagged" / "gates.json").read_text())
    assert result["gates"]["amplitude_sign"]["status"] == "fail"


def test_the_default_threshold_still_scores_this_400_epoch_example(tmp_path):
    # documented in examples/README.md: the default is not zero for this case length,
    # it is zero for the 200-epoch case in tests/test_run.py
    out = tmp_path / "customer"
    cli("example", "--out", str(out))
    run = cli("run", "--clock-uncertainty", "0", "--data", str(out / "epochs.csv"), "--predictions", str(out / "predictions.csv"),
              "--out", str(tmp_path / "default"), "--provenance", "customer")
    result = json.loads((tmp_path / "default" / "gates.json").read_text())
    assert result["cases"] == 6


def test_the_example_is_marked_synthetic_and_cannot_be_relabelled(tmp_path):
    out = tmp_path / "customer"
    cli("example", "--out", str(out))
    assert (out / "SYNTHETIC.json").exists()
    run = cli("run", "--clock-uncertainty", "0", "--data", str(out / "epochs.csv"), "--predictions", str(out / "predictions.csv"),
              "--out", str(tmp_path / "relabelled"), "--provenance", "customer", "--threshold", "0.02")
    assert run.returncode == 0, run.stdout + run.stderr
    result = json.loads((tmp_path / "relabelled" / "gates.json").read_text())
    assert result["synthetic_only"] is True, "a generated table must not be recorded as customer evidence"
    assert "marked synthetic" in run.stdout


def test_an_unmarked_table_still_honours_the_declared_provenance(tmp_path):
    out = tmp_path / "customer"
    cli("example", "--out", str(out))
    (out / "SYNTHETIC.json").unlink()
    run = cli("run", "--clock-uncertainty", "0", "--data", str(out / "epochs.csv"), "--predictions", str(out / "predictions.csv"),
              "--out", str(tmp_path / "declared"), "--provenance", "customer", "--threshold", "0.02")
    assert run.returncode == 0, run.stdout + run.stderr
    assert json.loads((tmp_path / "declared" / "gates.json").read_text())["synthetic_only"] is False
