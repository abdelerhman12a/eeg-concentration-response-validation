"""The change log and the tags agree, enforced rather than trusted."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_the_change_log_and_the_tags_agree():
    proc = subprocess.run([sys.executable, str(ROOT.parent / "checks" / "check_steps_log.py")],
                          capture_output=True, text=True, cwd=str(ROOT.parent))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "PASS" in proc.stdout
