"""Round 31: every gate is measured against models that should not pass.

The reviewers put attributable_share and lag_sensitivity first: a factor-of-two band is a
four-fold window on a swing, and a lagged regressor on a slow concentration ramp can be
nearly the same regressor. So the harness now carries a set of decoys - models built to be
wrong in one specific way - and records which gate catches each one. A decoy that passes
every gate is a false pass the harness would have reported as a pass.
"""
import numpy as np
import pytest

from cnseeg_audit import gates, models, synthetic

BENCHMARK = dict(seed=42, n_cases=6, epochs=400)


class TimeRamp(models.Model):
    """Predicts a ramp with elapsed time, ignoring concentration entirely."""

    name = "time-ramp"

    def predict(self, ce, case_id=None, index=None):
        ce = np.asarray(ce, dtype=float)
        return 6.0 * (np.arange(len(ce)) / max(1, len(ce) - 1))


class Noise(models.Model):
    """Predicts noise of about the right size and no relation to anything."""

    name = "noise"

    def predict(self, ce, case_id=None, index=None):
        return np.random.default_rng(7).normal(0, 3.0, size=len(ce))


def decoys():
    honest = models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0)
    return {
        "honest": honest,
        "wrong_gain": models.EmaxModel(ec50=1.8, hill=2.5, amp=10.8),
        "time_ramp": TimeRamp(),
        "phase_shift": models.LaggedModel(models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0),
                                          tau_epochs=8),
        "noise": Noise(),
        "null": models.NullModel(),
    }


def statuses():
    benchmark = synthetic.generate_benchmark(**BENCHMARK)
    cases = benchmark[synthetic.ARMS[0]]
    table = {}
    for name, model in decoys().items():
        result = gates.run_all(cases, model, benchmark=benchmark, synthetic_only=True)
        table[name] = {gate_id: gate["status"] for gate_id, gate in result["gates"].items()}
    return table


def test_the_honest_model_passes_every_gate():
    table = statuses()
    assert set(table["honest"].values()) == {"pass"}, table["honest"]


@pytest.mark.parametrize("name", ["wrong_gain", "time_ramp", "phase_shift", "noise", "null"])
def test_a_decoy_fails_at_least_one_gate(name):
    table = statuses()
    assert "fail" in table[name].values(), table[name]


def test_the_lag_gate_catches_a_model_that_follows_a_lagged_concentration():
    """The false pass this suite found in step-066, closed in step-067.

    A share that survives a lag is not evidence that the model follows concentration: on a
    slow ramp the lagged regressor is nearly the same regressor. The gate now also asks
    which of the two the model tracks more closely, and a model that prefers the lagged one
    fails.
    """
    table = statuses()
    assert table["phase_shift"]["lag_sensitivity"] == "fail", table["phase_shift"]
    assert table["honest"]["lag_sensitivity"] == "pass", table["honest"]
