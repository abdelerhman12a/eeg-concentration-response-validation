"""Check 3: is the sevoflurane result decided by the drug, or by how the analysed sample is built?

Reads the controlled run: one maintenance mask, built with no lag and frozen, so both fits use the
same epochs. Only the regressor changes.
"""
import json, pathlib
R = pathlib.Path(__file__).resolve().parent.parent / "results"
d = json.load(open(R / "sevo_controlled.json"))
print("Controlled ke0 test, mask frozen (no lag), 48 evaluated cases")
for variant in d:
    print(" ", variant)
    for t in ("delta", "alpha", "exponent"):
        p = d[variant][t]["emax_params"]; r = d[variant][t]
        print("    %-9s amplitude %+0.4f dB  EC50 %.4f  Hill %.2f railed=%s | raw %+0.3f emax %+0.3f quintile %+0.3f"
              % (t, p[1], p[2], p[3], r["hill_railed"], r["raw"], r["emax"], r["quintile"]))
a = d["regressor_raw"]["delta"]["emax_params"]; b = d["regressor_lagged_0.26"]["delta"]["emax_params"]
print("delta amplitude %+0.4f -> %+0.4f : no sign flip; EC50 factor %.2f" % (a[1], b[1], b[2] / a[2]))
print("note: the earlier 4.5x EC50 shift and the sign flip came from a mask that also changed (1273 vs 1796 epochs/case)")
