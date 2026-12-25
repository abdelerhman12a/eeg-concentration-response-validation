"""The run pipeline: load, fit, estimate, summarise, judge."""
import json
import os
import numpy as np
import pandas as pd
from .config import Config
from .features import epoch_features
from .estimators import estimate_case, fit_emax, TARGETS
from .stats import summarise
from . import sources

KEYS = ["raw", "emax", "quintile", "ratio_emax_to_raw", "ce_p5", "ce_p95", "n_epochs"]


def _features_for(case, args, cfg, cache_dir):
    path = os.path.join(cache_dir, f"feat_{case}.npz")
    if os.path.exists(path):
        z = np.load(path, allow_pickle=True)
        return pd.DataFrame({k: z[k] for k in z.files})
    if args.source == "vitaldb":
        eeg, fs, ce, cefs, meta = sources.load_vitaldb(case, args.cache, cfg=cfg)
    elif args.source == "csv":
        eeg, fs, ce, cefs, meta = sources.load_csv(args.eeg, args.fs, args.ce, args.ce_col, cfg)
    elif args.source == "npy":
        eeg, fs, ce, cefs, meta = sources.load_npy(args.eeg, args.fs, args.ce, args.ce_col, cfg)
    elif args.source == "edf":
        eeg, fs, ce, cefs, meta = sources.load_edf(args.eeg, args.ce, args.ce_col, args.ch, cfg)
    else:
        raise SystemExit(f"unknown source {args.source}")
    df = epoch_features(eeg, fs, ce, cefs, cfg)
    if len(df):
        os.makedirs(cache_dir, exist_ok=True)
        np.savez_compressed(path, **{c: df[c].to_numpy() for c in df.columns})
    return df


def run(args, cfg=None):
    cfg = cfg or Config()
    out_dir = args.out
    os.makedirs(out_dir, exist_ok=True)
    cache_dir = os.path.join(out_dir, "cache")
    cases = pd.read_csv(args.cases)
    if "case_id" not in cases.columns:
        cases = cases.rename(columns={cases.columns[0]: "case_id"})
    split = dict(zip(cases.case_id.astype(int), cases.get("split", pd.Series(dtype=str))))

    feats, skipped = {}, []
    for cid in cases.case_id:
        try:
            df = _features_for(cid, args, cfg, cache_dir)
        except Exception as exc:
            skipped.append({"case": int(cid), "reason": str(exc)[:120]})
            continue
        if len(df) == 0:
            skipped.append({"case": int(cid), "reason": "no epochs"})
            continue
        feats[int(cid)] = df

    params = {}
    for t in args.targets:
        ce_all, y_all = [], []
        for cid, df in feats.items():
            if split.get(cid) != args.fit_split:
                continue
            m = df.maintenance.to_numpy() & np.isfinite(df[TARGETS[t]].to_numpy(float))
            ce_all.append(df.ce.to_numpy(float)[m]); y_all.append(df[TARGETS[t]].to_numpy(float)[m])
        if not ce_all:
            params[t] = None
            continue
        ce = np.concatenate(ce_all); y = np.concatenate(y_all)
        if len(y) > 200000:
            idx = np.random.default_rng(0).choice(len(y), 200000, replace=False)
            ce, y = ce[idx], y[idx]
        p = fit_emax(ce, y, cfg)
        params[t] = None if p is None else [float(x) for x in p]

    results = {}
    for t in args.targets:
        per = []
        for cid, df in feats.items():
            if split.get(cid) != args.eval_split:
                continue
            r = estimate_case(df, t, params[t], cfg)
            if r is not None:
                r["case"] = cid
                per.append(r)
        results[t] = {"summary": summarise(per, KEYS, cfg), "per_case": per, "emax_params": params[t],
                      "emax_railed": (None if params[t] is None else {
                          "hill_at_upper_bound": bool(abs(params[t][3] - cfg.emax_bounds[3]) < 1e-6),
                          "ec50_at_bound": bool(abs(params[t][2] - cfg.emax_bounds[0]) < 1e-6
                                                or abs(params[t][2] - cfg.emax_bounds[1]) < 1e-6)})}

    verdicts = {}
    for t, tgt in (args.target or {}).items():
        s = results.get(t, {}).get("summary")
        if not s or not tgt:
            continue
        lo, hi = args.accept
        v = {}
        for est in ("quintile", "emax", "raw"):
            med = s[est]["median"]
            v[est] = None if not np.isfinite(med) else {
                "estimate": med, "target": tgt, "ratio": med / tgt,
                "pass": bool(lo <= (med / tgt) <= hi)}
        v["primary_estimator"] = getattr(args, "verdict_on", "raw")
        v["pass"] = v[v["primary_estimator"]]["pass"] if v.get(v["primary_estimator"]) else None
        verdicts[t] = v

    report = {
        "tool": "cnseeg", "version": __import__("cnseeg").__version__,
        "source": args.source, "cases_file": os.path.abspath(args.cases),
        "n_cases_loaded": len(feats), "skipped": skipped,
        "fit_split": args.fit_split, "eval_split": args.eval_split,
        "config": {k: getattr(cfg, k) for k in
                   ("fs", "highpass_hz", "epoch_s", "max_ptp_uv", "max_nan_frac", "bands",
                    "exponent_band", "exponent_exclude", "maintenance_dce_dt", "min_epochs",
                    "min_quintile_epochs", "emax_bounds", "boot")},
        "target_source": args.target_source, "accept_band": list(args.accept),
        "verdict_on": getattr(args, "verdict_on", "raw"),
        "results": {t: {"summary": r["summary"], "emax_params": r["emax_params"],
                        "emax_railed": r["emax_railed"], "per_case": r["per_case"]}
                    for t, r in results.items()},
        "verdicts": verdicts,
    }
    with open(os.path.join(out_dir, "report.json"), "w") as f:
        json.dump(report, f, indent=1)
    return report
