"""The gates. Each one answers a question a device-company reviewer asks.

Every gate returns a dict with at least: id, question, status
(pass / fail / indeterminate), the numbers it measured, and the threshold it
was compared against. No gate writes prose about what it did not measure.
"""
from __future__ import annotations

import numpy as np

from .metrics import artifact_mask, attributable_share, maintenance_mask, signed_change, swing

DEFAULTS = {
    "maintenance_threshold": 0.002,
    "min_epochs": 20,
    "artifact_k": 4.0,
    "ratio_band": (0.5, 2.0),
    "share_tolerance": 0.15,
    "null_margin": 0.10,
    "mask_share_tolerance": 0.20,
    "lag_epochs": 3,
    "lag_share_fraction": 0.5,
}

GATE_IDS = (
    "amplitude_sign",
    "attributable_share",
    "awake_baseline",
)


def _rows(cases, model, cfg, threshold=None, k=None):
    threshold = cfg["maintenance_threshold"] if threshold is None else threshold
    k = cfg["artifact_k"] if k is None else k
    rows = []
    for case in cases:
        mask = maintenance_mask(case["ce"], threshold) & artifact_mask(case["observed"], k)
        ce, y = case["ce"][mask], case["observed"][mask]
        if ce.size < cfg["min_epochs"]:
            continue
        pred = model.predict(ce)
        obs = swing(y)
        obs_change = signed_change(y, ce)
        pred_change = signed_change(pred, ce)
        rows.append({
            "case_id": case["case_id"],
            "epochs": int(ce.size),
            "observed_swing": obs,
            "predicted_swing": swing(pred),
            "observed_change": obs_change,
            "predicted_change": pred_change,
            "ratio": (pred_change / obs_change) if abs(obs_change) > 1e-9 else float("nan"),
            "share": attributable_share(ce, y),
            "true_share": case.get("true_share"),
        })
    return rows


def _median(rows, key):
    vals = [r[key] for r in rows if np.isfinite(r[key])]
    return float(np.median(vals)) if vals else float("nan")


def gate_amplitude_sign(rows, cfg):
    ratio = _median(rows, "ratio")
    same_sign = sum(
        1 for r in rows
        if np.isfinite(r["ratio"]) and np.sign(r["predicted_change"]) == np.sign(r["observed_change"])
    )
    frac_same_sign = same_sign / len(rows) if rows else 0.0
    lo, hi = cfg["ratio_band"]
    status = "pass" if (np.isfinite(ratio) and lo <= ratio <= hi and frac_same_sign >= 0.8) else "fail"
    if not rows:
        status = "indeterminate"
    return {
        "id": "amplitude_sign",
        "question": "Can the model produce the observed swing, in the observed direction, at its own parameters?",
        "status": status,
        "metrics": {
            "median_ratio": ratio,
            "fraction_same_sign": frac_same_sign,
            "cases": len(rows),
            "median_observed_swing": _median(rows, "observed_swing"),
            "median_predicted_swing": _median(rows, "predicted_swing"),
            "median_observed_change": _median(rows, "observed_change"),
            "median_predicted_change": _median(rows, "predicted_change"),
        },
        "threshold": {"ratio_band": [lo, hi], "min_same_sign": 0.8},
    }


def gate_attributable_share(rows, cfg):
    share = _median(rows, "share")
    attributable_change = share * _median(rows, "observed_change") if np.isfinite(share) else float("nan")
    pred = _median(rows, "predicted_change")
    ratio = (pred / attributable_change) if np.isfinite(attributable_change) and abs(attributable_change) > 1e-9 else float("nan")
    lo, hi = cfg["ratio_band"]
    status = "pass" if (np.isfinite(ratio) and lo <= ratio <= hi) else "fail"
    if not rows:
        status = "indeterminate"
    return {
        "id": "attributable_share",
        "question": "How much of the raw swing follows concentration, and is the model scored against that part?",
        "status": status,
        "metrics": {
            "median_share_of_raw": share,
            "attributable_change": attributable_change,
            "median_predicted_change": pred,
            "ratio_to_attributable": ratio,
        },
        "threshold": {"ratio_band": [lo, hi]},
    }


def gate_awake_baseline(cases, cfg):
    rows = []
    for case in cases:
        mask = maintenance_mask(case["ce"], cfg["maintenance_threshold"])
        if int(mask.sum()) < cfg["min_epochs"]:
            continue
        rows.append({"maintenance_swing": swing(case["observed"][mask]), "awake_swing": swing(case["awake"])})
    if not rows:
        return {"id": "awake_baseline", "question": "Is a pre-induction window a usable awake reference?",
                "status": "indeterminate", "metrics": {}, "threshold": {}}
    m = float(np.median([r["maintenance_swing"] for r in rows]))
    a = float(np.median([r["awake_swing"] for r in rows]))
    status = "pass" if a < m else "fail"
    return {
        "id": "awake_baseline",
        "question": "Is a pre-induction window a usable awake reference?",
        "status": status,
        "metrics": {"maintenance_swing": m, "awake_swing": a, "ratio": (a / m) if m else float("nan"), "cases": len(rows)},
        "threshold": {"expect": "awake_swing < maintenance_swing"},
    }


def run_all(cases, model, cfg=None):
    """Run every gate that exists in this version and return the result set."""
    cfg = dict(DEFAULTS, **(cfg or {}))
    rows = _rows(cases, model, cfg)
    results = {
        "amplitude_sign": gate_amplitude_sign(rows, cfg),
        "attributable_share": gate_attributable_share(rows, cfg),
        "awake_baseline": gate_awake_baseline(cases, cfg),
    }
    passed = sum(1 for r in results.values() if r["status"] == "pass")
    return {
        "model": model.describe(),
        "config": cfg,
        "cases": len(rows),
        "gates": results,
        "summary": {"gates": len(results), "passed": passed,
                    "failed": sum(1 for r in results.values() if r["status"] == "fail")},
    }
