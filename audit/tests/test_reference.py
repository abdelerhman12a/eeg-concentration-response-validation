"""An arm's name is its design setting; its reference value is the estimand.

Round 3 of the council caught this: a 0.51 arm recovering at 0.855 looks like a
1.7x bias until you notice the two numbers are different quantities. These tests
keep them apart, so a future change cannot quietly equate them.
"""
import numpy as np

from cnseeg_audit import gates, models, synthetic
from cnseeg_audit.synthetic import arm_reference


def test_the_reference_is_the_estimand_on_the_noise_free_signal():
    cases = synthetic.generate_arm(seed=1, share=0.51, n_cases=4, epochs=400)
    reference = arm_reference(cases)
    assert reference == float(np.median([c["true_share"] for c in cases]))


def test_the_reference_is_not_the_design_setting():
    cases = synthetic.generate_arm(seed=1, share=0.51, n_cases=4, epochs=400)
    assert abs(arm_reference(cases) - 0.51) > 0.1, (
        "if these ever coincide the benchmark must say so explicitly rather than "
        "letting the design setting stand in for the expected value")


def test_every_case_carries_its_design_setting():
    cases = synthetic.generate_arm(seed=2, share=0.20, n_cases=3, epochs=200)
    assert all(c["design_share"] == 0.20 for c in cases)


def test_recovery_tracks_the_reference_at_every_nonzero_arm():
    benchmark = synthetic.generate_benchmark(seed=42, n_cases=6, epochs=400)
    gate = gates.run_all(benchmark[0.51], models.EmaxModel(), benchmark=benchmark)["gates"]["positive_control"]
    for key, arm in gate["metrics"]["arms"].items():
        if float(key) == 0.0:
            continue
        assert abs(arm["error"]) <= 0.10, (key, arm)


def test_the_gate_reports_both_numbers():
    benchmark = synthetic.generate_benchmark(seed=42, n_cases=4, epochs=300)
    gate = gates.run_all(benchmark[0.51], models.EmaxModel(), benchmark=benchmark)["gates"]["positive_control"]
    for key, arm in gate["metrics"]["arms"].items():
        assert "design_share" in arm and "reference_share" in arm
        assert arm["design_share"] == float(key)
