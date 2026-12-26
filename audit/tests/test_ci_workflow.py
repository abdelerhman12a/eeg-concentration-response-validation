"""The CI workflow runs the commands that pass locally, and nothing else.

It cannot be executed here, so this test checks the file is consistent with the
repository rather than claiming the workflow has run.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT.parent / ".github" / "workflows" / "verify.yml"


def test_the_workflow_exists():
    assert WORKFLOW.exists()


def test_it_runs_the_test_suite_and_the_demo():
    text = WORKFLOW.read_text()
    assert "python -m pytest tests -q" in text
    assert "python -m cnseeg_audit.cli demo" in text
    assert "run_all.sh" in text


def test_it_pins_a_python_version():
    assert 'python-version: "3.11"' in WORKFLOW.read_text()


def test_it_has_no_tabs_which_would_break_yaml():
    assert "\t" not in WORKFLOW.read_text()


def test_the_commands_it_runs_exist_in_the_repository():
    text = WORKFLOW.read_text()
    if "run_all.sh" in text:
        assert (ROOT.parent / "run_all.sh").exists()
    if "check_docs_consistency.py" in text:
        assert (ROOT.parent / "checks" / "check_docs_consistency.py").exists()
