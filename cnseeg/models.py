"""Model path: score a model without any EEG file.

Two accepted forms:
  1. A CSV of simulated epochs with columns case_id, ce and one column per target
     (log_delta / log_alpha / exponent, or delta / alpha / exponent). Each row is one
     simulated epoch at one concentration; the harness runs the same three estimators
     over those rows, so a model is scored exactly like a recording.
  2. A Python callable given as "module:function". It is called once per case as
     func(case_id, ce_array) and must return a dict with keys delta, alpha, exponent
     (arrays the same length as ce_array, in dB relative to the model's own drug-free
     state). The harness treats those as the model's per-epoch predictions.
"""
import importlib
import numpy as np
import pandas as pd


def load_model_csv(path):
    df = pd.read_csv(path)
    if "case_id" not in df.columns or "ce" not in df.columns:
        raise ValueError("model CSV needs case_id and ce columns")
    return {"kind": "csv", "frame": df}


def load_model_callable(spec):
    mod, _, fn = spec.partition(":")
    if not fn:
        raise ValueError('callable spec must be "module:function"')
    return {"kind": "callable", "fn": getattr(importlib.import_module(mod), fn)}


def model_cases(model):
    if model["kind"] == "csv":
        return sorted(model["frame"].case_id.unique().tolist())
    return None


def model_frame(model, case_id, target, cfg):
    """Return a frame with the columns estimate_case expects, for one case."""
    if model["kind"] == "callable":
        ce = np.linspace(cfg.model_ce_min, cfg.model_ce_max, cfg.model_points)
        d = model["fn"](case_id, ce)
        col = {"delta": "delta", "alpha": "alpha", "exponent": "exponent"}[target]
        if col not in d:
            raise ValueError(f"model callable did not return '{col}'")
        y = np.asarray(d[col], float)
        df = pd.DataFrame({"ce": ce, "y": y})
    else:
        df = model["frame"][model["frame"].case_id == case_id].copy()
        cands = [f"log_{target}", target, f"d_{target}"]
        col = next((c for c in cands if c in df.columns), None)
        if col is None:
            raise ValueError(f"model CSV has no column for {target}; tried {cands}")
        df = pd.DataFrame({"ce": df.ce.to_numpy(float), "y": df[col].to_numpy(float)})
    df["maintenance"] = np.isfinite(df.ce) & np.isfinite(df.y) & (df.ce > 0)
    df["d_" + target] = df.y - df.y.mean()
    return df
