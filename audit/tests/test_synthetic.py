"""The synthetic benchmark is deterministic and carries a known answer."""
import numpy as np

from cnseeg_audit.synthetic import ARMS, generate_arm, generate_benchmark, generate_case


def test_same_seed_same_data():
    a = generate_case(np.random.default_rng(11), 0.51)
    b = generate_case(np.random.default_rng(11), 0.51)
    assert np.array_equal(a["observed"], b["observed"])
    assert np.array_equal(a["ce"], b["ce"])
    assert a["true_share"] == b["true_share"]


def test_different_seed_different_data():
    a = generate_case(np.random.default_rng(11), 0.51)
    b = generate_case(np.random.default_rng(12), 0.51)
    assert not np.array_equal(a["observed"], b["observed"])


def test_benchmark_has_every_arm_and_unique_case_ids():
    bench = generate_benchmark(seed=3, n_cases=3, epochs=200)
    assert set(bench) == set(ARMS)
    ids = [c["case_id"] for cases in bench.values() for c in cases]
    assert len(ids) == len(set(ids))
    assert len(ids) == 3 * len(ARMS)


def test_null_arm_carries_no_drug_effect_and_the_top_arm_does():
    bench = generate_benchmark(seed=5, n_cases=6, epochs=400)
    null_shares = [c["true_share"] for c in bench[0.00]]
    top_shares = [c["true_share"] for c in bench[0.51]]
    assert np.median(null_shares) < 0.35
    assert np.median(top_shares) > 0.5
    assert np.median(top_shares) > np.median(null_shares)


def test_concentration_stays_inside_a_plausible_range():
    case = generate_case(np.random.default_rng(2), 0.51, epochs=300)
    assert case["ce"].min() > 0.0
    assert case["ce"].max() < 4.0
    assert np.all(np.isfinite(case["observed"]))


def test_artifact_flags_are_about_the_requested_rate():
    case = generate_case(np.random.default_rng(4), 0.51, epochs=2000, artifact_rate=0.02)
    rate = case["artifact"].mean()
    assert 0.005 < rate < 0.045


def test_arm_is_reproducible():
    a = generate_arm(seed=9, share=0.20, n_cases=2, epochs=120)
    b = generate_arm(seed=9, share=0.20, n_cases=2, epochs=120)
    assert [c["case_id"] for c in a] == [c["case_id"] for c in b]
    assert np.array_equal(a[0]["observed"], b[0]["observed"])
