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
        assert 0 <= factor["achieved_level"] <= factor["max_level"]


def test_a_passing_gate_buys_its_level_and_a_failing_gate_buys_nothing():
    matrix = vv40.build_matrix(result())
    for factor in matrix["factors"].values():
        for evidence in factor["evidence"]:
            if evidence["status"] == "pass":
                assert evidence["achieved_level"] == evidence["claimed_level"]
            else:
                assert evidence["achieved_level"] == 0


def test_score_never_exceeds_the_ceiling():
    matrix = vv40.build_matrix(result())
    assert matrix["score"]["achieved"] <= matrix["score"]["ceiling"]


def test_the_matrix_is_not_a_regulatory_claim():
    matrix = vv40.build_matrix(result())
    assert "not a regulatory submission" in matrix["framework"]


def test_the_boundary_reports_the_numbers_the_run_measured():
    matrix = vv40.build_matrix(result())
    text = " ".join(matrix["boundary"]["statements"])
    assert "concentration-following" in text
    assert "null arm" in text


def test_the_matrix_is_json_serialisable():
    matrix = vv40.build_matrix(result())
    payload = json.dumps(matrix, sort_keys=True)
    assert json.loads(payload)["score"]["ceiling"] >= 1


def test_a_failing_run_scores_lower_than_a_passing_one():
    benchmark = synthetic.generate_benchmark(seed=42, n_cases=6, epochs=400)
    good = vv40.build_matrix(gates.run_all(benchmark[0.51], models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0), benchmark=benchmark))
    bad = vv40.build_matrix(gates.run_all(benchmark[0.51], models.EmaxModel(ec50=1.8, hill=2.5, amp=-6.0), benchmark=benchmark))
    assert bad["score"]["achieved"] < good["score"]["achieved"]
