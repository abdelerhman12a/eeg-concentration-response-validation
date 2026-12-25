"""The three estimators of a concentration-attributable effect."""
import numpy as np
from scipy.optimize import least_squares

TARGETS = {"delta": "d_delta", "alpha": "d_alpha", "exponent": "d_exponent"}


def emax_pred(p, ce):
    e0, emax, ec50, h = p
    ec50 = max(ec50, 1e-3); h = max(h, 0.2)
    return e0 + (emax - e0) * ce ** h / (ec50 ** h + ce ** h)


def fit_emax(ce, y, cfg):
    ce = np.asarray(ce, float); y = np.asarray(y, float)
    ok = np.isfinite(ce) & np.isfinite(y)
    ce, y = ce[ok], y[ok]
    if len(y) < 40:
        return None
    lo_e, hi_e, lo_h, hi_h = cfg.emax_bounds

    def res(p):
        return emax_pred(p, ce) - y

    best = None
    for e0 in (np.min(y), np.percentile(y, 10)):
        for ec in (0.5, 1.5, 3.0, 5.0):
            try:
                r = least_squares(res, [e0, np.max(y), ec, 1.0],
                                  bounds=([-100, -100, lo_e, lo_h], [100, 100, hi_e, hi_h]), max_nfev=200)
            except Exception:
                continue
            if best is None or r.cost < best.cost:
                best = r
    return best.x if best is not None else None


def p95_minus_p5(v):
    v = np.asarray(v, float); v = v[np.isfinite(v)]
    if len(v) < 10:
        return np.nan
    return float(np.percentile(v, 95) - np.percentile(v, 5))


def quintile_diff(ce, y, min_epochs=2):
    ok = np.isfinite(ce) & np.isfinite(y)
    ce, y = ce[ok], y[ok]
    if len(y) < 25:
        return np.nan, 0
    q = np.quantile(ce, [0.2, 0.4, 0.6, 0.8])
    b = np.digitize(ce, q)
    counts = np.array([(b == i).sum() for i in range(5)])
    if counts.min() < min_epochs:
        return np.nan, int(counts.min())
    means = np.array([y[b == i].mean() for i in range(5)])
    return float(means[4] - means[0]), int(counts.min())


def estimate_case(df, target, emax_params, cfg):
    col = TARGETS[target]
    m = df.maintenance.to_numpy() & np.isfinite(df[col].to_numpy(float))
    if m.sum() < cfg.min_epochs:
        return None
    y = df[col].to_numpy(float)[m]
    ce = df.ce.to_numpy(float)[m]
    out = {"n_epochs": int(m.sum()), "ce_p5": float(np.percentile(ce, 5)),
           "ce_p95": float(np.percentile(ce, 95))}
    out["raw"] = p95_minus_p5(y)
    if emax_params is not None:
        pred = emax_pred(emax_params, ce)
        out["emax"] = p95_minus_p5(pred)
    else:
        out["emax"] = float("nan")
    qd, minq = quintile_diff(ce, y, cfg.min_quintile_epochs)
    out["quintile"] = qd; out["min_quintile_epochs"] = minq
    r = out["emax"]
    out["ratio_emax_to_raw"] = float(r / out["raw"]) if np.isfinite(r) and np.isfinite(out["raw"]) and out["raw"] != 0 else float("nan")
    return out
