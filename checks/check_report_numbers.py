"""Check 8: does the report still say what the results files say, in the sentence
that says it?

Every number the report states is re-derived here from the JSON in results/ and
then looked for *inside the sentence that makes the claim*, not anywhere in the
document. Presence alone is too weak: with a plain search, swapping 0.608 and
0.553 still passes, because both numbers are still in the text. Binding each
number to the sentence that asserts it is what makes the check able to fail.

    python3 checks/check_report_numbers.py [--report PATH]
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WINDOW = 90  # characters after the anchor in which the number must appear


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
    alpha = load("alpha_swing.json")
    sevo = load("sevo_controlled.json")
    low, high = attributable_range(stable, alpha)

    return [
        ("Liley amplitude shortfall", gate1["ratio_median"], "%.1fx", "28.0x", "Shortfall **"),
        ("Liley shortfall IQR", (gate1["ratio_q25"], gate1["ratio_q75"]), "%.1f-%.1f", "20.3-40.3", "28.0x** (IQR "),
        ("observed delta swing", gate1["obs_median"], "%.2f dB", "4.40 dB", "observed **"),
        ("Liley model swing", gate1["model_median"], "%.3f dB", "0.113 dB", "equations: **"),
        ("1/f shortfall", slope["shortfall"]["median"], "%.1fx", "12.9x", "shortfall"),
        ("1/f model swing", slope["model_swing"]["median"], "%.3f", "0.188", "units, model "),
        ("1/f observed swing", slope["observed_swing"], "%.2f", "2.43", "observed swing "),
        ("CBraMod median", cb["cbramod"]["median"], "%.3f", "0.608", "| CBraMod frozen probe |"),
        ("band-power median", cb["band_features"]["median"], "%.3f", "0.553", "| Four band powers, same probe |"),
        ("paired difference", cb["contrast_diff"], "+%.3f", "+0.128", "| Paired difference (per-case, paired) |"),
        ("paired p", cb["contrast_p"], "p = %.2f", "p = 0.07", "| Paired difference (per-case, paired) |"),
        ("attributable range", (low, high), "%.0f to %.0f per cent", "23 to 37 per cent", "follows drug concentration: **"),
        ("sevo delta amplitude, end-tidal", sevo["regressor_raw"]["delta"]["emax_params"][1], "%.4f", "-0.0463", "| delta | amplitude (dB) |"),
        ("sevo delta amplitude, lagged", sevo["regressor_lagged_0.26"]["delta"]["emax_params"][1], "%.4f", "-0.0784", "| delta | amplitude (dB) |"),
    ]


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", default=str(ROOT / "report" / "report.md"))
    args = parser.parse_args(argv)

    text = Path(args.report).read_text()
    problems = []
    print("Report sentences vs results files (each number bound to its own sentence)")
    for label, value, fmt, expected, anchor in claims():
        rendered = fmt % value if not isinstance(value, tuple) else fmt % value
        start = text.find(anchor)
        if start < 0:
            print("  %-34s %-18s ANCHOR NOT FOUND: %r" % (label, rendered, anchor))
            problems.append("%s: the sentence that should carry %s is not in the report" % (label, rendered))
            continue
        window = text[start:start + len(anchor) + WINDOW]
        bound = rendered in window
        print("  %-34s %-18s %s" % (label, rendered, "bound to its sentence" if bound else "NOT in that sentence"))
        if not bound:
            problems.append("%s: expected %s near %r" % (label, rendered, anchor))

    print()
    print("  Note: the attributable range is computed as ratio of medians, which is what")
    print("  results/ carries. The report states 23 to 37 per cent while its own section 6")
    print("  table tops out at 0.36, so the prose and the table differ by one point. That is")
    print("  a finding for the report's author, not something this check may round away.")

    if problems:
        print("  FAIL")
        for problem in problems:
            print("    - %s" % problem)
        return 1
    print("  PASS: every checked number appears in the sentence that claims it")
    return 0


if __name__ == "__main__":
    sys.exit(main())
