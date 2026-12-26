"""The artefacts carry a schema a customer's quality system can check."""
import json
import subprocess
import sys
from pathlib import Path

from cnseeg_audit import jsonschema

ROOT = Path(__file__).resolve().parent.parent


def demo(tmp_path):
    out = tmp_path / "run"
    subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "demo", "--out", str(out)],
                   cwd=str(ROOT), capture_output=True, text=True)
    return out


def test_the_demo_artefacts_satisfy_their_schemas(tmp_path):
    out = demo(tmp_path)
    assert jsonschema.validate_file(out / "gates.json", "gates.schema.json") == []
    assert jsonschema.validate_file(out / "credibility_matrix.json", "credibility_matrix.schema.json") == []


def test_an_invalid_status_is_rejected(tmp_path):
    out = demo(tmp_path)
    payload = json.loads((out / "gates.json").read_text())
    payload["gates"]["amplitude_sign"]["status"] = "maybe"
    problems = jsonschema.validate(payload, jsonschema.load("gates.schema.json"))
    assert any("maybe" in p for p in problems)


def test_a_missing_required_key_is_rejected(tmp_path):
    out = demo(tmp_path)
    payload = json.loads((out / "gates.json").read_text())
    del payload["counts"]
    problems = jsonschema.validate(payload, jsonschema.load("gates.schema.json"))
    assert any("counts" in p for p in problems)


def test_the_matrix_may_not_claim_regulatory_status(tmp_path):
    out = demo(tmp_path)
    payload = json.loads((out / "credibility_matrix.json").read_text())
    payload["regulatory_status"] = "submitted_to_fda"
    problems = jsonschema.validate(payload, jsonschema.load("credibility_matrix.schema.json"))
    assert problems


def test_a_null_activity_rigor_is_allowed_and_a_string_is_not(tmp_path):
    out = demo(tmp_path)
    payload = json.loads((out / "credibility_matrix.json").read_text())
    payload["factors"]["validation"]["activity_rigor"] = None
    assert jsonschema.validate(payload, jsonschema.load("credibility_matrix.schema.json")) == []
    payload["factors"]["validation"]["activity_rigor"] = "high"
    assert jsonschema.validate(payload, jsonschema.load("credibility_matrix.schema.json"))
