"""Round 9's tests: the renderer may not say more than the run did.

Each test here comes from a specific criticism of a generated report. The one
that matters most is `test_a_gate_without_a_status_is_never_green`: a renderer
that defaults to green turns "we did not assess this" into "this passed".
"""
import copy
import json

import pytest

from cnseeg_audit import publish, runschema


def run_fixture():
    result = {
        "model": {"name": "Emax amp=6.0"},
        "synthetic_only": False,
        "cases": 6,
        "counts": {"submitted": 7, "scored": 6, "rejected": 1},
        "gates": {
            "amplitude_sign": {"question": "Does the model's sign agree with the cohort?",
                               "status": "pass", "metrics": {"agreement": 1.0},
                               "threshold": {"expect": "agreement == 1"}},
            "attributable_share": {"question": "Does lag collapse the attributable share?",
                                   "status": "pass", "metrics": {"share": 0.235},
                                   "threshold": {"expect": "share < 0.4"}},
            "mask_sensitivity": {"question": "Is the mask the signal?",
                                 "status": "fail", "metrics": {"ratio": 28.0276},
                                 "threshold": {"expect": "ratio < 10"}},
        },
        "summary": {"gates": 3, "passed": 2, "failed": 1},
        "config": {"maintenance_threshold": 0.002, "ratio_band": [0.5, 2.0]},
    }
    return runschema.annotate(result, harness_version="0.1.0")


def test_every_gate_carries_its_own_verdict():
    result = run_fixture()
    md = publish.markdown(result)
    assert "| amplitude_sign | PASS |" in md
    assert "| mask_sensitivity | FAIL |" in md


def test_a_gate_without_a_status_is_never_green():
    result = run_fixture()
    del result["gates"]["amplitude_sign"]["status"]
    md = publish.markdown(result)
    page = publish.html_document(result)
    assert "amplitude_sign | NOT ASSESSED" in md
    assert "amplitude_sign: NOT ASSESSED" in md
    assert '<tr><td>amplitude_sign</td><td class="grey">NOT ASSESSED</td>' in page
    assert '<h2>amplitude_sign: <span class="grey">NOT ASSESSED</span></h2>' in page
    # only the one gate that still has a verdict may be green
    assert page.count('class="green">PASS') == 2
    assert "no run-level result is claimed" in md
    assert "All 3 gates were assessed" not in md


def test_an_unknown_status_is_not_assessed_rather_than_printed_raw():
    result = run_fixture()
    result["gates"]["lag_sensitivity"] = {"question": "q", "status": "probably_fine", "metrics": {}}
    md = publish.markdown(result)
    assert "probably_fine" not in md
    assert "lag_sensitivity | NOT ASSESSED" in md


def test_a_failing_gate_whose_metrics_look_fine_stays_failing():
    """The renderer never re-derives a verdict from the numbers."""
    result = run_fixture()
    result["gates"]["mask_sensitivity"]["metrics"] = {"ratio": 0.01}
    result["gates"]["mask_sensitivity"]["threshold"] = {"expect": "ratio < 10"}
    md = publish.markdown(result)
    assert "mask_sensitivity: FAIL" in md
    assert "mask_sensitivity: PASS" not in md


def test_rounding_cannot_make_a_miss_look_like_a_hit():
    """A value just over its threshold must not print as the threshold."""
    result = run_fixture()
    result["gates"]["mask_sensitivity"]["metrics"] = {"ratio": 0.10000004}
    result["gates"]["mask_sensitivity"]["threshold"] = {"expect": "ratio <= 0.1"}
    md = publish.markdown(result)
    assert "0.10000004" in md
    assert "| ratio | 0.1 |" not in md


def test_case_text_cannot_break_the_document():
    result = run_fixture()
    result["model"] = {"name": '<script>alert("x")</script>'}
    result["gates"]["amplitude_sign"]["question"] = "</td></tr><img src=http://evil.example/x>"
    page = publish.html_document(result)
    assert "<script>alert" not in page
    assert "evil.example/x>" not in page
    assert "&lt;script&gt;" in page
    assert "http://evil.example" in page  # escaped as text, never as an attribute


def test_the_document_asks_nothing_of_the_network():
    page = publish.html_document(run_fixture())
    lowered = page.lower()
    assert "<link" not in lowered
    assert "src=" not in lowered
    assert "@import" not in lowered
    assert "url(" not in lowered


def test_rendering_twice_gives_the_same_bytes(tmp_path):
    result = run_fixture()
    assert publish.markdown(result) == publish.markdown(copy.deepcopy(result))
    assert publish.html_document(result) == publish.html_document(copy.deepcopy(result))


def test_a_changed_number_changes_the_page():
    result = run_fixture()
    before = publish.markdown(result)
    result["gates"]["mask_sensitivity"]["metrics"]["ratio"] = 41.5
    after = publish.markdown(result)
    assert "28.0276" in before and "28.0276" not in after
    assert "41.5" in after


def test_synthetic_runs_say_so_at_the_top():
    result = run_fixture()
    result["synthetic_only"] = True
    md = publish.markdown(result)
    page = publish.html_document(result)
    assert md.splitlines()[2].startswith("> **Synthetic data.**")
    assert "Synthetic data." in page
    assert "not evidence about any model on real recordings" in page


def test_attrition_sits_beside_the_verdicts():
    result = run_fixture()
    md = publish.markdown(result)
    assert "| rejected | 1 |" in md
    assert "6 of 7 cases scored" in md


def test_render_writes_both_documents_from_the_run_directory(tmp_path):
    (tmp_path / "gates.json").write_text(json.dumps(run_fixture()))
    paths = publish.render_run(tmp_path)
    assert (tmp_path / "rendered" / "report.md").exists()
    assert (tmp_path / "rendered" / "report.html").exists()
    assert paths["tally"]["grey"] == 0
    assert paths["tally"]["red"] == 1


def test_render_refuses_a_directory_that_holds_no_run(tmp_path):
    with pytest.raises(SystemExit) as exc:
        publish.render_run(tmp_path)
    assert "does not create one" in str(exc.value)


def test_render_keeps_a_report_it_did_not_write(tmp_path):
    (tmp_path / "gates.json").write_text(json.dumps(run_fixture()))
    (tmp_path / "rendered").mkdir()
    (tmp_path / "rendered" / "report.md").write_text("# a report with a credibility matrix\n")
    with pytest.raises(SystemExit) as exc:
        publish.render_run(tmp_path)
    assert "already holds a different document" in str(exc.value)
    assert (tmp_path / "rendered" / "report.md").read_text().startswith("# a report with")


def test_rendering_the_same_run_twice_is_allowed(tmp_path):
    (tmp_path / "gates.json").write_text(json.dumps(run_fixture()))
    first = publish.render_run(tmp_path)
    second = publish.render_run(tmp_path)
    assert first["markdown"] == second["markdown"]


def test_a_run_from_an_unknown_schema_version_is_refused(tmp_path):
    result = run_fixture()
    result["schema_version"] = "2.0"
    (tmp_path / "gates.json").write_text(json.dumps(result))
    with pytest.raises(SystemExit) as exc:
        publish.render_run(tmp_path)
    assert "refusing it" in str(exc.value)
    assert not (tmp_path / "rendered" / "report.md").exists()


def test_a_run_with_no_schema_version_is_refused(tmp_path):
    result = run_fixture()
    del result["schema_version"]
    (tmp_path / "gates.json").write_text(json.dumps(result))
    with pytest.raises(SystemExit) as exc:
        publish.render_run(tmp_path)
    assert "no schema_version" in str(exc.value)


def test_a_stale_document_is_renamed_when_a_render_is_refused(tmp_path):
    """Yesterday's page must not stay there looking current."""
    (tmp_path / "gates.json").write_text(json.dumps(run_fixture()))
    publish.render_run(tmp_path)
    assert (tmp_path / "rendered" / "report.html").exists()
    broken = run_fixture()
    broken["schema_version"] = "9.9"
    (tmp_path / "gates.json").write_text(json.dumps(broken))
    with pytest.raises(SystemExit) as exc:
        publish.render_run(tmp_path)
    assert "renamed" in str(exc.value)
    assert not (tmp_path / "rendered" / "report.html").exists()
    assert (tmp_path / "rendered" / "report.html.stale").exists()


def test_a_document_it_did_not_write_is_not_renamed(tmp_path):
    (tmp_path / "rendered").mkdir()
    (tmp_path / "rendered" / "report.md").write_text("# someone else's report\n")
    broken = run_fixture()
    broken["schema_version"] = "9.9"
    (tmp_path / "gates.json").write_text(json.dumps(broken))
    with pytest.raises(SystemExit):
        publish.render_run(tmp_path)
    assert (tmp_path / "rendered" / "report.md").read_text() == "# someone else's report\n"


def test_inputs_that_no_longer_match_stop_the_render(tmp_path):
    data = tmp_path / "epochs.csv"
    data.write_text("case_id,t\nA,0\n")
    result = run_fixture()
    runschema.annotate(result, harness_version="0.1.0",
                       inputs=[{"path": "epochs.csv", "sha256": runschema.sha256_file(data)}])
    (tmp_path / "gates.json").write_text(json.dumps(result))
    publish.render_run(tmp_path)  # unchanged file: renders
    data.write_text("case_id,t\nA,0\nA,1\n")  # the predictions changed under the run
    with pytest.raises(SystemExit) as exc:
        publish.render_run(tmp_path)
    assert "epochs.csv is mismatch" in str(exc.value)
    assert "does not describe the data on disk" in str(exc.value)


def test_a_verified_run_says_so_and_an_unrecorded_one_says_it_was_not_checked(tmp_path):
    data = tmp_path / "epochs.csv"
    data.write_text("case_id,t\nA,0\n")
    result = run_fixture()
    runschema.annotate(result, harness_version="0.1.0",
                       inputs=[{"path": "epochs.csv", "sha256": runschema.sha256_file(data)}])
    (tmp_path / "gates.json").write_text(json.dumps(result))
    publish.render_run(tmp_path)
    assert "still matches its hash" in (tmp_path / "rendered" / "report.md").read_text()

    bare = run_fixture()
    (tmp_path / "bare").mkdir()
    (tmp_path / "bare" / "gates.json").write_text(json.dumps(bare))
    publish.render_run(tmp_path / "bare")
    assert "Inputs not verified" in (tmp_path / "bare" / "rendered" / "report.md").read_text()


def test_the_report_states_where_the_threshold_came_from_and_what_it_was():
    result = run_fixture()
    result["gates"]["amplitude_sign"]["threshold_origin"] = "customer"
    result["gates"]["amplitude_sign"]["threshold_value"] = 0.002
    md = publish.markdown(result)
    assert "origin: customer; value 0.002" in md
    assert "Reason: every measured value met the threshold" in md
