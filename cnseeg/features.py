"""Epoching, quality gates, band power and the aperiodic exponent."""
import numpy as np
import pandas as pd
from scipy.signal import butter, filtfilt


def _highpass(x, fs, fc):
    b, a = butter(2, fc / (fs / 2.0), btype="highpass")
    good = np.isfinite(x)
    if good.sum() > 10 * fs:
        x = x.copy()
        x[good] = filtfilt(b, a, x[good]).astype(np.float32)
    return x


def epoch_features(eeg, fs, ce, ce_fs, cfg):
    """Reduce one recording to per-epoch features.

    eeg: 1-D EEG samples. ce: effect-site concentration series. ce_fs: its sampling rate.
    Returns a DataFrame with t, ce, log_<band>, exponent, valid and the concentration slope.
    """
    eeg = np.asarray(eeg, dtype=np.float32)
    n_ep_samp = int(round(cfg.fs * cfg.epoch_s))
    if fs != cfg.fs:
        from scipy.signal import resample_poly
        from fractions import Fraction
        fr = Fraction(int(cfg.fs), int(fs)).limit_denominator(200)
        eeg = resample_poly(eeg, fr.numerator, fr.denominator).astype(np.float32)
    eeg = _highpass(eeg, cfg.fs, cfg.highpass_hz)
    n = len(eeg) // n_ep_samp
    if n < 2:
        return pd.DataFrame()
    E = eeg[: n * n_ep_samp].reshape(n, n_ep_samp).astype(np.float64)
    nanf = np.isnan(E).mean(axis=1)
    idx = np.arange(n_ep_samp)
    for i in np.where((nanf > 0) & (nanf < cfg.max_nan_frac))[0]:
        row = E[i]
        g = ~np.isnan(row)
        if g.sum() > n_ep_samp * 0.5:
            row[~g] = np.interp(idx[~g], idx[g], row[g])
    E = np.nan_to_num(E - np.nanmean(E, axis=1, keepdims=True), nan=0.0)
    ptp = E.max(1) - E.min(1)
    valid = (nanf < cfg.max_nan_frac) & (ptp < cfg.max_ptp_uv)

    win = np.hanning(n_ep_samp)
    P = np.abs(np.fft.rfft(E * win, axis=1)) ** 2
    f = np.fft.rfftfreq(n_ep_samp, 1.0 / cfg.fs)
    out = {"t": (np.arange(n) + 0.5) * cfg.epoch_s, "valid": valid}
    for name, (lo, hi) in cfg.bands.items():
        m = (f >= lo) & (f < hi)
        out["log_" + name] = np.log10(P[:, m].sum(1) + 1e-6)
    lo, hi = cfg.exponent_band
    xlo, xhi = cfg.exponent_exclude
    m = (f >= lo) & (f <= hi) & ~((f >= xlo) & (f <= xhi))
    X = np.log10(f[m]); Xc = X - X.mean()
    Y = np.log10(P[:, m] + 1e-30)
    out["exponent"] = -(Y * Xc).sum(1) / (Xc ** 2).sum()

    ce = np.asarray(ce, dtype=float)
    if len(ce) and cfg.ke0_per_min:
        # first-order effect-site equilibration: the maintenance mask is defined on this series
        dt = 1.0 / float(ce_fs) if ce_fs else 1.0
        a = 1.0 - np.exp(-cfg.ke0_per_min / 60.0 * dt)
        eff = np.empty_like(ce); acc = 0.0
        for i, v in enumerate(np.nan_to_num(ce)):
            acc = acc + a * (v - acc) if np.isfinite(v) else acc
            eff[i] = acc
        ce = eff
    if ce_fs != 1.0:
        t_ce = np.arange(len(ce)) / ce_fs
        out["ce"] = np.interp(out["t"], t_ce, ce)
    else:
        k = np.clip(out["t"].astype(int), 0, max(len(ce) - 1, 0)) if len(ce) else np.zeros(n)
        out["ce"] = ce[k] if len(ce) else np.full(n, np.nan)
    df = pd.DataFrame(out)
    df["dce_dt"] = np.abs(np.gradient(np.nan_to_num(df.ce.to_numpy()))) / cfg.epoch_s
    df["maintenance"] = df.valid & np.isfinite(df.ce) & (df.ce > 0) & (df.dce_dt < cfg.maintenance_dce_dt)
    for b in cfg.bands:
        df["d_" + b] = df["log_" + b] - np.nanmedian(df.loc[df.valid, "log_" + b])
    df["d_exponent"] = df["exponent"] - np.nanmedian(df.loc[df.valid, "exponent"])
    return df
