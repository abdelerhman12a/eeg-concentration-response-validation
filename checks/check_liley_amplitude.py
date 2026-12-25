"""Check 1: can the published Liley column produce the observed delta swing, and does its 1/f move the right way?"""
import json, pathlib
R = pathlib.Path(__file__).resolve().parent.parent / "results"
g = json.load(open(R / "gate1.json")); s = json.load(open(R / "slope_gate.json"))
print("Liley amplitude gate (135 held-out propofol cases, within-case delta swing in maintenance)")
print("  observed   %.2f dB" % g["obs_median"])
print("  model      %.3f dB (no amplitude rescaling)" % g["model_median"])
print("  shortfall  %.1fx (IQR %.1f-%.1f)" % (g["ratio_median"], g["ratio_q25"], g["ratio_q75"]))
print("Liley 1/f gate")
print("  model exponent swing %.3f (IQR %.3f-%.3f)" % (s["model_swing"]["median"], s["model_swing"]["q1"], s["model_swing"]["q3"]))
print("  observed exponent swing %.3f" % s["observed_swing"])
print("  shortfall %.1fx (IQR %.1f-%.1f)" % (s["shortfall"]["median"], s["shortfall"]["q1"], s["shortfall"]["q3"]))
print("  direction: model exponent falls as gain rises; observed rises with Ce (r = +0.578, negative in 3% of cases)")
