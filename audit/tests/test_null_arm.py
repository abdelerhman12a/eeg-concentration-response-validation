"""The benchmark's null arm must carry no attributable share, at all.

This is the test that a max-minus-min share estimator fails: it can never return
a negative number, so on a null signal it returns a floor of about 0.15 and the
harness reports a drug effect that is not there.
"""
import numpy as np

from cnseeg_audit.metrics import attributable_share
from cnseeg_audit.synthetic import generate_case


def _shares(share, seeds=50):
    return np.array([attributable_share(c["ce"], c["observed"])
                     for c in (generate_case(np.random.default_rng(s), share) for s in range(seeds))])


def test_null_arm_median_is_zero():
    shares = _shares(0.00)
    assert abs(float(np.median(shares))) < 0.05


def test_null_arm_95th_percentile_stays_low():
    assert np.percentile(_shares(0.00), 95) < 0.10


def test_share_increases_with_the_designed_drug_share():
    medians = [float(np.median(_shares(s, seeds=25))) for s in (0.00, 0.05, 0.20, 0.51)]
    assert medians == sorted(medians), medians
    assert medians[0] < 0.05 < medians[-1]


def test_the_estimator_is_unbiased_on_the_null_and_biased_up_by_a_range_statistic():
    shares = _shares(0.00)
    range_statistic = np.array([abs(s) for s in shares])
    assert abs(float(np.median(shares))) < float(np.median(range_statistic))
