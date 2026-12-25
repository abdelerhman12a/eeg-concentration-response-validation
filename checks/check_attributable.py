"""Check 4: how much of the raw within-maintenance swing follows concentration?"""
import json, pathlib
R = pathlib.Path(__file__).resolve().parent.parent / "results"
d = json.load(open(R / "attributable.json"))["stable"]
a = json.load(open(R / "alpha_swing.json"))
print("Attributable share, 130-135 held-out propofol cases (median across cases)")
for k, lbl in (("delta", "delta"), ("exp", "exponent")):
    print("  %-9s raw %+0.2f  Emax %+0.2f  quintile %+0.2f  ->  share %.2f / %.2f"
          % (lbl, d[k + "_raw"]["median"], d[k + "_emax"]["median"], d[k + "_q"]["median"],
             d[k + "_emax"]["median"] / d[k + "_raw"]["median"], d[k + "_q"]["median"] / d[k + "_raw"]["median"]))
print("  alpha     raw %+0.2f  Emax %+0.2f  quintile %+0.2f  ->  share %.2f / %.2f"
      % (a["alpha_raw"]["median"], a["alpha_emax"]["median"], a["alpha_q"]["median"],
         a["alpha_emax"]["median"] / a["alpha_raw"]["median"], a["alpha_q"]["median"] / a["alpha_raw"]["median"]))
print("  concentration window: Ce p5 %.2f to p95 %.2f ug/mL" % (d["ce_p5"]["median"], d["ce_p95"]["median"]))
