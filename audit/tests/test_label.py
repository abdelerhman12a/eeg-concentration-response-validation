"""Verify the benchmark's own label against an independent regression.

The label is the estimand evaluated on the noise-free signal, so on its own it
is the estimator agreeing with itself. This test checks the generator from the
outside: regress the noise-free signal on concentration directly and confirm
that an arm labelled "no drug effect" really does have no concentration
association, and that an arm labelled 0.51 really does.
"""
import numpy as np

from cnseeg_audit.metrics import emax
from cnseeg_audit.synthetic import generate_case


def concentration_r2(case):
    """R2 of the noise-free signal regressed on a concentration basis."""
    ce = np.asarray(case["ce"], dtype=float)
    y = np.asarray(case["noise_free"], dtype=float)
    design = np.column_stack([np.ones_like(ce), ce, emax(ce, 2.2, 2.5)])
    coef, *_ = np.linalg.lstsq(design, y, rcond=None)
    resid = y - design @ coef
    ss_tot = float(np.sum((y - y.mean()) ** 2)) or 1e-12
    return 1.0 - float(np.sum(resid ** 2)) / ss_tot


def test_null_arm_has_no_concentration_association():
    r2 = np.array([concentration_r2(generate_case(np.random.default_rng(s), 0.0)) for s in range(200)])
    assert np.percentile(r2, 95) < 0.05, "a null arm with an R2 this high is not a null"


def test_drug_arm_has_a_strong_concentration_association():
    r2 = np.array([concentration_r2(generate_case(np.random.default_rng(s), 0.51)) for s in range(50)])
    assert np.median(r2) > 0.5


def test_the_label_rises_with_the_independent_measure():
    for share in (0.0, 0.05, 0.20, 0.51):
        cases = [generate_case(np.random.default_rng(s), share) for s in range(25)]
        labels = np.median([c["true_share"] for c in cases])
        r2 = np.median([concentration_r2(c) for c in cases])
        if share == 0.0:
            assert abs(labels) < 0.05 and r2 < 0.05
        else:
            assert labels > 0 and r2 > 0, (share, labels, r2)


def test_components_reconstruct_the_noise_free_signal():
    case = generate_case(np.random.default_rng(3), 0.36)
    rebuilt = case["drug_component"] + case["nuisance_component"]
    assert np.allclose(rebuilt, case["noise_free"], atol=1e-9)
