"""A caveat that lives in a later section is a caveat nobody quotes.

Round 40's point: the sentences got honest while the summary table still showed a bare status for
a gate whose verdict rests on an interval the report itself calls unvalidated. Passes are now
withheld at those counts (step 082), so the marker still matters for a fail, which stands.
"""
from cnseeg_audit import gates, models, report, synthetic


def run(n_cases):
    benchmark = synthetic.generate_benchmark(seed=11, n_cases=n_cases, epochs=400)
    return gates.run_all(benchmark[synthetic.ARMS[0]],
                         models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0),
                         benchmark=benchmark, synthetic_only=True)


def test_a_fail_on_an_unvalidated_interval_is_marked():
    gate = {"id": "x", "status": "fail", "question": "q",
            "metrics": {"decision_rests_on_interval": True, "interval_validated": False}}
    assert report.status_cell(gate) == "FAIL (interval not validated)"


def test_a_pass_on_a_validated_interval_is_not_marked():
    gate = {"id": "x", "status": "pass", "question": "q",
            "metrics": {"decision_rests_on_interval": True, "interval_validated": True}}
    assert report.status_cell(gate) == "PASS"


def test_a_withheld_pass_names_the_interval_in_the_report():
    result = run(3)
    gate = result["gates"]["attributable_share"]
    assert gate["status"] == "indeterminate"
    assert gate["metrics"]["decision_rests_on_interval"] is False
    markdown = report.markdown(result, None)
    assert "the pass rests on an interval that is not validated" in markdown
    page = report.html_document(result, None)
    assert "the pass rests on an interval that is not validated" in page


def test_the_demo_still_passes_because_six_cases_are_validated():
    assert gates._validated(6) is True
