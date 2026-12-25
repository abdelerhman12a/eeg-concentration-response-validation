"""Recording sources. Every loader returns (eeg, fs, ce, ce_fs, meta)."""
import os
import numpy as np
import pandas as pd


def _ce_table(path, ce_col="ce", t_col="time"):
    df = pd.read_csv(path)
    if ce_col not in df.columns:
        raise ValueError(f"{path}: no column '{ce_col}'. Columns: {list(df.columns)}")
    t = df[t_col].to_numpy(float) if t_col in df.columns else np.arange(len(df), dtype=float)
    v = df[ce_col].to_numpy(float)
    fs = 1.0 / np.median(np.diff(t)) if len(t) > 1 else 1.0
    return v, fs


def load_csv(eeg_path, fs, ce_path, ce_col="ce", cfg=None):
    df = pd.read_csv(eeg_path)
    col = "uv" if "uv" in df.columns else df.columns[-1]
    eeg = df[col].to_numpy(float)
    ce, cefs = _ce_table(ce_path, ce_col)
    return eeg, float(fs), ce, cefs, {"source": "csv", "file": eeg_path}


def load_npy(eeg_path, fs, ce_path, ce_col="ce", cfg=None):
    eeg = np.load(eeg_path)
    ce, cefs = _ce_table(ce_path, ce_col)
    return eeg, float(fs), ce, cefs, {"source": "npy", "file": eeg_path}


def load_edf(edf_path, ce_path, ce_col="ce", ch=None, cfg=None):
    try:
        import mne
    except ImportError as exc:
        raise RuntimeError("EDF input needs mne: pip install mne") from exc
    raw = mne.io.read_raw_edf(edf_path, preload=True, verbose="ERROR")
    if ch:
        raw.pick([ch])
    fs = float(raw.info["sfreq"])
    eeg = raw.get_data()[0]
    ce, cefs = _ce_table(ce_path, ce_col)
    return eeg, fs, ce, cefs, {"source": "edf", "file": edf_path, "channel": ch}


def find_bids_eeg(bids_root, subject=None):
    """Return {subject: eeg_file} for BIDS-EEG datasets (EDF or CSV sidecars)."""
    out = {}
    for root, _, files in os.walk(bids_root):
        for f in files:
            if f.endswith("_eeg.edf") or f.endswith("_eeg.csv"):
                sub = f.split("_")[0]
                if subject and sub != subject:
                    continue
                out.setdefault(sub, os.path.join(root, f))
    return out


def load_vitaldb(caseid, cache_dir, eeg_track="BIS/EEG1_WAV", ce_track="Orchestra/PPF20_CE", cfg=None):
    """VitalDB .vital file: EEG at cfg.fs, concentration at 1 Hz (the numeric tracks are 1 Hz)."""
    from vitaldb import VitalFile
    path = os.path.join(cache_dir, f"{caseid}.vital")
    if not os.path.exists(path):
        raise FileNotFoundError(f"{path} not found; this loader never downloads")
    have = set(VitalFile(path).get_track_names())
    if eeg_track not in have:
        raise ValueError(f"{caseid}: no {eeg_track}")
    fs = float(getattr(cfg, "fs", 128.0))
    eeg = VitalFile(path, track_names=[eeg_track]).to_numpy([eeg_track], 1.0 / fs)[:, 0]
    ce = VitalFile(path, track_names=[ce_track]).to_numpy([ce_track], 1.0)[:, 0] if ce_track in have \
        else np.zeros(0)
    ce = pd.Series(ce).ffill(limit=120).to_numpy()
    return eeg, fs, ce, 1.0, {"source": "vitaldb", "caseid": int(caseid)}
