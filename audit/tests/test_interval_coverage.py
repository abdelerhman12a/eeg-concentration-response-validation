"""Round 36, continued: the interval has to say how often it actually covers.

The reviewers asked for coverage to be measured rather than assumed. It was, on 30 synthetic
cohorts per case count against a margin measured on a 60-case cohort, and the answer is that a
nominal 95% resampling interval delivers 53% at two cases and about 80-90% from three upward.
So the gate reports the measured coverage at the case count it actually has.
"""
import numpy as np

from cnseeg_audit import gates, models, synthetic
from cnseeg_audit.metrics import artifact_mask, maintenance_mask


def margins(cases, model, cfg):
    values = []
    for case in cases:
        mask = maintenance_mask(case["ce"], cfg["maintenance_threshold"]) & artifact_mask(
            case["observed"], cfg["artifact_k"])
        ce = case["ce"][mask]
        if ce.size < cfg["min_epochs"]:
            continue
        index = np.flatnonzero(mask)
        predicted = model.predict(ce, case_id=case["case_id"], index=index)
        own = gates._explained_by(ce, predicted)
        by_time = gates._explained_by(index.astype(float), predicted)
        if np.isfinite(own) and np.isfinite(by_time):
            values.append(own - by_time)
    return values


def test_the_measured_coverage_is_what_the_gate_reports():
    cfg = dict(gates.DEFAULTS)
    model = models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0)
    truth = float(np.median(margins(
        synthetic.generate_benchmark(seed=999, n_cases=60, epochs=400)[synthetic.ARMS[0]],
        model, cfg)))
    covered = 0
    trials = 30
    for seed in range(trials):
        cases = synthetic.generate_benchmark(seed=1000 + seed, n_cases=3, epochs=400)[synthetic.ARMS[0]]
        low, high = gates._bootstrap_bounds(margins(cases, model, cfg))
        if np.isfinite(low) and low <= truth <= high:
            covered += 1
    measured = covered / trials
    recorded = gates.INTERVAL_COVERAGE[3] / gates.COVERAGE_TRIALS
    assert abs(measured - recorded) <= 0.15, measured


def test_the_gate_reports_coverage_at_the_case_count_it_has():
    benchmark = synthetic.generate_benchmark(seed=42, n_cases=3, epochs=400)
    result = gates.run_all(benchmark[synthetic.ARMS[0]],
                           models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0),
                           benchmark=benchmark, synthetic_only=True)
    note = result["gates"]["attributable_share"]["metrics"]["interval_note"]
    assert "3 case(s)" in note
    assert "80%" in note
    assert "not the nominal 95%" in note


def test_the_coverage_number_carries_its_own_interval():
    low, high = gates.wilson_interval(24, 30)
    assert 0.60 < low < 0.66 and 0.87 < high < 0.93
    row = gates.coverage_row(3)
    assert row["hits"] == 24 and row["trials"] == 30
    assert row["under_covered"] is True


def test_a_case_count_that_meets_the_nominal_level_is_not_stamped():
    row = gates.coverage_row(5)
    assert row["share"] > 0.95
    assert row["under_covered"] is False
    assert "UNDER-COVERED" not in gates.interval_note(5)
    assert "UNDER-COVERED" in gates.interval_note(3)
    assert gates.COVERAGE_SCOPE in gates.interval_note(3)


def test_the_claim_reads_its_own_row_not_a_cutoff(monkeypatch):
    # Coverage is not monotone in the unit count, so a single threshold would call a row
    # supported while that row is stamped under-covered. This table is the reviewer's case:
    # five units measured worse than six.
    monkeypatch.setattr(gates, "INTERVAL_COVERAGE", {4: 29, 5: 25, 6: 29})
    five = gates.interval_claim(5)
    assert "falls short of 95%" in five
    assert "do not use it as a release check" in five
    assert "supported" not in five
    six = gates.interval_claim(6)
    assert "not shown to fall short" in six
    assert "not evidence of 95% coverage" in six
    assert "supported" not in six
    four = gates.interval_claim(4)
    assert "not shown to fall short" in four


def test_the_claim_never_promises_coverage_and_names_the_scope():
    for units in (2, 3, 4, 5, 8, 20, 7, 30):
        claim = gates.interval_claim(units)
        assert "supported" not in claim
        assert "synthetic cohorts" in claim or "not measured" in claim or "was not measured" in claim
    assert "not on your data" in gates.interval_claim(3)
    assert "coverage was not measured" in gates.interval_claim(7)


def test_an_unmeasured_case_count_says_so():
    assert "not" in gates.interval_note(7) and "measured" in gates.interval_note(7)
