"""Round 36: one case cannot carry an interval, and the run must say so.

All three reviewers landed on the same arithmetic: with one case every resample is the same
case, so a bootstrap interval has zero width and reads as certainty. A buyer's first study is
often one subject, so the wrong answer here is the one they will meet first.
"""
import numpy as np

from cnseeg_audit import gates, models, synthetic


def run(n_cases):
    benchmark = synthetic.generate_benchmark(seed=42, n_cases=n_cases, epochs=400)
    return gates.run_all(benchmark[synthetic.ARMS[0]],
                         models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0),
                         benchmark=benchmark, synthetic_only=True)


def test_a_single_case_never_gets_a_point_interval():
    gates_result = run(1)["gates"]
    for gate_id in ("attributable_share", "lag_sensitivity"):
        gate = gates_result[gate_id]
        assert gate["status"] == "indeterminate", gate
        assert not np.isfinite(gate["metrics"]["margin_low"]), gate["metrics"]
        assert not np.isfinite(gate["metrics"]["margin_high"]), gate["metrics"]
        assert "cannot give an interval" in gate["reason"], gate["reason"]


def test_a_single_case_per_arm_cannot_calibrate_the_control():
    gate = run(1)["gates"]["positive_control"]
    assert gate["status"] == "indeterminate", gate
    assert "thinnest arm" in gate["reason"], gate["reason"]


def test_two_cases_give_an_interval_but_not_a_pass():
    # Two cases are enough to compute an interval; they are not enough for that interval to be
    # one the coverage measurement supports, so the pass it would have produced is withheld.
    gates_result = run(2)["gates"]
    gate = gates_result["attributable_share"]
    assert gate["status"] == "indeterminate", gate
    assert np.isfinite(gate["metrics"]["margin_low"])
    assert gate["metrics"]["interval_validated"] is False
    assert "the pass rests on an interval that is not validated" in gate["reason"]
    assert gates_result["positive_control"]["status"] == "pass", gates_result["positive_control"]
