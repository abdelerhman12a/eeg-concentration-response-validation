"""Estimators shared by the gates. Numpy only, deterministic, CPU only."""
from __future__ import annotations

import numpy as np


def emax(ce, ec50, hill):
    """Hill-form concentration-response curve, the standard Emax shape."""
    ce = np.asarray(ce, dtype=float)
    return ce ** hill / (ec50 ** hill + ce ** hill)


def swing(x):
    """The raw p95-minus-p5 swing, the statistic most published targets use."""
    x = np.asarray(x, dtype=float)
    if x.size == 0:
        return float("nan")
    lo, hi = np.percentile(x, [5, 95])
    return float(hi - lo)


def maintenance_mask(ce, threshold=0.002):
    """Epochs in the maintenance regime: |dCe/dt| below `threshold` ug/mL per 5 s."""
    ce = np.asarray(ce, dtype=float)
    d = np.abs(np.gradient(ce))
    return d < threshold


def artifact_mask(observed, k=4.0):
    """Drop epochs far from the case median, the way a peak-to-peak rule would."""
    x = np.asarray(observed, dtype=float)
    med = np.median(x)
    mad = np.median(np.abs(x - med)) + 1e-9
    return np.abs(x - med) < k * 1.4826 * mad


def fit_emax(ce, y):
    """Grid-search a four-parameter Emax with a linear amplitude and offset.

    Deterministic and dependency-free: the grid is fixed, the amplitude and
    offset are solved in closed form for each (EC50, Hill) pair.
    """
    ce = np.asarray(ce, dtype=float)
    y = np.asarray(y, dtype=float)
    if ce.size < 5:
        return {"ec50": float("nan"), "hill": float("nan"), "amp": 0.0, "offset": float(np.mean(y)) if y.size else 0.0, "r2": float("nan")}

    best = None
    for ec50 in np.linspace(0.5, 5.0, 24):
        for hill in np.linspace(0.5, 6.0, 12):
            e = ce ** hill / (ec50 ** hill + ce ** hill)
            A = np.column_stack([e, np.ones_like(e)])
            try:
                coef, *_ = np.linalg.lstsq(A, y, rcond=None)
            except np.linalg.LinAlgError:
                continue
            pred = A @ coef
            ss_res = float(np.sum((y - pred) ** 2))
            if best is None or ss_res < best[0]:
                best = (ss_res, ec50, hill, coef)

    ss_res, ec50, hill, coef = best
    pred = coef[0] * (ce ** hill / (ec50 ** hill + ce ** hill)) + coef[1]
    ss_tot = float(np.sum((y - np.mean(y)) ** 2)) or 1e-12
    return {
        "ec50": float(ec50),
        "hill": float(hill),
        "amp": float(coef[0]),
        "offset": float(coef[1]),
        "r2": float(1.0 - ss_res / ss_tot),
    }


def emax_swing(ce, params):
    """The fitted Emax curve's own swing across the case's concentration range."""
    ce = np.asarray(ce, dtype=float)
    e = ce ** params["hill"] / (params["ec50"] ** params["hill"] + ce ** params["hill"])
    return swing(params["amp"] * e + params["offset"])


def quintile_share(ce, y, n=5):
    """Share of the raw swing that tracks concentration, by concentration bins.

    The conditional mean of the effect inside each concentration bin removes
    epoch-level estimation noise without fitting a flexible curve to it, so a
    signal that carries no drug effect cannot be talked into one.
    """
    ce = np.asarray(ce, dtype=float)
    y = np.asarray(y, dtype=float)
    if ce.size < n * 2:
        return float("nan")
    edges = np.quantile(ce, np.linspace(0.0, 1.0, n + 1))
    edges[-1] += 1e-9
    means = [float(np.mean(y[(ce >= edges[i]) & (ce < edges[i + 1])])) for i in range(n)
             if np.any((ce >= edges[i]) & (ce < edges[i + 1]))]
    if len(means) < 3:
        return float("nan")
    raw = swing(y)
    if not np.isfinite(raw) or abs(raw) < 1e-9:
        return float("nan")
    return float((max(means) - min(means)) / raw)


def attributable_share(ce, y):
    """Fraction of the raw swing that follows concentration, estimated per case."""
    return quintile_share(ce, y)


def lag(ce, tau_epochs):
    """First-order lag of a concentration series, `tau_epochs` epochs."""
    ce = np.asarray(ce, dtype=float)
    if tau_epochs <= 0:
        return ce.copy()
    a = float(np.exp(-1.0 / tau_epochs))
    out = np.empty_like(ce)
    acc = ce[0]
    for i, v in enumerate(ce):
        acc = a * acc + (1.0 - a) * v
        out[i] = acc
    return out
