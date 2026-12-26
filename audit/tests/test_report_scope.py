"""Round 34: the report has to say what it is, before it says anything else.

All three reviewers put the same risk first: a credibility matrix next to PASS badges reads
as clinical or regulatory validation, when it is a computational check of one model against
one dataset. So every report opens with a scope statement, and the test pins it above the
first gate table rather than buried in a footer.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def cli(*args):
    return subprocess.run([sys.executable, "-m", "cnseeg_audit.cli"] + [str(a) for a in args],
                          capture_output=True, text=True, cwd=str(ROOT))


def test_the_report_opens_with_what_it_does_not_establish(tmp_path):
    assert cli("demo", "--out", tmp_path / "demo").returncode == 0
    markdown = (tmp_path / "demo" / "report.md").read_text()
    opening = markdown.split("| Gate |")[0]
    assert "What this report establishes" in opening
    assert "not a clinical validation" in opening
    assert "not a regulatory submission" in opening
    assert "not establish that the model is biologically correct" in opening

    html_text = (tmp_path / "demo" / "report.html").read_text()
    assert html_text.index("What this report establishes") < html_text.index("<table>")


def test_a_withheld_verdict_keeps_the_scope_statement(tmp_path):
    """The scope is not a property of a clean run: it is the first thing the reader sees."""
    from cnseeg_audit import report

    result = {
        "model": {"name": "test model"},
        "counts": {"submitted": 1, "rejected": 0},
        "cases": 1,
        "summary": {"passed": 0, "failed": 1, "gates": 1},
        "gates": {"a": {"question": "q", "status": "fail", "metrics": {}}},
        "verdict_withheld": {"reason": "clock_unstated", "statement": "no clock was stated"},
    }
    text = report.markdown(result, None)
    assert text.index("What this report establishes") < text.index("Verdict withheld")
