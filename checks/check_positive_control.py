"""Positive control: does the harness pass what it should pass, and where does it stop detecting?

Arm 1, synthetic: signal built from a drug effect, a stimulation component and noise in known
proportions. The harness must recover the share it was given, and must start refusing as that share
falls. This gives the detection floor.
Arm 2, propofol: a model that is right by construction (the four-parameter Emax fitted to the same
concentration series) is run through the same criteria. It must come back supported.

Run: python3 checks/check_positive_control.py
"""
import json, pathlib, sys
import numpy as np, pandas as pd

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from cnseeg.config import Config
from cnseeg.estimators import fit_emax, emax_pred, p95_minus_p5, quintile_diff

RNG = np.random.default_rng(11)
cfg = Config()

# ---------------- arm 1: synthetic with known ground truth ----------------
def simulate_case(n_epoch=200, share=0.3, amp=4.0, ec50=2.0, hill=2.0, stim_rate=0.03, stim_amp=1.5):
    t = np.arange(n_epoch)
    ce = np.where(t < 0.4 * n_epoch, 3.0 * t / (0.4 * n_epoch), 3.0) + RNG.normal(0, 0.05, n_epoch)
    ce = np.clip(ce, 0.01, None)
    drug = amp * ce ** hill / (ec50 ** hill + ce ** hill)
    stim = np.zeros(n_epoch)
    for i in np.where(RNG.random(n_epoch) < stim_rate)[0]:
        k = min(4, n_epoch - i)
        stim[i:i + k] += stim_amp * np.exp(-np.arange(k) / 1.5)
    v_drug, v_stim = drug.var(), stim.var()
    if share <= 0:                                  # null arm: stimulation and noise only
        y = stim + RNG.normal(0, 2.0, n_epoch)
        return dict(ce=ce, y=y - y.mean(), true_share=0.0)
    target_var_noise = (v_drug / share) - v_drug - v_stim
    if target_var_noise <= 0:                      # share unreachable with this stim amplitude
        return None
    y = drug + stim + RNG.normal(0, np.sqrt(target_var_noise), n_epoch)
    return dict(ce=ce, y=y - y.mean(), true_share=v_drug / y.var())

def run_level(share, n_cases=40):
    rows = []
    for _ in range(n_cases):
        d = simulate_case(share=share)
        if d is None:
            return None
        ce, y = d["ce"], d["y"]
        raw = p95_minus_p5(y)
        q, minq = quintile_diff(ce, y, 1)
        p = fit_emax(ce, y, cfg)
        em = p95_minus_p5(emax_pred(p, ce)) if p is not None else np.nan
        rows.append(dict(raw=raw, quintile=q, emax=em, recovered=q / raw if raw else np.nan,
                         true_share=d["true_share"], emax_sign=np.sign(p[1]) if p is not None else 0))
    df = pd.DataFrame(rows)
    # detection: does the case-level bootstrap interval of the quintile estimate exclude zero?
    v = df.quintile.dropna().to_numpy()
    boot = np.median(v[RNG.integers(0, len(v), (2000, len(v)))], axis=1)
    detect = bool(np.percentile(boot, 2.5) > 0)
    return dict(true_share=float(df.true_share.median()), recovered_share=float(df.recovered.median()),
                detection_rate=float(detect), n_cases=len(df),
                quintile_median=float(np.median(v)), raw_median=float(df.raw.median()),
                emax_median=float(df.emax.median()) if df.emax.notna().any() else None,
                emax_positive_frac=float((df.emax_sign > 0).mean()))

print("== arm 1: synthetic, known ground truth")
levels = [0.50, 0.35, 0.20, 0.10, 0.05, 0.02, 0.0]
syn = []
for s in levels:
    r = run_level(s)
    if r is None:
        print("  share %.2f : unreachable (stimulation alone exceeds the variance budget)" % s)
        continue
    syn.append(r)
    print("  true share %.2f -> recovered %.2f | detection %s | raw %.2f | quintile %.2f | emax %s"
          % (r["true_share"], r["recovered_share"], "yes" if r["detection_rate"] else "NO",
             r["raw_median"], r["quintile_median"],
             "n/a" if r["emax_median"] is None else "%.2f" % r["emax_median"]))
print("\n== arm 1b: same sweep with thin data (25 epochs per case, the harness minimum is 20)")
thin = []
for s_ in [0.35, 0.20, 0.10, 0.05, 0.0]:
    rows = []
    for _ in range(40):
        d = simulate_case(n_epoch=25, share=s_)
        if d is None:
            continue
        ce, y = d["ce"], d["y"]
        raw = p95_minus_p5(y); q, _ = quintile_diff(ce, y, 1)
        rows.append(dict(raw=raw, quintile=q, true_share=d["true_share"]))
    if not rows:
        continue
    df = pd.DataFrame(rows); v = df.quintile.dropna().to_numpy()
    boot = np.median(v[RNG.integers(0, len(v), (2000, len(v)))], axis=1)
    det = bool(np.percentile(boot, 2.5) > 0)
    thin.append(dict(true_share=float(df.true_share.median()), detection_rate=det,
                     quintile_median=float(np.median(v)), raw_median=float(df.raw.median()),
                     recovered_share=float(np.median(df.quintile / df.raw))))
    print("  true share %.2f -> recovered %.2f | detection %s | raw %.2f | quintile %.2f"
          % (thin[-1]["true_share"], thin[-1]["recovered_share"], "yes" if det else "NO",
             thin[-1]["raw_median"], thin[-1]["quintile_median"]))
turn = [r["true_share"] for r in syn if not r["detection_rate"]]
print("  detection holds down to true share %.2f; first failure at %.2f"
      % (max([r["true_share"] for r in syn if r["detection_rate"]], default=float("nan")),
         min(turn) if turn else float("nan")))

# ---------------- arm 2: propofol, a model that is right by construction ----------------
att = json.load(open(ROOT / "results" / "attributable.json"))["stable"]
sens = json.load(open(ROOT / "results" / "propofol_mask_sensitivity.json"))
alpha = json.load(open(ROOT / "results" / "alpha_swing.json"))
print("\n== arm 2: propofol positive control (Emax fitted to the same concentration series)")
crit = {}
SRC = {"delta": att, "alpha": alpha, "exponent": att}
for tgt, key in (("delta", "delta"), ("alpha", "alpha"), ("exponent", "exp")):
    src = SRC[tgt]
    em = src[key + "_emax"]["median"]; q = src[key + "_q"]["median"]; raw = src[key + "_raw"]["median"]
    ratio = em / q
    crit[tgt] = dict(emax=em, quintile=q, raw=raw, ratio_model_to_quintile=ratio,
                     amplitude_within_2x=bool(0.5 <= ratio <= 2.0),
                     same_sign=bool(np.sign(em) == np.sign(q)),
                     share=em / raw)
    print("  %-9s model %+0.3f dB | quintile %+0.3f dB | ratio %.2f | within 2x: %s | same sign: %s | share %.2f"
          % (tgt, em, q, ratio, crit[tgt]["amplitude_within_2x"], crit[tgt]["same_sign"], crit[tgt]["share"]))
stable = (sens["mask_ke0_0"]["targets"]["delta"]["ratio"], sens["mask_ke0_0.26"]["targets"]["delta"]["ratio"])
crit["mask_stability"] = dict(share_lag_out=stable[0], share_lag_in=stable[1],
                              change=abs(stable[1] - stable[0]))
print("  mask stability: delta share %.2f -> %.2f (change %.2f)" % (stable[0], stable[1], abs(stable[1] - stable[0])))

supported = all(crit[t]["amplitude_within_2x"] and crit[t]["same_sign"] for t in ("delta", "alpha", "exponent"))
print("\nVERDICT: propofol positive control %s" % ("SUPPORTED" if supported else "NOT SUPPORTED"))

json.dump(dict(synthetic=syn, synthetic_thin=thin, propofol=crit, verdict="supported" if supported else "not supported",
               detection_floor=min([r["true_share"] for r in syn if r["detection_rate"]], default=None)),
          open(ROOT / "results" / "positive_control.json", "w"), indent=1)
