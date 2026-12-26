"""The customer path: their table, their model, our gates."""
import json
import subprocess
import sys
from pathlib import Path

from cnseeg_audit import models, synthetic

ROOT = Path(__file__).resolve().parent.parent


def write_inputs(tmp_path, n_cases=2, epochs=400, break_case=None):
    cases = synthetic.generate_arm(seed=11, share=0.51, n_cases=n_cases, epochs=epochs)
    lines = ["case_id,t,ce,observed,artifact"]
    for case in cases:
        for i in range(len(case["t"])):
            observed = case["observed"][i]
            if break_case and case["case_id"] == break_case and i == 3:
                observed = float("nan")
            lines.append("%s,%.3f,%.6f,%.6f,%d" % (
                case["case_id"], case["t"][i], case["ce"][i], observed, int(case["artifact"][i])))
    data = tmp_path / "epochs.csv"
    data.write_text("\n".join(lines) + "\n")

    preds = ["case_id,prediction"]
    for case in cases:
        for value in models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0).predict(case["ce"]):
            preds.append("%s,%.6f" % (case["case_id"], value))
    predictions = tmp_path / "pred.csv"
    predictions.write_text("\n".join(preds) + "\n")
    return data, predictions


def run_cli(*args):
    return subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "run", *args],
                          cwd=str(ROOT), capture_output=True, text=True)


def test_the_customer_path_scores_cases_and_writes_artefacts(tmp_path):
    data, preds = write_inputs(tmp_path)
    out = tmp_path / "audit"
    proc = run_cli("--data", str(data), "--predictions", str(preds), "--out", str(out),
                   "--threshold", "0.02", "--provenance", "customer")
    assert proc.returncode == 0, proc.stderr
    result = json.loads((out / "gates.json").read_text())
    assert result["cases"] == 2
    assert result["synthetic_only"] is False
    assert result["counts"] == {"submitted": 2, "scored": 2, "rejected": 0}
    for name in ("gates.json", "credibility_matrix.json", "report.md", "report.html", "manifest.json"):
        assert (out / name).exists(), name


def test_a_real_run_is_not_labelled_synthetic(tmp_path):
    data, preds = write_inputs(tmp_path)
    out = tmp_path / "audit"
    run_cli("--data", str(data), "--predictions", str(preds), "--out", str(out),
            "--threshold", "0.02", "--provenance", "customer")
    matrix = json.loads((out / "credibility_matrix.json").read_text())
    gaps = [g["gap"] for g in matrix["evidence_gaps"]]
    assert "real-world validation evidence" not in gaps
    assert any("not assessed" in g for g in gaps)


def test_a_rejected_case_is_named_and_the_rest_still_run(tmp_path):
    data, preds = write_inputs(tmp_path, n_cases=2, break_case="syn-000")
    out = tmp_path / "audit"
    proc = run_cli("--data", str(data), "--predictions", str(preds), "--out", str(out), "--threshold", "0.02")
    assert proc.returncode != 0
    assert "syn-000" in proc.stdout
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["rejected_cases"]
    assert manifest["rejected_cases"][0]["case_id"] == "syn-000"


def test_the_manifest_hashes_the_customer_inputs(tmp_path):
    data, preds = write_inputs(tmp_path)
    out = tmp_path / "audit"
    run_cli("--data", str(data), "--predictions", str(preds), "--out", str(out), "--threshold", "0.02")
    manifest = json.loads((out / "manifest.json").read_text())
    hashed = {Path(i["path"]).name for i in manifest["inputs"]}
    assert {"epochs.csv", "pred.csv"} <= hashed


def test_an_audit_without_a_model_is_refused(tmp_path):
    data, _ = write_inputs(tmp_path)
    proc = run_cli("--data", str(data), "--out", str(tmp_path / "x"))
    assert proc.returncode != 0
    assert "predictions or --amplitude" in (proc.stderr + proc.stdout)


def test_a_builtin_model_can_be_audited_instead(tmp_path):
    data, _ = write_inputs(tmp_path)
    out = tmp_path / "audit"
    proc = run_cli("--data", str(data), "--amplitude", "6", "--out", str(out), "--threshold", "0.02")
    assert proc.returncode == 0, proc.stderr
    assert json.loads((out / "gates.json").read_text())["cases"] == 2


def test_provenance_is_declared_never_inferred(tmp_path):
    data, preds = write_inputs(tmp_path)
    out = tmp_path / "audit"
    run_cli("--data", str(data), "--predictions", str(preds), "--out", str(out), "--threshold", "0.02")
    result = json.loads((out / "gates.json").read_text())
    assert result["synthetic_only"] is True, "a run must not upgrade itself to real data by being pointed at a CSV"


def test_zero_scored_cases_exits_non_zero(tmp_path):
    data, preds = write_inputs(tmp_path)
    out = tmp_path / "audit"
    proc = run_cli("--data", str(data), "--predictions", str(preds), "--out", str(out),
                   "--threshold", "0.000001")
    assert proc.returncode != 0
    assert json.loads((out / "gates.json").read_text())["cases"] == 0


def test_a_case_missing_one_prediction_is_rejected_by_name(tmp_path):
    data, preds = write_inputs(tmp_path, n_cases=2)
    rows = preds.read_text().splitlines()
    last = max(i for i, row in enumerate(rows) if row.startswith("syn-001,"))
    rows.pop(last)  # syn-001 is now one prediction short
    preds.write_text("\n".join(rows) + "\n")
    out = tmp_path / "audit"
    proc = run_cli("--data", str(data), "--predictions", str(preds), "--out", str(out),
                   "--threshold", "0.02", "--provenance", "customer")
    assert proc.returncode != 0
    manifest = json.loads((out / "manifest.json").read_text())
    rejected = {r["case_id"] for r in manifest["rejected_cases"]}
    assert "syn-001" in rejected
