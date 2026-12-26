"""The package installs, imports and answers on the command line."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(*args):
    return subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", *args],
                          cwd=str(ROOT), capture_output=True, text=True)


def test_help_exits_zero():
    out = run("--help")
    assert out.returncode == 0
    assert "cnseeg-audit" in out.stdout


def test_version_plain():
    out = run("version")
    assert out.returncode == 0
    assert out.stdout.strip().startswith("cnseeg-audit ")


def test_version_json():
    out = run("version", "--json")
    assert out.returncode == 0
    payload = json.loads(out.stdout)
    assert payload["name"] == "cnseeg-audit"
    assert payload["version"]


def test_import_package():
    import cnseeg_audit
    assert cnseeg_audit.__version__
