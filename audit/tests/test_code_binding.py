"""A run says which code made it, and verify refuses a different one.

Rounds 45: the run recorded its inputs and its version string, and a version string is the same
for a patched build as for a clean one. The run now carries a hash of the package source, and
verify compares that before it compares any number.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from cnseeg_audit import runschema, verify

ROOT = Path(__file__).resolve().parent.parent


def cli(*args):
    return subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", *args],
                          cwd=str(ROOT), capture_output=True, text=True)


@pytest.fixture()
def run_dir(tmp_path):
    out = tmp_path / "run"
    proc = cli("demo", "--out", str(out))
    assert proc.returncode == 0, proc.stderr
    return out


def test_the_run_records_the_code_that_made_it(run_dir):
    result = json.loads((run_dir / "gates.json").read_text())
    code = result["code"]
    assert len(code["sha256"]) == 64
    assert code["files"] > 5
    assert code["sha256"] == runschema.code_fingerprint()["sha256"]


def test_verify_refuses_a_run_made_by_different_code(run_dir):
    path = run_dir / "gates.json"
    result = json.loads(path.read_text())
    result["code"]["sha256"] = "0" * 64
    path.write_text(json.dumps(result, indent=2))
    with pytest.raises(runschema.RunSchemaError) as excinfo:
        verify.verify_run(run_dir)
    message = str(excinfo.value)
    assert "made by different code" in message
    assert "were not compared" in message


def test_verify_refuses_a_run_with_no_fingerprint(run_dir):
    path = run_dir / "gates.json"
    result = json.loads(path.read_text())
    del result["code"]
    path.write_text(json.dumps(result, indent=2))
    with pytest.raises(runschema.RunSchemaError) as excinfo:
        verify.verify_run(run_dir)
    assert "no code fingerprint" in str(excinfo.value)


def test_the_command_exits_two_on_a_code_mismatch(run_dir):
    path = run_dir / "gates.json"
    result = json.loads(path.read_text())
    result["code"]["sha256"] = "1" * 64
    path.write_text(json.dumps(result, indent=2))
    proc = cli("verify", "--run-dir", str(run_dir))
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "different code" in proc.stderr


def test_a_comment_in_the_package_changes_the_fingerprint(tmp_path):
    package = tmp_path / "pkg"
    package.mkdir()
    (package / "a.py").write_text("x = 1\n")
    before = runschema.code_fingerprint(package)["sha256"]
    (package / "a.py").write_text("x = 1\n# a comment\n")
    after = runschema.code_fingerprint(package)["sha256"]
    assert before != after
