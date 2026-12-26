"""The estimators the gates stand on."""
import numpy as np
import pytest

from cnseeg_audit.metrics import (artifact_mask, attributable_share, emax, fit_emax,
                                  lag, maintenance_mask, quintile_share, swing)


def test_swing_is_p95_minus_p5():
    x = np.arange(100, dtype=float)
    lo, hi = np.percentile(x, [5, 95])
    assert swing(x) == pytest.approx(hi - lo)


def test_swing_of_constant_is_zero():
    assert swing(np.ones(50)) == pytest.approx(0.0)


def test_maintenance_mask_selects_the_flat_part():
    ce = np.concatenate([np.linspace(0.1, 3.0, 50), np.full(50, 3.0)])
    mask = maintenance_mask(ce, threshold=0.002)
    assert mask[:10].sum() == 0, "the ramp must not be in maintenance"
    assert mask[-40:].all(), "the plateau must be in maintenance"


def test_artifact_mask_drops_an_outlier():
    x = np.zeros(100)
    x[50] = 1000.0
    assert not artifact_mask(x, k=4.0)[50]
    assert artifact_mask(x, k=4.0).sum() == 99


def test_emax_is_monotone_and_bounded():
    ce = np.linspace(0.01, 5, 50)
    e = emax(ce, 2.0, 2.0)
    assert np.all(np.diff(e) > 0)
    assert e.min() >= 0.0 and e.max() < 1.0


def test_fit_emax_recovers_a_known_curve():
    ce = np.linspace(0.6, 3.0, 200)
    y = -5.0 * emax(ce, 1.8, 2.5) + 2.0
    fit = fit_emax(ce, y)
    assert fit["ec50"] == pytest.approx(1.8, abs=0.6)
    assert fit["amp"] == pytest.approx(-5.0, abs=0.6)
    assert fit["r2"] > 0.98


def test_quintile_share_is_near_zero_when_the_effect_ignores_concentration():
    rng = np.random.default_rng(0)
    ce = np.linspace(0.6, 3.0, 400)
    shares = [quintile_share(ce, rng.normal(0.0, 1.0, 400)) for _ in range(50)]
    assert abs(float(np.median(shares))) < 0.05, "a null signal must not produce a share"
    assert np.percentile(shares, 95) < 0.10


def test_quintile_share_is_large_when_the_effect_follows_concentration():
    ce = np.linspace(0.6, 3.0, 400)
    y = -6.0 * emax(ce, 1.8, 2.5) + np.random.default_rng(1).normal(0.0, 0.3, 400)
    assert abs(quintile_share(ce, y)) > 0.7


def test_quintile_share_is_signed():
    ce = np.linspace(0.6, 3.0, 400)
    rising = 6.0 * emax(ce, 1.8, 2.5)
    falling = -rising
    assert quintile_share(ce, rising) > 0.5
    assert quintile_share(ce, falling) < -0.5


def test_attributable_share_delegates_to_the_quintile_estimator():
    ce = np.linspace(0.6, 3.0, 400)
    y = -6.0 * emax(ce, 1.8, 2.5)
    assert attributable_share(ce, y) == pytest.approx(quintile_share(ce, y))


def test_lag_smooths_and_preserves_a_constant():
    ce = np.full(20, 2.0)
    assert np.allclose(lag(ce, 3), 2.0)
    step = np.concatenate([np.zeros(10), np.ones(10)])
    lagged = lag(step, 3)
    assert lagged[0] == 0.0 and lagged[-1] > 0.9 and lagged[10] < 0.5
