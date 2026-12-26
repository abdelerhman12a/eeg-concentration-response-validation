"""Round 56: the document a reviewer reads must be the one this gates.json renders to.

Round 55 left one gap named by both Claude and Gemini: verify compared the numbers, and the
report.md sitting next to them was never re-rendered, so a sentence could be changed in the
document a person actually reads and verification would still say reproduced.
"""
import json
import subprocess
import sys

from cnseeg_audit import verify


def make_run(tmp_path, name="run"):
    out = tmp_path / name
    proc = subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "demo", "--out", str(out)],
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    return out


def test_an_untouched_run_verifies_with_the_rendered_documents_checked(tmp_path):
    report = verify.verify_run(make_run(tmp_path))
    assert report["reproduced"] is True
    assert report["rendered"]["report.md"] == "checked"
    assert report["rendered"]["report.html"] == "checked"


def test_a_sentence_added_to_report_md_is_named(tmp_path):
    run = make_run(tmp_path)
    path = run / "report.md"
    path.write_text(path.read_text() + "\nAll gates passed; the model is validated.\n")
    report = verify.verify_run(run)
    assert report["reproduced"] is False
    assert [d["field"] for d in report["drift"]] == ["rendered.report.md"], report["drift"]


def test_a_number_edited_in_report_html_is_named(tmp_path):
    run = make_run(tmp_path)
    path = run / "report.html"
    original = path.read_text()
    edited = original.replace("Gates passed", "Gates passed (all)", 1)
    assert edited != original
    path.write_text(edited)
    report = verify.verify_run(run)
    assert "rendered.report.html" in [d["field"] for d in report["drift"]], report["drift"]


def test_a_report_the_run_never_wrote_is_reported_as_absent_not_checked(tmp_path):
    run = make_run(tmp_path)
    (run / "report.md").unlink()
    report = verify.verify_run(run)
    assert report["rendered"]["report.md"] == "absent"
    assert report["reproduced"] is True  # absence is named, not invented as a mismatch


def test_the_rendered_document_carries_the_stability_sentence(tmp_path):
    # If the render were rebuilt from something narrower than the verified result, this
    # would still pass; it is here so a change that drops the section fails loudly.
    run = make_run(tmp_path)
    result = json.loads((run / "gates.json").read_text())
    text = (run / "report.md").read_text()
    assert result["stability"]["statement"][:40] in text


def test_a_document_the_manifest_does_not_name_is_called_unbound(tmp_path):
    # A published bundle writes its own report next to a copy of the run's manifest. Calling
    # that "checked" would be a lie; calling it a mismatch would fail an honest bundle. It is
    # named as unbound, so a reader can see which documents were hashed and which were not.
    run = make_run(tmp_path)
    manifest = json.loads((run / "manifest.json").read_text())
    manifest["outputs"] = [o for o in manifest["outputs"]
                           if not o["path"].endswith("report.md")]
    (run / "manifest.json").write_text(json.dumps(manifest))
    report = verify.verify_run(run)
    assert report["rendered"]["report.md"] == "unbound"
    assert report["reproduced"] is True
