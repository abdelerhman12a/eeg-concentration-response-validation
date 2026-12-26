"""The README is the first thing a buyer runs, so it has to match the code."""
import re
from pathlib import Path

from cnseeg_audit import gates

ROOT = Path(__file__).resolve().parent.parent


def test_the_readme_exists_and_is_not_empty():
    text = (ROOT / "README.md").read_text()
    assert len(text) > 1000
    assert "cnseeg-audit demo" in text


def test_every_gate_in_the_code_is_named_in_the_readme():
    text = (ROOT / "README.md").read_text()
    for gate_id in gates.GATE_IDS:
        assert gate_id in text, gate_id


def test_the_readme_names_no_gate_that_does_not_exist():
    text = (ROOT / "README.md").read_text()
    named = set(re.findall(r"`([a-z_]+_(?:sign|share|sensitivity|control|baseline))`", text))
    assert named <= set(gates.GATE_IDS), named - set(gates.GATE_IDS)


def test_the_readme_lists_the_files_the_demo_writes():
    text = (ROOT / "README.md").read_text()
    for name in ("gates.json", "credibility_matrix.json", "report.md", "report.html", "manifest.json"):
        assert name in text, name


def test_the_pyproject_readme_pointer_resolves():
    pyproject = (ROOT / "pyproject.toml").read_text()
    match = re.search(r'readme\s*=\s*"([^"]+)"', pyproject)
    assert match, "pyproject must declare its readme"
    assert (ROOT / match.group(1)).exists()
