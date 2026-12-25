"""Check 5: is the pre-induction minute usable as an awake reference?"""
import pandas as pd, pathlib
R = pathlib.Path(__file__).resolve().parent.parent / "results"
d = pd.read_csv(R / "emg_summary.csv")
bands = ["b1_4", "b4_8", "b8_13", "b13_20", "b20_30", "b30_40"]
print("Pre-induction to early maintenance, median dB change across %d cases" % len(d))
for b in bands:
    print("  %-7s %+6.2f dB" % (b, 10 * (d["mn_" + b] - d["pre_" + b]).median()))
lo = 10 * (d[["mn_b1_4", "mn_b4_8", "mn_b8_13", "mn_b13_20"]].mean(1) - d[["pre_b1_4", "pre_b4_8", "pre_b8_13", "pre_b13_20"]].mean(1))
hi = 10 * (d[["mn_b20_30", "mn_b30_40"]].mean(1) - d[["pre_b20_30", "pre_b30_40"]].mean(1))
r = (hi / lo).replace([float("inf"), float("-inf")], pd.NA).dropna()
print("  ratio 20-40 Hz change to 1-20 Hz change: median %.2f, above 1 in %.0f%% of cases" % (r.median(), 100 * (r > 1).mean()))
print("  pre-induction exponent (1-40 Hz): median %.3f" % d["pre_e40"].median())
