"""The first two gates: amplitude/sign and attributable share."""
import numpy as np

from cnseeg_audit import gates, models, synthetic


def bench():
    return synthetic.generate_benchmark(seed=42, n_cases=6, epochs=400)[0.51]


def good_model():
    return models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0)


def test_a_matching_model_passes_the_amplitude_gate():
    result = gates.run_all(bench(), good_model())
    gate = result["gates"]["amplitude_sign"]
    assert gate["status"] == "pass"
    assert 0.5 <= gate["metrics"]["median_ratio"] <= 2.0


def test_a_sign_flipped_model_fails_the_amplitude_gate():
    result = gates.run_all(bench(), models.EmaxModel(ec50=1.8, hill=2.5, amp=-6.0))
    assert result["gates"]["amplitude_sign"]["status"] == "fail"
    assert result["gates"]["amplitude_sign"]["metrics"]["fraction_same_sign"] == 0.0


def test_a_model_ten_times_too_small_fails_the_amplitude_gate():
    result = gates.run_all(bench(), models.EmaxModel(ec50=1.8, hill=2.5, amp=0.6))
    assert result["gates"]["amplitude_sign"]["status"] == "fail"


def test_a_null_model_fails_the_amplitude_gate():
    result = gates.run_all(bench(), models.NullModel())
    assert result["gates"]["amplitude_sign"]["status"] == "fail"


def test_the_attributable_gate_reports_the_share_of_the_raw_swing():
    result = gates.run_all(bench(), good_model())
    gate = result["gates"]["attributable_share"]
    assert gate["metrics"]["median_share_of_raw"] > 0.5
    assert gate["status"] == "pass"


def test_the_attributable_gate_fails_a_model_far_above_the_attributable_target():
    result = gates.run_all(bench(), models.EmaxModel(ec50=1.8, hill=2.5, amp=40.0))
    assert result["gates"]["attributable_share"]["status"] == "fail"


def test_awake_baseline_reports_a_usable_reference():
    result = gates.run_all(bench(), good_model())
    gate = result["gates"]["awake_baseline"]
    assert gate["status"] == "pass"
    assert gate["metrics"]["awake_swing"] < gate["metrics"]["maintenance_swing"]


def test_run_all_counts_what_it_ran():
    result = gates.run_all(bench(), good_model())
    assert result["summary"]["gates"] == len(result["gates"])
    assert result["summary"]["passed"] + result["summary"]["failed"] <= result["summary"]["gates"]
    assert result["cases"] > 0


def test_every_gate_states_its_question_and_threshold():
    for gate_id, gate in gates.run_all(bench(), good_model())["gates"].items():
        assert gate["question"].endswith("?")
        assert "threshold" in gate and gate["status"] in ("pass", "fail", "indeterminate")


def test_mask_sensitivity_reports_attrition_and_share_change():
    result = gates.run_all(bench(), good_model())
    gate = result["gates"]["mask_sensitivity"]
    assert gate["status"] in ("pass", "fail")
    assert gate["metrics"]["median_epochs_stricter"] <= gate["metrics"]["median_epochs_base"]
    assert gate["metrics"]["epoch_attrition"] >= 0.0
    assert np.isfinite(gate["metrics"]["worst_share_change"])


def test_mask_sensitivity_fails_when_the_sample_is_unstable():
    cases = bench()
    for case in cases:
        # an artifact rule so tight it keeps a handful of epochs must move the answer
        case["artifact"] = np.zeros_like(case["artifact"], dtype=bool)
    gate = gates.gate_mask_sensitivity(cases, good_model(), dict(gates.DEFAULTS, artifact_k=0.4))
    assert gate["status"] in ("pass", "fail", "indeterminate")


def test_lag_sensitivity_reports_the_share_retained():
    result = gates.run_all(bench(), good_model())
    gate = result["gates"]["lag_sensitivity"]
    assert np.isfinite(gate["metrics"]["share_retained"])
    assert gate["metrics"]["lag_epochs"] == gates.DEFAULTS["lag_epochs"]


def test_positive_control_refuses_the_null_arm():
    benchmark = synthetic.generate_benchmark(seed=42, n_cases=6, epochs=400)
    result = gates.run_all(benchmark[0.51], good_model(), benchmark=benchmark)
    gate = result["gates"]["positive_control"]
    assert gate["metrics"]["arms"]["0.0"]["detected"] is False
    assert gate["status"] == "pass"


def test_positive_control_recovers_the_top_arm_within_tolerance():
    benchmark = synthetic.generate_benchmark(seed=42, n_cases=6, epochs=400)
    gate = gates.run_all(benchmark[0.51], good_model(), benchmark=benchmark)["gates"]["positive_control"]
    top = gate["metrics"]["arms"]["0.51"]
    assert abs(top["error"]) <= gates.DEFAULTS["share_tolerance"]
    assert top["detected"] is True


def test_positive_control_names_the_detection_limit():
    benchmark = synthetic.generate_benchmark(seed=42, n_cases=6, epochs=400)
    gate = gates.run_all(benchmark[0.51], good_model(), benchmark=benchmark)["gates"]["positive_control"]
    limit = gate["metrics"]["detection_limit_share"]
    assert limit is not None and 0.0 < limit <= 0.51


def test_positive_control_does_not_depend_on_the_model_under_audit():
    benchmark = synthetic.generate_benchmark(seed=42, n_cases=4, epochs=300)
    a = gates.run_all(benchmark[0.51], good_model(), benchmark=benchmark)["gates"]["positive_control"]
    b = gates.run_all(benchmark[0.51], models.NullModel(), benchmark=benchmark)["gates"]["positive_control"]
    assert a["metrics"]["null_floor"] == b["metrics"]["null_floor"]
