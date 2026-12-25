"""Case-level summaries. Uncertainty is a cluster bootstrap over cases, never over epochs."""
import numpy as np


def boot_median(v, boot=4000, seed=0):
    v = np.asarray([x for x in v if np.isfinite(x)], float)
    if len(v) < 5:
        return dict(median=float("nan"), q1=float("nan"), q3=float("nan"), lo=float("nan"),
                    hi=float("nan"), n=int(len(v)))
    rng = np.random.default_rng(seed)
    d = rng.choice(v, (boot, len(v))).mean(1)
    return dict(median=float(np.median(v)), q1=float(np.percentile(v, 25)),
                q3=float(np.percentile(v, 75)), lo=float(np.percentile(d, 2.5)),
                hi=float(np.percentile(d, 97.5)), n=int(len(v)))


def summarise(per_case, keys, cfg):
    out = {"n_cases": len(per_case)}
    for k in keys:
        out[k] = boot_median([r.get(k, np.nan) for r in per_case], cfg.boot, cfg.seed)
    return out
