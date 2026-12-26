"""Round 33: a knife-edge comparison must be allowed to say it cannot tell.

Two gates now decide on a margin - which of two regressors explains the model's predictions
better - and on real data that margin is small. All three reviewers gave the same rule: three
verdicts, never two. Pass when the interval clears the threshold, fail when it is entirely
below, and indeterminate when it straddles, with the margin and its interval always reported.
"""
import numpy as np

from cnseeg_audit import gates, models, synthetic

BENCHMARK = dict(seed=42, n_cases=6, epochs=400)


class Mix(models.Model):
    """w of an honest concentration response, the rest a time ramp."""

    name = "mix"

    def __init__(self, weight):
        self.weight = weight
        self.honest = models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0)

    def predict(self, ce, case_id=None, index=None):
        ce = np.asarray(ce, dtype=float)
        ramp = 6.0 * (np.arange(len(ce)) / max(1, len(ce) - 1))
        return self.weight * self.honest.predict(ce) + (1.0 - self.weight) * ramp


class Noisy(models.Model):
    name = "noisy"

    def __init__(self, sigma, seed):
        self.sigma, self.seed = sigma, seed
        self.honest = models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0)

    def predict(self, ce, case_id=None, index=None):
        base = self.honest.predict(ce)
        return base + np.random.default_rng(self.seed).normal(0, self.sigma, size=len(base))


def share_gate(model):
    benchmark = synthetic.generate_benchmark(**BENCHMARK)
    cases = benchmark[synthetic.ARMS[0]]
    result = gates.run_all(cases, model, benchmark=benchmark, synthetic_only=True)
    return result["gates"]["attributable_share"]


def test_the_honest_model_passes_with_its_interval_above_the_threshold():
    gate = share_gate(Mix(1.0))
    assert gate["status"] == "pass", gate
    assert gate["metrics"]["margin_low"] > 0, gate["metrics"]


def test_a_marginal_model_is_indeterminate_rather_than_failed():
    gate = share_gate(Mix(0.9))
    assert gate["status"] == "indeterminate", gate
    assert gate["metrics"]["margin_low"] <= 0 < gate["metrics"]["margin_high"], gate["metrics"]


def test_a_model_that_follows_the_clock_fails_with_its_interval_below_the_threshold():
    gate = share_gate(Mix(0.5))
    assert gate["status"] == "fail", gate
    assert gate["metrics"]["margin_high"] <= 0, gate["metrics"]
    assert gate["reason"]


def test_noise_does_not_usually_fail_an_honest_model():
    outcomes = [share_gate(Noisy(0.25, seed))["status"] for seed in range(10)]
    assert outcomes.count("fail") <= 2, outcomes
