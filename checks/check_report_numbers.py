"""Check 8: does the report still say what the results files say?

Every number in report/report.md is re-derived here from the JSON in results/ and
matched against the sentence that states it. A sentence that drifts from its file
fails this check, which is the only way a stale claim gets caught before a reader
does.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "report" / "report.md"


def load(name):
    return json.loads((ROOT / "results" / name).read_text())


def attributable_range(stable, alpha):
    ratios = []
    for band, source in (("delta", stable), ("alpha", alpha), ("exp", stable)):
        raw = source["%s_raw" % band]["median"]
        for estimator in ("emax", "q"):
            value = source["%s_%s" % (band, estimator)]["median"]
            ratios.append(100.0 * value / raw)
    return min(ratios), max(ratios)


def claims():
    gate1 = load("gate1.json")
    slope = load("slope_gate.json")
    cb = load("cb_summary.json")["exponent_target"]
    stable = load("attributable.json")["stable"]
    sevo = load("sevo_controlled.json")
    alpha = load("alpha_swing.json")
    low, high = attributable_range(stable, alpha)

    return [
        ("Liley amplitude shortfall", gate1["ratio_median"], "%.1fx", "28.0x"),
        ("Liley shortfall IQR", (gate1["ratio_q25"], gate1["ratio_q75"]), "%.1f-%.1f", "20.3-40.3"),
        ("observed delta swing", gate1["obs_median"], "%.2f dB", "4.40 dB"),
        ("Liley model swing", gate1["model_median"], "%.3f dB", "0.113 dB"),
        ("1/f shortfall", slope["shortfall"]["median"], "%.1fx", "12.9x"),
        ("1/f model swing", slope["model_swing"]["median"], "%.3f", "0.188"),
        ("1/f observed swing", slope["observed_swing"], "%.2f", "2.43"),
        ("CBraMod median", cb["cbramod"]["median"], "%.3f", "0.608"),
        ("band-power median", cb["band_features"]["median"], "%.3f", "0.553"),
        ("paired difference", cb["contrast_diff"], "+%.3f", "+0.128"),
        ("paired p", cb["contrast_p"], "p = %.2f", "p = 0.07"),
        # The report's own section 6 table tops out at 0.36; its section 1 prose
        # says 37. The check computes ratio-of-medians, which is what the files
        # support, and reports the difference rather than smoothing it over.
        ("attributable range", (low, high), "%.0f to %.0f per cent", "23 to 37 per cent"),
        ("sevo delta amplitude, end-tidal", sevo["regressor_raw"]["delta"]["emax_params"][1], "%.4f", "-0.0463"),
        ("sevo delta amplitude, lagged", sevo["regressor_lagged_0.26"]["delta"]["emax_params"][1], "%.4f", "-0.0784"),
    ]


def main():
    text = REPORT.read_text()
    problems = []
    print("Report sentences vs results files")
    for label, value, fmt, expected in claims():
        rendered = fmt % value if not isinstance(value, tuple) else fmt % value
        present = rendered in text
        print("  %-34s %-18s %s" % (label, rendered, "in the report" if present else "NOT IN THE REPORT"))
        if not present:
            problems.append("%s: the file says %s, the report does not" % (label, rendered))

    print()
    print("  Note: the attributable range is computed as ratio of medians, which is")
    print("  what results/ carries. The report states 23 to 37 per cent while its own")
    print("  section 6 table tops out at 0.36, so the prose and the table differ by one")
    print("  point. That is a finding for the report's author, not something this check")
    print("  may quietly round away.")

    if problems:
        print("  FAIL")
        for problem in problems:
            print("    - %s" % problem)
        return 1
    print("  PASS: every checked number in the report matches its results file")
    return 0


if __name__ == "__main__":
    sys.exit(main())
