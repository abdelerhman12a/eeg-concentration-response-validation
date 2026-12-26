"""A removal the harness could not score must not be filed under stable.

Round 54, Claude: "2 of 40 removals flip a gate" tells the reader the other 38 were re-run and
held. A removal that raises, or that comes back without a gate the base run had, is neither:
filing it with the stable ones turns "could not check" into "checked and stable". Round 54,
Gemini, the same failure one level up: the sentence a reader takes as the verdict must not be
stronger than what was actually scored.
"""
import numpy as np

from cnseeg_audit import gates, models, synthetic


def cohort(n=6):
    benchmark = synthetic.generate_benchmark(seed=11, n_cases=n, epochs=400)
    return benchmark, benchmark[synthetic.ARMS[0]]


def model():
    return models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0)


def test_a_removal_that_cannot_be_scored_is_not_counted_as_stable(monkeypatch):
    benchmark, cases = cohort()
    victim = cases[0]["case_id"]
    real = gates.run_all

    def fake(these, chosen, **kwargs):
        if victim not in {c["case_id"] for c in these}:
            raise RuntimeError("the remainder could not be scored")
        return real(these, chosen, **kwargs)

    monkeypatch.setattr(gates, "run_all", fake)
    stability = gates.leave_one_out(cases, model(), benchmark=benchmark)

    assert stability["assessed"] is True
    assert victim in stability["not_evaluated"], stability
    assert stability["not_evaluated"][victim]
    assert stability["scored"] == stability["units"] - 1
    assert "could not be scored" in stability["statement"]
    # The strong claim is false when a removal went unscored: it says every gate held
    # with any single unit removed, and one unit was never put back.
    assert "every gate that decided anything decided the same way" not in stability["statement"]


def test_a_clean_pass_still_makes_the_strong_claim():
    # The fix must not water the sentence down when nothing was skipped, or the reader loses
    # the one thing the check does establish.
    benchmark, cases = cohort()
    stability = gates.leave_one_out(cases, model(), benchmark=benchmark)
    assert stability["assessed"] is True
    assert stability["not_evaluated"] == {}
    assert stability["scored"] == stability["units"]
    assert "every gate that decided anything decided the same way" in stability["statement"]


def test_a_removal_that_loses_a_gate_is_not_a_clean_comparison(monkeypatch):
    benchmark, cases = cohort()
    victim = cases[1]["case_id"]
    real = gates.run_all

    def fake(these, chosen, **kwargs):
        result = real(these, chosen, **kwargs)
        if victim not in {c["case_id"] for c in these}:
            result["gates"] = dict(result["gates"])
            result["gates"].pop("mask_sensitivity", None)
        return result

    monkeypatch.setattr(gates, "run_all", fake)
    stability = gates.leave_one_out(cases, model(), benchmark=benchmark)

    assert victim in stability["not_evaluated"], stability
    assert "mask_sensitivity" in stability["not_evaluated"][victim]


def test_pairs_that_could_not_be_scored_are_not_reported_as_searched(monkeypatch):
    benchmark, cases = cohort()
    stability = {"assessed": True, "moved_most": [c["case_id"] for c in cases[:3]]}
    real = gates.run_all

    def fake(these, chosen, **kwargs):
        if len(these) < len(cases):
            raise RuntimeError("the pair could not be scored")
        return real(these, chosen, **kwargs)

    monkeypatch.setattr(gates, "run_all", fake)
    joint = gates.joint_removal(cases, model(), benchmark=benchmark, stability=stability)

    assert joint["assessed"] is True
    assert joint["pairs_tested"] == 0
    assert len(joint["pairs_skipped"]) == 3, joint
    assert "could not be scored" in joint["statement"]
    assert "a greedy search over 0 pairs" not in joint["statement"]


def test_pair_skips_are_counted_alongside_a_found_pair(monkeypatch):
    benchmark, cases = cohort()
    names = [c["case_id"] for c in cases[:3]]
    stability = {"assessed": True, "moved_most": names}
    real = gates.run_all
    seen = {"n": 0}

    def fake(these, chosen, **kwargs):
        if len(these) < len(cases):
            seen["n"] += 1
            if seen["n"] == 1:
                raise RuntimeError("first pair could not be scored")
        return real(these, chosen, **kwargs)

    monkeypatch.setattr(gates, "run_all", fake)
    joint = gates.joint_removal(cases, model(), benchmark=benchmark, stability=stability)

    assert joint["pairs_tested"] == 2, joint
    assert len(joint["pairs_skipped"]) == 1
    assert "1 candidate pair could not be scored" in joint["statement"]
