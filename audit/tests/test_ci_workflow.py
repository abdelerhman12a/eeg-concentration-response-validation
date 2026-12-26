"""This repository does not carry a CI workflow, on purpose.

It had one, added by step-022, running the suite and the demo on every push to the steps
branch. It failed on the runner while passing here - the runner installs the package with
`pip install -e .`, which trips the same old-setuptools problem the packaging step records -
and every red run is an email to the repository owner's address. He did not ask for a CI on
this repository, and a red badge on a public repository is his to be annoyed by, not mine to
leave there. The checks still run: `bash run_all.sh` and `pytest tests` locally, and the
bundle a reviewer gets carries its own re-execution.

If CI is wanted later it belongs to whoever will watch it, and it should be green before it
lands.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT.parent / ".github" / "workflows" / "verify.yml"


def test_no_workflow_is_committed():
    assert not WORKFLOW.exists(), (
        "a workflow was added back; check it is green on the runner before it emails the owner")


def test_the_local_checks_it_replaced_still_exist():
    assert (ROOT.parent / "run_all.sh").exists()
    assert (ROOT.parent / "checks" / "check_docs_consistency.py").exists()
