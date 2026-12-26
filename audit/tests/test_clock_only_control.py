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


def test_a_verdict_that_rests_on_one_case_says_so():
    """Round 51: one table is one verdict, and a verdict carried by one case is a fact about it."""
    benchmark, cases = cohort()
    cases = [dict(c) for c in cases]
    cases[2]["observed"] = cases[2]["observed"] * 0.1
    result = gates.run_all(cases, models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0),
                           benchmark=benchmark, synthetic_only=True, with_stability=True)
    stability = result["stability"]
    assert stability["assessed"] is True
    assert stability["flips"], stability
    assert "depends on single cases" in stability["statement"]
    assert "is removed" in stability["statement"]


def test_a_table_that_does_not_depend_on_one_case_does_not_claim_stability():
    benchmark, cases = cohort()
    result = gates.run_all(cases, models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0),
                           benchmark=benchmark, synthetic_only=True, with_stability=True)
    stability = result["stability"]
    assert stability["assessed"] is True
    assert stability["flips"] == {}
    assert "not stability in general" in stability["statement"]


def test_too_few_cases_is_not_assessed_rather_than_stable():
    benchmark = synthetic.generate_benchmark(seed=11, n_cases=2, epochs=400)
    result = gates.run_all(benchmark[synthetic.ARMS[0]],
                           models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0),
                           benchmark=benchmark, synthetic_only=True, with_stability=True)
    assert result["stability"]["assessed"] is False
    assert "fewer than three cases" in result["stability"]["reason"]


def test_stability_removes_subjects_not_just_cases():
    """Round 52, Claude's point: removing one case of a person leaves the rest of them behind."""
    benchmark, cases = cohort()
    cases = [dict(c) for c in cases]
    # Two people, two cases each; the second person's cases are the ones that decide the gate.
    for index, case in enumerate(cases):
        case["subject_id"] = "S%d" % (index // 2 + 1)
    cases[2]["observed"] = cases[2]["observed"] * 0.1
    cases[3]["observed"] = cases[3]["observed"] * 0.1

    result = gates.run_all(cases, models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0),
                           benchmark=benchmark, synthetic_only=True, with_stability=True)
    stability = result["stability"]
    assert stability["unit"] == "subject"
    assert stability["units"] == 3
    assert stability["flips"], stability
    names = [f["unit"] for found in stability["flips"].values() for f in found]
    assert all(name.startswith("S") for name in names), names
    assert "of 3 subjects" in stability["statement"]


def test_a_pair_that_carries_a_verdict_together_is_named():
    """Round 53: single removals cannot see two units carrying a verdict together."""
    benchmark, cases = cohort()
    cases = [dict(c) for c in cases]
    for index, case in enumerate(cases):
        case["subject_id"] = "S%d" % (index + 1)
    # Two units are the only ones that hold the margin up; removing either alone leaves it up.
    cases[0]["observed"] = cases[0]["observed"] * 0.05
    cases[1]["observed"] = cases[1]["observed"] * 0.05
    result = gates.run_all(cases, models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0),
                           benchmark=benchmark, synthetic_only=True, with_stability=True)
    joint = result["joint"]
    assert joint["assessed"] is True
    assert joint["pairs_tested"] > 0
    assert "not evidence the verdict survives two removals" in joint["statement"] or joint["found"]
