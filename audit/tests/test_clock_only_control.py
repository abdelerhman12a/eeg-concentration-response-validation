"""A model that only knows what time it is must not come out clean.

Round 50, Claude's scenario: real dosing records are mostly monotone ramps, so anything that
drifts with time - drowsiness, electrode settling, time on task - is collinear with the
concentration. A model that learned elapsed time and nothing else can therefore look like a
model that follows the drug. This cohort makes the collinearity as bad as it gets (|rho| above
0.9) and scores a clock-only model through the same gates a customer's model goes through.
"""
import numpy as np

from cnseeg_audit import gates, models, synthetic


class ClockOnly:
    """Predictions as a function of epoch time alone: no concentration term at all."""

    name = "clock-only"

    def describe(self):
        return {"name": self.name}

    def predict(self, ce, case_id=None, index=None):
        idx = (np.arange(ce.size, dtype=float) if index is None
               else np.asarray(index, dtype=float))
        span = max(idx.max() - idx.min(), 1.0)
        return 1.0 + 3.0 * (idx - idx.min()) / span


def cohort(n=6):
    benchmark = synthetic.generate_benchmark(seed=11, n_cases=n, epochs=400)
    return benchmark, benchmark[synthetic.ARMS[0]]


def test_the_cohort_really_is_collinear():
    _, cases = cohort()
    for case in cases:
        idx = np.arange(case["ce"].size, dtype=float)
        assert abs(np.corrcoef(case["ce"], idx)[0, 1]) >= 0.9


def test_a_clock_only_model_fails_on_this_cohort():
    benchmark, cases = cohort()
    result = gates.run_all(cases, ClockOnly(), benchmark=benchmark, synthetic_only=True)
    share = result["gates"]["attributable_share"]
    assert share["status"] == "fail", share
    assert "elapsed time explains" in share["reason"]
    assert result["summary"]["failed"] >= 1


def test_a_model_that_follows_concentration_passes_the_same_cohort():
    # The control has to cut one way only: if this failed too, the test would only show that
    # the cohort is impossible to pass.
    benchmark, cases = cohort()
    result = gates.run_all(cases, models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0),
                           benchmark=benchmark, synthetic_only=True)
    assert result["gates"]["attributable_share"]["status"] == "pass"
