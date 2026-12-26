"""The gates. Each one answers a question a device-company reviewer asks.

Every gate returns a dict with at least: id, question, status
(pass / fail / indeterminate), the numbers it measured, and the threshold it
was compared against. No gate writes prose about what it did not measure.
"""
from __future__ import annotations

import numpy as np

from .models import NullModel
from .synthetic import arm_reference
from .metrics import artifact_mask, attributable_share, lag, maintenance_mask, signed_change, swing

DEFAULTS = {
    "maintenance_threshold": 0.002,
    "min_epochs": 20,
    "artifact_k": 4.0,
    "ratio_band": (0.5, 2.0),
    "share_tolerance": 0.15,
    "null_margin": 0.10,
    "mask_share_tolerance": 0.20,
    "lag_separation_margin": 0.0,
    "share_time_margin": 0.0,
    "share_time_margin_epsilon": 0.002,
    "lag_epochs": 3,
    "lag_share_fraction": 0.5,
}

GATE_IDS = (
    "amplitude_sign",
    "attributable_share",
    "mask_sensitivity",
    "lag_sensitivity",
    "positive_control",
    "awake_baseline",
)


def _rows(cases, model, cfg, threshold=None, k=None):
    threshold = cfg["maintenance_threshold"] if threshold is None else threshold
    k = cfg["artifact_k"] if k is None else k
    rows = []
    for case in cases:
        mask = maintenance_mask(case["ce"], threshold) & artifact_mask(case["observed"], k)
        ce, y = case["ce"][mask], case["observed"][mask]
        if ce.size < cfg["min_epochs"]:
            continue
        pred = model.predict(ce, case_id=case["case_id"], index=np.flatnonzero(mask))
        obs = swing(y)
        obs_change = signed_change(y, ce)
        pred_change = signed_change(pred, ce)
        rows.append({
            "case_id": case["case_id"],
            "epochs": int(ce.size),
            "observed_swing": obs,
            "predicted_swing": swing(pred),
            "observed_change": obs_change,
            "predicted_change": pred_change,
            "ratio": (pred_change / obs_change) if abs(obs_change) > 1e-9 else float("nan"),
            "share": attributable_share(ce, y),
            "true_share": case.get("true_share"),
        })
    return rows


def _median(rows, key):
    vals = [r[key] for r in rows if np.isfinite(r[key])]
    return float(np.median(vals)) if vals else float("nan")


def gate_amplitude_sign(rows, cfg):
    ratio = _median(rows, "ratio")
    same_sign = sum(
        1 for r in rows
        if np.isfinite(r["ratio"]) and np.sign(r["predicted_change"]) == np.sign(r["observed_change"])
    )
    frac_same_sign = same_sign / len(rows) if rows else 0.0
    lo, hi = cfg["ratio_band"]
    status = "pass" if (np.isfinite(ratio) and lo <= ratio <= hi and frac_same_sign >= 0.8) else "fail"
    if not rows:
        status = "indeterminate"
    return {
        "id": "amplitude_sign",
        "question": "Can the model produce the observed swing, in the observed direction, at its own parameters?",
        "status": status,
        "metrics": {
            "median_ratio": ratio,
            "fraction_same_sign": frac_same_sign,
            "cases": len(rows),
            "median_observed_swing": _median(rows, "observed_swing"),
            "median_predicted_swing": _median(rows, "predicted_swing"),
            "median_observed_change": _median(rows, "observed_change"),
            "median_predicted_change": _median(rows, "predicted_change"),
        },
        "threshold": {"ratio_band": [lo, hi], "min_same_sign": 0.8},
    }


# Measured, not assumed: how many of 30 synthetic cohorts at each case count produced a
# resampling interval that contained the margin measured on a 60-case cohort. Counts, not
# percentages, because a percentage on 30 cohorts carries its own uncertainty and the gate
# prints that interval rather than a bare number.
COVERAGE_TRIALS = 30
INTERVAL_COVERAGE = {2: 16, 3: 24, 4: 29, 5: 29, 6: 27, 8: 25, 12: 26, 20: 27}
NOMINAL_COVERAGE = 0.95
COVERAGE_SCOPE = ("one synthetic generator with clean Emax arms; a stressed generator "
                  "(skewed noise, mixed subjects) is not covered by this measurement")


def wilson_interval(hits, trials, z=1.959963985):
    """A 95% interval for a proportion measured on a finite number of cohorts."""
    if trials <= 0:
        return (float("nan"), float("nan"))
    p = hits / trials
    denom = 1 + z * z / trials
    centre = (p + z * z / (2 * trials)) / denom
    half = z * ((p * (1 - p) / trials + z * z / (4 * trials * trials)) ** 0.5) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def coverage_row(units):
    """What the interval covered at this many units, with the uncertainty of that number."""
    if units not in INTERVAL_COVERAGE:
        return None
    hits = INTERVAL_COVERAGE[units]
    low, high = wilson_interval(hits, COVERAGE_TRIALS)
    return {"units": units, "hits": hits, "trials": COVERAGE_TRIALS,
            "share": hits / COVERAGE_TRIALS, "low": low, "high": high,
            # The data can only say the interval misses its nominal level when even the upper
            # end of the coverage interval is below it.
            "under_covered": bool(high < NOMINAL_COVERAGE)}


def grouping_note(cases):
    """Who the interval's units are, when the table says.

    A customer can split one subject's epochs across several case IDs. Each ID is then a case
    to the gates, the interval narrows, and the coverage sentence quotes a case count that is
    not a count of people. When the table carries a subject column the gates resample subjects
    instead, and this says so.
    """
    ids = [c.get("case_id") for c in cases]
    subjects = [c.get("subject_id") for c in cases]
    named = [s for s in subjects if s]
    if not named:
        return None
    if len(named) < len(ids):
        return ("%d case ID(s) where %d carry a subject and %d do not; the grouping is "
                "customer-declared" % (len(ids), len(named), len(ids) - len(named)))
    distinct = sorted(set(named))
    if len(distinct) < len(ids):
        return ("%d case ID(s) across %d subject(s); resampling is by subject, so the interval "
                "is drawn over the %d subjects, not the %d case IDs"
                % (len(ids), len(distinct), len(distinct), len(ids)))
    return "%d case ID(s) across %d subject(s)" % (len(ids), len(distinct))


def interval_note(case_count, units=None):
    """What the interval actually covers at this many independent units, with the uncertainty
    of that measurement and a flag when the data say it falls short of the nominal level."""
    count = case_count if units is None else units
    row = coverage_row(count)
    if row is None:
        return ("a resampling interval over %d case(s); coverage at this case count was not "
                "measured" % count)
    text = ("a resampling interval over %d case(s); measured coverage at this case count is "
            "%.0f%% (95%% interval %.0f-%.0f%% from %d cohorts), not the nominal 95%%"
            % (count, 100 * row["share"], 100 * row["low"], 100 * row["high"], row["trials"]))
    if row["under_covered"]:
        text += ("; UNDER-COVERED: even the top of that interval is below 95%%, and the "
                 "measurement covers %s" % COVERAGE_SCOPE)
    return text


def _validated(units):
    """Whether the interval at this unit count is one the measurement supports."""
    row = coverage_row(units)
    return bool(row is not None and not row["under_covered"])


def interval_claim(units):
    """What this interval may honestly be called at this many units.

    No cutoff: the claim reads the coverage row for its own unit count, because coverage is not
    monotone in the number of units (eight units measured worse than five) and a single
    threshold would label a row "supported" while that row is stamped under-covered. The claim
    also never says "supported": the measurement says what it can, and what it cannot say is
    anything about the customer's own data.
    """
    row = coverage_row(units)
    if row is None:
        return ("the interval over %d unit(s) is a spread, not a validated 95%% interval: "
                "coverage was not measured at that count" % units)
    measured = ("measured coverage %.0f%% (95%% interval %.0f-%.0f%% from %d cohorts) on "
                "synthetic cohorts of this size, not on your data"
                % (100 * row["share"], 100 * row["low"], 100 * row["high"], row["trials"]))
    if row["under_covered"]:
        return ("the interval over %d unit(s) is a spread, not a validated 95%% interval: %s, "
                "and the measurement falls short of 95%% at this count; do not use it as a "
                "release check" % (units, measured))
    return ("the interval over %d unit(s) was not shown to fall short of 95%%: %s; that is not "
            "evidence of 95%% coverage, and the interval is a spread rather than a validated "
            "release check" % (units, measured))


def _bootstrap_bounds(values, draws=2000, alpha=0.05, seed=0, units=None):
    """A deterministic interval for the median, from the cases the run actually has.

    A comparison that decides a verdict on a margin should say how sure it is of that
    margin. Resampling the cases is the cheapest honest version: it says what the median
    would look like if this cohort were drawn again from the same population.
    """
    values = np.asarray([v for v in values if np.isfinite(v)], dtype=float)
    if values.size == 0:
        return (float("nan"), float("nan"))
    if values.size < 2:
        # One case resampled is the same case every time: an interval built from it has
        # zero width and would read as certainty, which is the opposite of what it is.
        return (float("nan"), float("nan"))
    rng = np.random.default_rng(seed)
    if units is not None:
        # Resample whole subjects: drawing two case IDs of one person as if they were two
        # people is what makes a split subject look like a bigger cohort.
        clusters = {}
        for value, unit in zip(values, units):
            clusters.setdefault(unit, []).append(value)
        keys = list(clusters)
        if len(keys) < values.size:
            picked = rng.integers(0, len(keys), size=(draws, len(keys)))
            medians = np.array([np.median([v for k in row for v in clusters[keys[k]]])
                                for row in picked])
            return (float(np.quantile(medians, alpha / 2)),
                    float(np.quantile(medians, 1 - alpha / 2)))
    medians = np.median(rng.choice(values, size=(draws, values.size), replace=True), axis=1)
    return (float(np.quantile(medians, alpha / 2)), float(np.quantile(medians, 1 - alpha / 2)))


def _explained_by(x, y):
    """How much of y a straight line in x explains: the R^2 of that fit."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    if x.size < 2 or np.allclose(x, x[0]):
        return float("nan")
    design = np.vstack([x, np.ones_like(x)]).T
    coefficients, *_ = np.linalg.lstsq(design, y, rcond=None)
    residual = float(np.sum((y - design @ coefficients) ** 2))
    total = float(np.sum((y - y.mean()) ** 2))
    return 1.0 - residual / total if total > 0 else float("nan")


def gate_attributable_share(rows, cfg, cases=None, model=None):
    share = _median(rows, "share")
    attributable_change = share * _median(rows, "observed_change") if np.isfinite(share) else float("nan")
    pred = _median(rows, "predicted_change")
    ratio = (pred / attributable_change) if np.isfinite(attributable_change) and abs(attributable_change) > 1e-9 else float("nan")
    lo, hi = cfg["ratio_band"]
    status = "pass" if (np.isfinite(ratio) and lo <= ratio <= hi) else "fail"
    if not rows:
        status = "indeterminate"

    # A swing of the right size is not the same thing as a swing that follows
    # concentration. On a ramp, elapsed time and concentration rise together, so a model
    # that follows the clock can land inside the band the whole way. The gate therefore
    # also asks which of the two explains the model's own predictions better.
    margin = float("nan")
    margins = []
    units = []
    if cases and model is not None:
        for case in cases:
            mask = maintenance_mask(case["ce"], cfg["maintenance_threshold"]) & artifact_mask(
                case["observed"], cfg["artifact_k"])
            ce = case["ce"][mask]
            if ce.size < cfg["min_epochs"]:
                continue
            index = np.flatnonzero(mask)
            predicted = model.predict(ce, case_id=case["case_id"], index=index)
            explained_by_ce = _explained_by(ce, predicted)
            explained_by_time = _explained_by(index.astype(float), predicted)
            if np.isfinite(explained_by_ce) and np.isfinite(explained_by_time):
                margins.append(explained_by_ce - explained_by_time)
                units.append(case.get("subject_id") or case["case_id"])
        margin = float(np.median(margins)) if margins else float("nan")
    share_low, share_high = _bootstrap_bounds(
        margins, units=units if len(set(units)) < len(units) else None)
    estimable = bool(np.isfinite(share_low) and np.isfinite(share_high))
    follows_time = bool(estimable and share_high <= cfg["share_time_margin"])
    indistinguishable = bool(estimable
                             and share_low <= cfg["share_time_margin"] < share_high)
    reason = None
    if follows_time:
        status = "fail"
        reason = ("elapsed time explains the model's predictions at least as well as "
                  "concentration does")
    elif indistinguishable and status == "pass":
        status = "indeterminate"
        reason = ("this data cannot separate a model that follows concentration from one that "
                  "follows the clock: the two explain the predictions equally well")
    if not estimable:
        status = "indeterminate"
        reason = ("%d case(s) cannot give an interval for this comparison; the margin is "
                  "reported for the cases there are" % len(margins))
    elif status == "pass" and not _validated(len(set(units)) or len(margins)):
        # The pass rests on the lower bound of an interval the coverage measurement does not
        # support calling a 95% interval at this unit count. A verdict is not more trustworthy
        # than the bound it stands on, so it is withheld rather than reported as a pass.
        status = "indeterminate"
        reason = ("the pass rests on an interval that is not validated at %d unit(s); %s"
                  % (len(set(units)) or len(margins),
                     interval_claim(len(set(units)) or len(margins))))
    return {
        "id": "attributable_share",
        "question": "How much of the raw swing follows concentration, and is the model scored against that part?",
        "status": status,
        "metrics": {
            "median_share_of_raw": share,
            "attributable_change": attributable_change,
            "median_predicted_change": pred,
            "ratio_to_attributable": ratio,
            "concentration_over_time_explained": margin,
            "margin_low": share_low, "margin_high": share_high,
            "interval_note": interval_note(len(margins), units=len(set(units)) or None),
            "interval_claim": interval_claim(len(set(units)) or len(margins)),
            "interval_validated": _validated(len(set(units)) or len(margins)),
            "decision_rests_on_interval": status in ("pass", "fail"),
            "grouping": grouping_note(cases),
        },
        "threshold": {"ratio_band": [lo, hi],
                      "min_concentration_over_time": cfg["share_time_margin"]},
        "reason": reason,
    }


def gate_mask_sensitivity(cases, model, cfg):
    """Does a preprocessing choice move the answer more than the effect?"""
    base = _rows(cases, model, cfg)
    tight = _rows(cases, model, cfg, threshold=cfg["maintenance_threshold"] * 0.5)
    strict = _rows(cases, model, cfg, k=cfg["artifact_k"] / 1.5)
    base_share = _median(base, "share")
    tight_share = _median(tight, "share")
    strict_share = _median(strict, "share")
    epochs_base = float(np.median([r["epochs"] for r in base])) if base else float("nan")
    epochs_tight = float(np.median([r["epochs"] for r in tight])) if tight else float("nan")
    attrition = 1.0 - (epochs_tight / epochs_base) if epochs_base else float("nan")
    changes = [abs(v - base_share) for v in (tight_share, strict_share)
               if np.isfinite(v) and np.isfinite(base_share)]
    worst = max(changes) if changes else float("nan")
    status = "pass" if (np.isfinite(worst) and worst <= cfg["mask_share_tolerance"]) else "fail"
    if not base:
        status = "indeterminate"
    return {
        "id": "mask_sensitivity",
        "question": "Does a preprocessing choice that changes the sample change the answer more than the effect being measured?",
        "status": status,
        "metrics": {
            "share_base": base_share,
            "share_stricter_threshold": tight_share,
            "share_stricter_artifact_rule": strict_share,
            "worst_share_change": worst,
            "epoch_attrition": attrition,
            "median_epochs_base": epochs_base if np.isfinite(epochs_base) else None,
            "median_epochs_stricter": epochs_tight if np.isfinite(epochs_tight) else None,
        },
        "threshold": {"max_share_change": cfg["mask_share_tolerance"]},
    }


def gate_lag_sensitivity(cases, model, cfg):
    """Does a pharmacokinetic lag borrowed from another agent survive?"""
    base = _rows(cases, model, cfg)
    lagged = []
    for case in cases:
        mask = maintenance_mask(case["ce"], cfg["maintenance_threshold"]) & artifact_mask(case["observed"], cfg["artifact_k"])
        ce, y = case["ce"][mask], case["observed"][mask]
        if ce.size < cfg["min_epochs"]:
            continue
        lagged.append(attributable_share(lag(ce, cfg["lag_epochs"]), y))
    # A share that survives a lag says the answer is robust to a borrowed lag. It does not
    # say the model follows concentration: a model that tracks a lagged concentration
    # tracks something highly correlated with the real one, and on a slow ramp the share
    # survives either way. So the gate also asks which of the two the model follows.
    margins = []
    units = []
    for case in cases:
        mask = maintenance_mask(case["ce"], cfg["maintenance_threshold"]) & artifact_mask(case["observed"], cfg["artifact_k"])
        ce = case["ce"][mask]
        if ce.size < cfg["min_epochs"]:
            continue
        pred = model.predict(ce, case_id=case["case_id"], index=np.flatnonzero(mask))
        with np.errstate(invalid="ignore"):
            own = float(np.corrcoef(pred, ce)[0, 1])
            borrowed = float(np.corrcoef(pred, lag(ce, cfg["lag_epochs"]))[0, 1])
        if np.isfinite(own) and np.isfinite(borrowed):
            margins.append(own - borrowed)
            units.append(case.get("subject_id") or case["case_id"])
    margin = float(np.median(margins)) if margins else float("nan")
    share_base = _median(base, "share")
    share_lag = float(np.median(lagged)) if lagged else float("nan")
    kept = (share_lag / share_base) if np.isfinite(share_lag) and abs(share_base) > 1e-9 else float("nan")
    status = "pass" if (np.isfinite(kept) and kept >= cfg["lag_share_fraction"]) else "fail"
    if not base or not lagged:
        status = "indeterminate"
    lag_low, lag_high = _bootstrap_bounds(
        margins, units=units if len(set(units)) < len(units) else None)
    estimable = bool(np.isfinite(lag_low) and np.isfinite(lag_high))
    follows_lag = bool(estimable and lag_high <= cfg["lag_separation_margin"])
    reason = ("the model's predictions follow a lagged concentration at least as closely as "
              "the observed one" if follows_lag else None)
    cannot_tell = bool(estimable and lag_low <= cfg["lag_separation_margin"] < lag_high)
    if follows_lag:
        # The model follows the lagged concentration at least as well as the observed one.
        status = "fail"
    elif cannot_tell and status == "pass":
        status = "indeterminate"
        reason = ("the cases do not agree on whether the model follows concentration or a "
                  "lagged version of it")
    if not estimable:
        status = "indeterminate"
        reason = ("%d case(s) cannot give an interval for this comparison; the margin is "
                  "reported for the cases there are" % len(margins))
    elif status == "pass" and not _validated(len(set(units)) or len(margins)):
        status = "indeterminate"
        reason = ("the pass rests on an interval that is not validated at %d unit(s); %s"
                  % (len(set(units)) or len(margins),
                     interval_claim(len(set(units)) or len(margins))))
    return {
        "id": "lag_sensitivity",
        "question": "Does a pharmacokinetic lag borrowed from another agent survive as a regressor?",
        "status": status,
        "metrics": {"share_unlagged": share_base, "share_lagged": share_lag,
                    "share_retained": kept, "lag_epochs": cfg["lag_epochs"],
                    "tracks_observed_over_lagged": margin,
                    "margin_low": lag_low, "margin_high": lag_high,
                    "interval_note": interval_note(len(margins), units=len(set(units)) or None),
                    "interval_claim": interval_claim(len(set(units)) or len(margins)),
                    "interval_validated": _validated(len(set(units)) or len(margins)),
                    "decision_rests_on_interval": status in ("pass", "fail"),
                    "grouping": grouping_note(cases)},
        "threshold": {"min_share_retained": cfg["lag_share_fraction"],
                      "min_margin_over_lagged": cfg["lag_separation_margin"]},
        "reason": reason,
    }


def gate_positive_control(benchmark, cfg):
    """Calibrate the estimator on arms whose drug share is known.

    The share is measured from the observed signal, so this gate does not depend
    on the model under audit: it asks whether the harness itself recovers a known
    share and refuses an arm that carries none. Its null arm sets the detection
    floor for the run.
    """
    arms = {}
    for share, cases in sorted(benchmark.items()):
        rows = _rows(cases, NullModel(), cfg)
        arms[str(share)] = {
            "recovered_share": _median(rows, "share"),
            "reference_share": arm_reference(cases),
            "design_share": float(share),
            "cases": len(rows),
        }
    floor = arms.get("0.0", {}).get("recovered_share", float("nan"))
    margin = cfg["null_margin"]
    for share, arm in arms.items():
        recovered = arm["recovered_share"]
        arm["detected"] = bool(np.isfinite(recovered) and np.isfinite(floor) and recovered > floor + margin)
        if float(share) > 0:
            arm["error"] = recovered - arm["reference_share"]
    positives = [(float(s), a) for s, a in arms.items() if float(s) > 0]
    detected = [s for s, a in positives if a["detected"]]
    errors = [abs(a["error"]) for _, a in positives if np.isfinite(a.get("error", float("nan")))]
    worst_error = max(errors) if errors else float("nan")
    null_refused = not arms.get("0.0", {}).get("detected", True)
    status = "pass" if (null_refused and detected and np.isfinite(worst_error)
                        and worst_error <= cfg["share_tolerance"]) else "fail"
    thinnest = min([arm["cases"] for arm in arms.values()], default=0)
    reason = None
    if thinnest < 2:
        # One case per arm is not a calibration: the control cannot tell a recovered share
        # from one case's noise, so it must say so rather than report a verdict.
        status = "indeterminate"
        reason = ("the benchmark has %d case(s) in its thinnest arm, so the control cannot "
                  "separate a recovered share from one case's noise" % thinnest)
    return {
        "id": "positive_control",
        "reason": reason,
        "question": "Does the harness pass what it should pass and refuse a null?",
        "status": status,
        "metrics": {
            "arms": arms,
            "null_floor": floor,
            "detection_limit_share": min(detected) if detected else None,
            "worst_share_error": worst_error,
        },
        "threshold": {"share_tolerance": cfg["share_tolerance"], "null_margin": margin},
    }


def gate_awake_baseline(cases, cfg):
    rows = []
    for case in cases:
        mask = maintenance_mask(case["ce"], cfg["maintenance_threshold"])
        if int(mask.sum()) < cfg["min_epochs"]:
            continue
        rows.append({"maintenance_swing": swing(case["observed"][mask]), "awake_swing": swing(case["awake"])})
    if not rows:
        return {"id": "awake_baseline", "question": "Is a pre-induction window a usable awake reference?",
                "status": "indeterminate", "metrics": {}, "threshold": {}}
    m = float(np.median([r["maintenance_swing"] for r in rows]))
    a = float(np.median([r["awake_swing"] for r in rows]))
    status = "pass" if a < m else "fail"
    return {
        "id": "awake_baseline",
        "question": "Is a pre-induction window a usable awake reference?",
        "status": status,
        "metrics": {"maintenance_swing": m, "awake_swing": a, "ratio": (a / m) if m else float("nan"), "cases": len(rows)},
        "threshold": {"expect": "awake_swing < maintenance_swing"},
    }


def per_case(cases, model, cfg=None, benchmark=None):
    """Each gate's status for each case alone, so a pooled verdict cannot hide a split cohort."""
    out = {}
    for case in cases:
        case_bench = None
        if benchmark is not None:
            case_bench = {arm: [c for c in group if c.get("case_id") == case.get("case_id")]
                          for arm, group in benchmark.items()}
            case_bench = {arm: group for arm, group in case_bench.items() if group}
        result = run_all([case], model, benchmark=case_bench, cfg=cfg, synthetic_only=True,
                         with_per_case=False)
        for gate_id, gate in result["gates"].items():
            out.setdefault(gate_id, {})[case["case_id"]] = gate["status"]
    return out


def disagreements(per_case_map):
    """Gates where the cases did not agree, with the counts of each status."""
    split = {}
    for gate_id, by_case in (per_case_map or {}).items():
        counts = {}
        for status in by_case.values():
            counts[status] = counts.get(status, 0) + 1
        decided = {status for status in counts if status != "indeterminate"}
        if len(decided) > 1:
            split[gate_id] = counts
    return split


LOO_LIMIT = 12


def leave_one_out(cases, model, cfg=None, benchmark=None, limit=LOO_LIMIT):
    """Whether the verdict survives removing any single unit.

    The unit is a subject when the table names one, and a case otherwise: removing one case of a
    person leaves the rest of that person behind, so a verdict that rests entirely on them would
    be called stable. No resampling and no population claim - this rules out dependence on one
    unit in this table, which is not the same as stability, and the statement says so.
    """
    if len(cases) < 3:
        return {"assessed": False,
                "reason": "fewer than three cases: removing one leaves too little to judge"}
    if len(cases) > limit:
        return {"assessed": False,
                "reason": ("%d cases is more than this check will re-run (%d); the verdict was "
                           "not tested for dependence on a single case" % (len(cases), limit))}
    units = {}
    for case in cases:
        units.setdefault(case.get("subject_id") or case["case_id"], []).append(case)
    unit_kind = "subject" if any(c.get("subject_id") for c in cases) else "case"
    if len(units) < 3:
        return {"assessed": False,
                "reason": ("%d %s(s) in this table: removing one leaves too little to judge"
                           % (len(units), unit_kind))}
    base = run_all(cases, model, benchmark=benchmark, cfg=cfg, synthetic_only=True,
                   with_per_case=False, with_stability=False)
    flips, not_evaluated, moved = {}, {}, {}
    for name, held in units.items():
        held_ids = {c["case_id"] for c in held}
        rest = [c for c in cases if c["case_id"] not in held_ids]
        try:
            again = run_all(rest, model, benchmark=benchmark, cfg=cfg, synthetic_only=True,
                            with_per_case=False, with_stability=False)
        except Exception as exc:  # a removal that cannot be scored is not a flip
            not_evaluated[name] = "%s: %s" % (type(exc).__name__, exc)
            continue
        # A removal the harness could not score is neither stable nor flipped. A gate the
        # re-run did not answer at all is not a comparison, so it is not a clean removal.
        missing = sorted(set(base["gates"]) - set(again.get("gates") or {}))
        if missing:
            not_evaluated[name] = "the re-run did not score %s" % ", ".join(missing)
            continue
        base_margin = base["gates"]["attributable_share"]["metrics"].get(
            "concentration_over_time_explained")
        rest_margin = again["gates"]["attributable_share"]["metrics"].get(
            "concentration_over_time_explained")
        if isinstance(base_margin, (int, float)) and isinstance(rest_margin, (int, float)):
            moved[name] = abs(float(rest_margin) - float(base_margin))
        for gate_id, gate in again["gates"].items():
            before = base["gates"][gate_id]["status"]
            if gate["status"] != before:
                flips.setdefault(gate_id, []).append(
                    {"unit": name, "without_it": gate["status"], "with_it": before})
    scored = len(units) - len(not_evaluated)
    skipped = ""
    if not_evaluated:
        skipped = ("; %d of %d %ss could not be scored (%s) and are not counted as stable"
                   % (len(not_evaluated), len(units), unit_kind,
                      ", ".join("%s: %s" % (name, why)
                                for name, why in sorted(not_evaluated.items()))))
    if flips:
        parts = []
        for gate_id, found in flips.items():
            after = "/".join(sorted({f["without_it"] for f in found}))
            names = [f["unit"] for f in found]
            parts.append("%s turns %s if %d of %d %ss is removed (%s)"
                         % (gate_id, after, len(names), len(units), unit_kind,
                            ", ".join(names)))
        statement = ("this verdict depends on single %ss: " % unit_kind + "; ".join(parts)
                     + skipped)
    elif not_evaluated:
        # The strong sentence below is false here: one unit was never put back, so the
        # check cannot say the verdict survives removing any single one of them.
        statement = ("no gate changed its decision in the %d of %d %ss this check could score"
                     % (scored, len(units), unit_kind) + skipped +
                     "; the verdict is untested against those, and removing one of the scored "
                     "%ss rules out dependence on it alone, not stability in general"
                     % unit_kind)
    else:
        statement = ("every gate that decided anything decided the same way with any single %s "
                     "removed; that rules out dependence on one %s in this table, not stability "
                     "in general" % (unit_kind, unit_kind))
    order = [name for name, _ in sorted(moved.items(), key=lambda kv: -kv[1])]
    return {"assessed": True, "cases": len(cases), "units": len(units), "unit": unit_kind,
            "scored": scored, "not_evaluated": not_evaluated, "flips": flips,
            "statement": statement, "moved_most": order[:5]}


def joint_removal(cases, model, cfg=None, benchmark=None, stability=None, top=5):
    """Whether a gate needs two units removed at once to change.

    A single removal cannot see two units carrying a verdict together. This tests every pair
    among the units whose single removal moved the deciding margin most, which is bounded work,
    and says exactly that: a flip found here is a witness that the verdict needs those units
    together, and finding none is not evidence of robustness - the search is greedy and shallow.
    """
    if not stability or not stability.get("assessed"):
        return {"assessed": False, "reason": "the single-removal pass did not run"}
    candidates = stability.get("moved_most") or []
    if len(candidates) < 2:
        return {"assessed": False, "reason": "not enough units moved the margin to rank them"}
    by_unit = {}
    for case in cases:
        by_unit.setdefault(case.get("subject_id") or case["case_id"], []).append(case)
    base = run_all(cases, model, benchmark=benchmark, cfg=cfg, synthetic_only=True,
                   with_per_case=False, with_stability=False)
    tested, found, skipped = 0, [], []
    for i, first in enumerate(candidates):
        for second in candidates[i + 1:]:
            drop = {c["case_id"] for c in by_unit[first] + by_unit[second]}
            rest = [c for c in cases if c["case_id"] not in drop]
            if len(rest) < 2:
                continue
            try:
                again = run_all(rest, model, benchmark=benchmark, cfg=cfg, synthetic_only=True,
                                with_per_case=False, with_stability=False)
            except Exception as exc:
                # A pair the harness could not score was not searched, so it must not be
                # counted as one of the pairs that came back clean.
                skipped.append({"units": [first, second],
                                "why": "%s: %s" % (type(exc).__name__, exc)})
                continue
            if set(base["gates"]) - set(again.get("gates") or {}):
                skipped.append({"units": [first, second],
                                "why": "the re-run did not score every gate"})
                continue
            tested += 1
            for gate_id, gate in again["gates"].items():
                before = base["gates"][gate_id]["status"]
                if gate["status"] != before:
                    found.append({"units": [first, second], "gate": gate_id,
                                  "without_them": gate["status"], "with_them": before})
    tail = ""
    if skipped:
        tail = ("; %d candidate pair%s could not be scored (%s) and %s untested"
                % (len(skipped), "" if len(skipped) == 1 else "s",
                   ", ".join("%s+%s: %s" % (s["units"][0], s["units"][1], s["why"])
                             for s in skipped),
                   "is" if len(skipped) == 1 else "are"))
    if found:
        first = found[0]
        statement = ("the verdict needs two units together: %s turns %s if %s and %s are both "
                     "removed" % (first["gate"], first["without_them"], first["units"][0],
                                  first["units"][1]) + tail)
    elif tested:
        statement = ("a greedy search over %d pairs, among the units whose single removal moved "
                     "the margin most, found no pair that flips a gate; that is not evidence the "
                     "verdict survives two removals" % tested + tail)
    else:
        statement = ("a greedy search tested no pair it could score, so it says nothing about "
                     "whether the verdict survives two removals" + tail)
    return {"assessed": True, "pairs_tested": tested, "pairs_skipped": skipped,
            "found": found, "statement": statement}


def run_all(cases, model, benchmark=None, cfg=None, synthetic_only=True, with_per_case=True,
            with_stability=False):
    """Run every gate that exists in this version and return the result set."""
    cfg = dict(DEFAULTS, **(cfg or {}))
    rows = _rows(cases, model, cfg)
    results = {
        "amplitude_sign": gate_amplitude_sign(rows, cfg),
        "attributable_share": gate_attributable_share(rows, cfg, cases=cases, model=model),
        "mask_sensitivity": gate_mask_sensitivity(cases, model, cfg),
        "lag_sensitivity": gate_lag_sensitivity(cases, model, cfg),
        "awake_baseline": gate_awake_baseline(cases, cfg),
    }
    if benchmark is not None:
        results["positive_control"] = gate_positive_control(benchmark, cfg)
    passed = sum(1 for r in results.values() if r["status"] == "pass")
    result = {
        "model": model.describe(),
        "config": cfg,
        "synthetic_only": bool(synthetic_only),
        "cases": len(rows),
        "counts": {"submitted": len(cases), "scored": len(rows), "rejected": len(cases) - len(rows)},
        "gates": results,
        "summary": {"gates": len(results), "passed": passed,
                    "failed": sum(1 for r in results.values() if r["status"] == "fail"),
                    "indeterminate": sum(1 for r in results.values()
                                         if r["status"] == "indeterminate")},
    }
    if with_stability:
        result["stability"] = leave_one_out(cases, model, cfg=cfg, benchmark=benchmark)
        if result["stability"].get("assessed"):
            result["joint"] = joint_removal(cases, model, cfg=cfg, benchmark=benchmark,
                                            stability=result["stability"])
    if with_per_case and len(cases) > 1:
        result["per_case"] = per_case(cases, model, cfg=cfg, benchmark=benchmark)
        result["disagreements"] = disagreements(result["per_case"])
        # A gate the cases split on has no cohort verdict: "heterogeneous" is a verdict
        # in its own right, not a synonym for the pooled one.
        result["cohort"] = {
            "verdicts": {gate_id: ("heterogeneous" if gate_id in result["disagreements"]
                                   else gate.get("status"))
                         for gate_id, gate in results.items()},
            "heterogeneous": len(result["disagreements"]),
        }
        result["summary"]["heterogeneous"] = len(result["disagreements"])
    from . import __version__, runschema
    runschema.annotate(result,
                       customer_threshold=(cfg["maintenance_threshold"] != DEFAULTS["maintenance_threshold"]),
                       harness_version=__version__)
    return result
