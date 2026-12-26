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


def make_repo(tmp_path, rows, tags, suite_tests=3):
    """A throwaway repository with a STEPS.md, a tiny suite and the tags given."""
    import os
    import subprocess as sp
    root = tmp_path / "repo"
    (root / "audit" / "tests").mkdir(parents=True)
    (root / "checks").mkdir()
    body = "# Steps\n\n| step | what | verification |\n|---|---|---|\n"
    body += "".join("| %03d | thing %d | (%d passed) |\n" % (number, number, suite_tests)
                    for number in rows)
    (root / "audit" / "STEPS.md").write_text(body)
    (root / "audit" / "tests" / "test_one.py").write_text(
        "".join("def test_%d():\n    assert True\n" % index for index in range(suite_tests)))
    (root / "checks" / "check_steps_log.py").write_text(
        (ROOT.parent / "checks" / "check_steps_log.py").read_text())
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
           "PATH": os.environ.get("PATH", "")}
    sp.run(["git", "init", "-q"], cwd=str(root), env=env, check=True)
    sp.run(["git", "add", "-A"], cwd=str(root), env=env, check=True)
    sp.run(["git", "commit", "-qm", "one"], cwd=str(root), env=env, check=True)
    for name in tags:
        sp.run(["git", "tag", name], cwd=str(root), env=env, check=True)
    return root


def run_check(root):
    import subprocess as sp
    return sp.run([sys.executable, str(root / "checks" / "check_steps_log.py"), str(root)],
                  capture_output=True, text=True)


def test_a_clean_history_passes(tmp_path):
    root = make_repo(tmp_path, rows=[1], tags=["step-001"])
    proc = run_check(root)
    assert proc.returncode == 0, proc.stdout


def test_a_hole_in_the_numbering_is_named(tmp_path):
    import subprocess as sp
    root = make_repo(tmp_path, rows=[1], tags=["step-001"])
    (root / "audit" / "STEPS.md").write_text(
        (root / "audit" / "STEPS.md").read_text() + "| 003 | skipped two | (3 passed) |\n")
    sp.run(["git", "commit", "-qam", "three"], cwd=str(root), check=True)
    sp.run(["git", "tag", "step-003"], cwd=str(root), check=True)
    proc = run_check(root)
    assert proc.returncode == 1
    assert "holes at [2]" in proc.stdout


def test_two_tags_on_one_commit_are_named(tmp_path):
    root = make_repo(tmp_path, rows=[1], tags=["step-001", "step-002"])
    proc = run_check(root)
    assert proc.returncode == 1
    assert "all point at commit" in proc.stdout


def test_a_row_that_is_not_in_its_tags_commit_is_named(tmp_path):
    import subprocess as sp
    root = make_repo(tmp_path, rows=[1], tags=["step-001"])
    (root / "audit" / "STEPS.md").write_text(
        (root / "audit" / "STEPS.md").read_text() + "| 002 | added later | (3 passed) |\n")
    sp.run(["git", "commit", "-qam", "two"], cwd=str(root), check=True)
    sp.run(["git", "tag", "step-002"], cwd=str(root), check=True)
    sp.run(["git", "tag", "-f", "step-002", "step-001"], cwd=str(root), check=True)
    proc = run_check(root)
    assert proc.returncode == 1
    assert "all point at commit" in proc.stdout or "ends at row" in proc.stdout
