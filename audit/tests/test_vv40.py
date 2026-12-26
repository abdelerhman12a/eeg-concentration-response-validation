"""The credibility matrix is an engineering map, and must not overclaim."""
import json

from cnseeg_audit import gates, models, synthetic, vv40


def result():
    benchmark = synthetic.generate_benchmark(seed=42, n_cases=6, epochs=400)
    return gates.run_all(benchmark[0.51], models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0), benchmark=benchmark)


def test_every_factor_names_its_reference_and_question():
    matrix = vv40.build_matrix(result())
    for factor in matrix["factors"].values():
        assert factor["vv40_reference"].startswith("ASME V&V 40")
        assert factor["question"].endswith("?")


def test_validation_and_applicability_are_not_assessed_without_a_context_of_use():
    matrix = vv40.build_matrix(result())
    for key in ("validation", "applicability"):
        factor = matrix["factors"][key]
        assert factor["assessment_status"] == "not_assessed"
        assert factor["activity_rigor"] is None
        assert "context of use" in factor["not_assessed_reason"]


def test_a_context_of_use_lets_them_be_assessed():
    matrix = vv40.build_matrix(result(), context_of_use={"question": "does the index track propofol effect at 2 ug/mL"})
    for key in ("validation", "applicability"):
        assert matrix["factors"][key]["assessment_status"] == "assessed"
        assert matrix["factors"][key]["activity_rigor"] is not None


def test_gate_outcome_and_activity_rigor_are_separate_fields():
    matrix = vv40.build_matrix(result())
    for factor in matrix["factors"].values():
        for evidence in factor["evidence"]:
            assert set(evidence) >= {"gate", "gate_outcome", "activity_rigor"}
            assert evidence["gate_outcome"] in ("pass", "fail", "indeterminate")


def test_a_failing_gate_does_not_erase_the_rigor_of_the_activity():
    benchmark = synthetic.generate_benchmark(seed=42, n_cases=6, epochs=400)
    bad = vv40.build_matrix(gates.run_all(benchmark[0.51], models.EmaxModel(amp=-6.0), benchmark=benchmark))
    validation = bad["factors"]["validation"]
    outcomes = {e["gate"]: e["gate_outcome"] for e in validation["evidence"]}
    assert outcomes["amplitude_sign"] == "fail"
    assert all(e["activity_rigor"] >= 1 for e in validation["evidence"])


def test_missing_gates_are_counted_not_invented():
    benchmark = synthetic.generate_benchmark(seed=42, n_cases=4, epochs=300)
    without_positive_control = gates.run_all(benchmark[0.51], models.EmaxModel())
    matrix = vv40.build_matrix(without_positive_control)
    verification = matrix["factors"]["verification"]
    assert verification["gates_total"] == 0
    # No evidence means not assessed, not "assessed at rigor zero": a factor the run has
    # nothing to say about must not appear in the matrix as a graded one.
    assert verification["activity_rigor"] is None
    assert verification["assessment_status"] == "not_assessed"
    assert verification["not_assessed_reason"] == "no evidence in this run traces to this factor"


def test_the_matrix_carries_no_credibility_verdict():
    matrix = vv40.build_matrix(result())
    assert "not a regulatory submission" in matrix["framework"]
    assert "not a credibility verdict" in matrix["framework"]
    assert matrix["coverage"]["achieved"] <= matrix["coverage"]["ceiling"]


def test_the_boundary_reports_the_numbers_the_run_measured():
    text = " ".join(vv40.build_matrix(result())["boundary"]["statements"])
    assert "concentration-following" in text
    assert "null arm" in text


def test_the_matrix_is_json_serialisable():
    payload = json.dumps(vv40.build_matrix(result()), sort_keys=True)
    assert json.loads(payload)["coverage"]["ceiling"] >= 1


def test_a_passing_synthetic_run_cannot_be_read_as_regulatory_evidence():
    matrix = vv40.build_matrix(result())
    assert matrix["regulatory_status"] == "not_a_regulatory_submission"
    assert matrix["factors"]["validation"]["assessment_status"] == "not_assessed"
    assert matrix["factors"]["applicability"]["assessment_status"] == "not_assessed"


def test_the_gaps_name_real_world_validation_as_absent():
    gaps = [g["gap"] for g in vv40.build_matrix(result())["evidence_gaps"]]
    assert "real-world validation evidence" in gaps
    assert any("not assessed" in g for g in gaps)
    assert any("model-risk" in g for g in gaps)


def test_the_gaps_are_stated_even_when_every_gate_passes():
    matrix = vv40.build_matrix(result())
    assert all(g["why"] for g in matrix["evidence_gaps"])
    assert matrix["factors"]["verification"]["gates_passed"] >= 1


def test_a_factor_with_no_evidence_is_not_assessed():
    """Round 34: a cell with nothing behind it reads "not assessed", never a grade."""
    matrix = vv40.build_matrix(result())
    code = matrix["factors"]["code_verification"]
    assert code["evidence"] == []
    assert code["assessment_status"] == "not_assessed"
    assert code["not_assessed_reason"] == "no evidence in this run traces to this factor"


def test_the_matrix_heads_itself_with_its_own_limits():
    matrix = vv40.build_matrix(result())
    assert matrix["headline"] == "credibility not assessed"
    assert any("not assessed" in gap["gap"] for gap in matrix["evidence_gaps"])
