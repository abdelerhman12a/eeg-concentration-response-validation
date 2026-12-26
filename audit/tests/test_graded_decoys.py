"""Round 32: a gate has to fail near the boundary, not only at the extreme.

Six hand-built decoys show the gates are wired correctly. They say nothing about how wrong
a model has to be before a gate notices. So the decoys are now graded: a model that mixes a
true concentration response with a time ramp at weight w, swept from honest (w=1) to pure
time-following (w=0), and a gain error swept from the honest amplitude upward. Each gate's
flip point is recorded, which turns "the gate can fail" into "the gate fails from here on".
"""
import numpy as np
import pytest

from cnseeg_audit import gates, models, synthetic

BENCHMARK = dict(seed=42, n_cases=6, epochs=400)
WEIGHTS = (1.0, 0.9, 0.75, 0.6, 0.5, 0.4, 0.25, 0.1, 0.0)
AMPLITUDES = (6.0, 8.0, 10.0, 12.0, 15.0, 20.0)


class Mix(models.Model):
    """w of the honest concentration response, the rest a time ramp."""

    name = "mix"

    def __init__(self, weight):
        self.weight = weight
        self.honest = models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0)

    def predict(self, ce, case_id=None, index=None):
        ce = np.asarray(ce, dtype=float)
        ramp = 6.0 * (np.arange(len(ce)) / max(1, len(ce) - 1))
        return self.weight * self.honest.predict(ce) + (1.0 - self.weight) * ramp


def sweep():
    benchmark = synthetic.generate_benchmark(**BENCHMARK)
    cases = benchmark[synthetic.ARMS[0]]
    by_weight = {}
    for weight in WEIGHTS:
        result = gates.run_all(cases, Mix(weight), benchmark=benchmark, synthetic_only=True)
        by_weight[weight] = {gate_id: gate["status"] for gate_id, gate in result["gates"].items()}
    by_amplitude = {}
    for amplitude in AMPLITUDES:
        result = gates.run_all(cases, models.EmaxModel(ec50=1.8, hill=2.5, amp=amplitude),
                               benchmark=benchmark, synthetic_only=True)
        by_amplitude[amplitude] = {gate_id: gate["status"] for gate_id, gate in result["gates"].items()}
    return by_weight, by_amplitude


def first_failing(table, gate_id, order):
    for key in order:
        if table[key].get(gate_id) == "fail":
            return key
    return None


def test_the_lag_gate_notices_a_model_that_is_a_quarter_time_driven():
    by_weight, _ = sweep()
    flip = first_failing(by_weight, "lag_sensitivity", WEIGHTS)
    assert flip is not None, "the lag gate never fails across the whole sweep"
    assert flip >= 0.6, flip


def test_the_amplitude_gate_notices_a_gain_error_well_inside_a_factor_of_two():
    _, by_amplitude = sweep()
    flip = first_failing(by_amplitude, "amplitude_sign", AMPLITUDES)
    assert flip is not None, "the amplitude gate never fails across the whole sweep"
    assert flip <= 12.0, flip


def test_the_share_gate_notices_a_model_that_is_half_time_driven():
    """The gap step-068 measured and step-069 closed.

    A swing of the right size is not a swing that follows concentration: on a ramp the two
    rise together, so the size band passes a model that follows the clock. The gate now also
    asks which of the two explains the model's own predictions better.
    """
    by_weight, _ = sweep()
    assert by_weight[0.5]["attributable_share"] == "fail", by_weight[0.5]
    assert by_weight[1.0]["attributable_share"] == "pass", by_weight[1.0]
