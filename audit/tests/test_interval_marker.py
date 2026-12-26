"""A caveat that lives in a later section is a caveat nobody quotes.

Round 40's point: the sentences got honest while the summary table still showed a bare PASS for
a gate whose pass rests on an interval the report itself calls unvalidated. The table now carries
the caveat with the status.
"""
from cnseeg_audit import gates, models, report, synthetic


def run(n_cases):
    benchmark = synthetic.generate_benchmark(seed=11, n_cases=n_cases, epochs=400)
    return gates.run_all(benchmark[synthetic.ARMS[0]],
                         models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0),
                         benchmark=benchmark, synthetic_only=True)


def test_a_three_case_pass_is_marked_in_the_table():
    result = run(3)
    gate = result["gates"]["attributable_share"]
    assert gate["metrics"]["decision_rests_on_interval"] is True
    assert gate["metrics"]["interval_validated"] is False
    assert report.status_cell(gate).endswith("(interval not validated)")
    markdown = report.markdown(result, None)
    assert "| attributable_share |" in markdown
    assert "(interval not validated)" in markdown


def test_the_html_table_says_it_too():
    result = run(3)
    page = report.html_document(result, None)
    assert "interval not validated" in page


def test_an_unmeasured_count_is_marked_and_a_validated_one_is_not():
    assert gates._validated(3) is False
    assert gates._validated(5) is True
    assert gates._validated(7) is False
