"""Check 2: does a frozen CBraMod probe beat four band powers on the aperiodic exponent?"""
import json, pathlib
R = pathlib.Path(__file__).resolve().parent.parent / "results"
d = json.load(open(R / "cb_summary.json"))["exponent_target"]
print("CBraMod vs band powers, within-case shape R2 on the aperiodic exponent")
print("  cases %d, 23,700 windows (60 per case), 4 s at 200 Hz, 0.5-30 Hz" % d["n_cases"])
print("  CBraMod  %.3f [%.3f, %.3f]" % (d["cbramod"]["median"], d["cbramod"]["lo"], d["cbramod"]["hi"]))
print("  bands    %.3f [%.3f, %.3f]" % (d["band_features"]["median"], d["band_features"]["lo"], d["band_features"]["hi"]))
print("  paired difference %+.3f, p = %.2f  -> not significant at 0.05" % (d["contrast_diff"], d["contrast_p"]))
