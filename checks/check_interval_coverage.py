#!/usr/bin/env python3
"""Print what the interval gates actually cover, case count by case count.

The gates build a resampling interval and call it 95%. This measures whether it is. The truth is
the margin measured on a 60-case cohort at seed 999; each row re-draws 30 cohorts of that size
and counts how often the interval contains it. Run with the audit package importable:

    python3 checks/check_interval_coverage.py
"""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "audit"))

import numpy as np  # noqa: E402

from cnseeg_audit import gates, models, synthetic  # noqa: E402
from cnseeg_audit.metrics import artifact_mask, maintenance_mask  # noqa: E402


def margins(cases, model, cfg):
    values = []
    for case in cases:
        mask = maintenance_mask(case["ce"], cfg["maintenance_threshold"]) & artifact_mask(
            case["observed"], cfg["artifact_k"])
        ce = case["ce"][mask]
        if ce.size < cfg["min_epochs"]:
            continue
        index = np.flatnonzero(mask)
        predicted = model.predict(ce, case_id=case["case_id"], index=index)
        own = gates._explained_by(ce, predicted)
        by_time = gates._explained_by(index.astype(float), predicted)
        if np.isfinite(own) and np.isfinite(by_time):
            values.append(own - by_time)
    return values


def main():
    cfg = dict(gates.DEFAULTS)
    model = models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0)
    truth = float(np.median(margins(
        synthetic.generate_benchmark(seed=999, n_cases=60, epochs=400)[synthetic.ARMS[0]],
        model, cfg)))
    print("margin on a 60-case cohort: %.5f" % truth)
    print("scope of the measurement: %s" % gates.COVERAGE_SCOPE)
    print("cases  covered  95% interval    flag")
    for n in sorted(gates.INTERVAL_COVERAGE):
        hit = 0
        trials = 30
        for seed in range(trials):
            cases = synthetic.generate_benchmark(
                seed=1000 + seed, n_cases=n, epochs=400)[synthetic.ARMS[0]]
            low, high = gates._bootstrap_bounds(margins(cases, model, cfg))
            if np.isfinite(low) and low <= truth <= high:
                hit += 1
        row = gates.coverage_row(n)
        print("%5d  %6.0f%%  %4.0f-%3.0f%%      %s"
              % (n, 100 * hit / trials, 100 * row["low"], 100 * row["high"],
                 "UNDER-COVERED" if row["under_covered"] else ""))


if __name__ == "__main__":
    main()
