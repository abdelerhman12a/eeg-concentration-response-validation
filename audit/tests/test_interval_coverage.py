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
    assert abs(measured - gates.INTERVAL_COVERAGE[3]) <= 0.15, measured


def test_the_gate_reports_coverage_at_the_case_count_it_has():
    benchmark = synthetic.generate_benchmark(seed=42, n_cases=3, epochs=400)
    result = gates.run_all(benchmark[synthetic.ARMS[0]],
                           models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0),
                           benchmark=benchmark, synthetic_only=True)
    note = result["gates"]["attributable_share"]["metrics"]["interval_note"]
    assert "3 case(s)" in note
    assert "80%" in note
    assert "not the nominal 95%" in note


def test_an_unmeasured_case_count_says_so():
    assert "not" in gates.interval_note(7) and "measured" in gates.interval_note(7)
