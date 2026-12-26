"""End to end: one command, five artefacts, no network."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run_demo(out, *args):
    return subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "demo", "--out", str(out), *args],
                          cwd=str(ROOT), capture_output=True, text=True)


def test_demo_writes_every_artefact(tmp_path):
    out = tmp_path / "run"
    proc = run_demo(out)
    assert proc.returncode == 0, proc.stderr
    for name in ("gates.json", "credibility_matrix.json", "report.md", "report.html", "manifest.json"):
        assert (out / name).exists(), name


def test_gates_json_holds_all_six_gates(tmp_path):
    out = tmp_path / "run"
    run_demo(out)
    result = json.loads((out / "gates.json").read_text())
    assert set(result["gates"]) == {"amplitude_sign", "attributable_share", "mask_sensitivity",
                                    "lag_sensitivity", "positive_control", "awake_baseline"}
    assert result["summary"]["passed"] == 6


def test_the_html_report_makes_no_external_requests(tmp_path):
    out = tmp_path / "run"
    run_demo(out)
    html = (out / "report.html").read_text()
    for forbidden in ("http://", "https://", "<script", "<link", "@import", "src="):
        assert forbidden not in html, forbidden


def test_the_markdown_report_names_every_gate(tmp_path):
    out = tmp_path / "run"
    run_demo(out)
    text = (out / "report.md").read_text()
    for gate_id in ("amplitude_sign", "attributable_share", "mask_sensitivity",
                    "lag_sensitivity", "positive_control", "awake_baseline"):
        assert gate_id in text


def test_the_manifest_hashes_every_output(tmp_path):
    out = tmp_path / "run"
    run_demo(out)
    man = json.loads((out / "manifest.json").read_text())
    hashed = {Path(o["path"]).name for o in man["outputs"]}
    assert {"gates.json", "credibility_matrix.json", "report.md", "report.html"} <= hashed
    assert all(len(o["sha256"]) == 64 for o in man["outputs"])


def test_the_same_seed_gives_the_same_numbers(tmp_path):
    a = tmp_path / "a"
    b = tmp_path / "b"
    run_demo(a, "--seed", "7")
    run_demo(b, "--seed", "7")
    assert (a / "gates.json").read_text() == (b / "gates.json").read_text()


def test_a_sign_flipped_model_fails_and_says_so(tmp_path):
    out = tmp_path / "bad"
    proc = run_demo(out, "--amplitude", "-6")
    assert proc.returncode != 0
    result = json.loads((out / "gates.json").read_text())
    assert result["gates"]["amplitude_sign"]["status"] == "fail"
    assert "FAIL" in (out / "report.md").read_text()


def test_the_demo_marks_itself_synthetic_only(tmp_path):
    out = tmp_path / "run"
    run_demo(out)
    result = json.loads((out / "gates.json").read_text())
    assert result["synthetic_only"] is True
    matrix = json.loads((out / "credibility_matrix.json").read_text())
    gaps = [g["gap"] for g in matrix["evidence_gaps"]]
    assert "real-world validation evidence" in gaps
