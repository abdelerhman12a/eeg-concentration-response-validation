"""Map gate results onto an ASME V&V 40 style credibility matrix.

Two things this module refuses to do, both for the same reason: a credibility
matrix that overclaims is worse than no matrix at all.

1. It does not grade a gate's *outcome* as credibility. In V&V 40 a credibility
   factor records the rigor of an activity; whether the model passed is a
   separate fact. Both are reported, in separate fields.
2. It does not assess validation or applicability from synthetic evidence. Those
   depend on the buyer's context of use and model-risk tier. Without a context of
   use supplied by the customer they are `not_assessed`, not "level 0 because we
   failed", and not "level 3 because our tests passed".

The matrix carries no overall credibility verdict. It reports coverage of the
evidence the harness can produce.
"""
from __future__ import annotations

FACTORS = {
    "code_verification": {
        "label": "Code verification",
        "vv40_reference": "ASME V&V 40-2018, code verification",
        "question": "Is the implementation correct as software?",
        "needs_context_of_use": False,
    },
    "verification": {
        "label": "Verification and positive control",
        "vv40_reference": "ASME V&V 40-2018, verification; analytical and benchmark evidence",
        "question": "Does the harness pass a case with a known answer and refuse a null?",
        "needs_context_of_use": False,
    },
    "validation": {
        "label": "Validation against measured effect",
        "vv40_reference": "ASME V&V 40-2018, validation",
        "question": "Does the model reproduce the measured effect that is attributable to the drug?",
        "needs_context_of_use": True,
    },
    "uncertainty": {
        "label": "Uncertainty quantification",
        "vv40_reference": "ASME V&V 40-2018, uncertainty quantification",
        "question": "Does a preprocessing or pharmacokinetic choice move the answer more than the effect?",
        "needs_context_of_use": False,
    },
    "applicability": {
        "label": "Applicability and validity boundary",
        "vv40_reference": "ASME V&V 40-2018, applicability; context of use",
        "question": "Where does the claim stop holding?",
        "needs_context_of_use": True,
    },
}

EVIDENCE = {
    "amplitude_sign": ("validation", 2),
    "attributable_share": ("validation", 3),
    "mask_sensitivity": ("uncertainty", 2),
    "lag_sensitivity": ("uncertainty", 2),
    "positive_control": ("verification", 3),
    "awake_baseline": ("applicability", 1),
}

ACTIVITIES = {
    "code_verification": "unit and contract tests in the repository, run on every step",
    "verification": "a synthetic benchmark with a known answer and a null arm",
    "validation": "measurement of the attributable share on the customer's data",
    "uncertainty": "perturbation of the preprocessing mask and the regressor lag",
    "applicability": "statement of the concentration range and sample the run covers",
}


def build_matrix(result, context_of_use=None):
    """Build the matrix. `context_of_use` is the customer's question of interest."""
    factors = {}
    for key, meta in FACTORS.items():
        evidence = []
        for gate_id, (factor, rigor) in EVIDENCE.items():
            if factor != key:
                continue
            gate = result["gates"].get(gate_id)
            if gate is None:
                continue
            evidence.append({
                "gate": gate_id,
                "gate_outcome": gate["status"],
                "activity_rigor": rigor,
                "rigor_note": ACTIVITIES[key],
            })

        needs_cou = meta["needs_context_of_use"]
        # A factor with no evidence in this run has not been assessed, whatever the factor
        # is. Code verification is the case that matters: the repository's tests are its
        # evidence, and they are not part of a customer's run.
        has_evidence = bool(evidence)
        assessed = has_evidence and ((not needs_cou) or bool(context_of_use))
        rigor = max([e["activity_rigor"] for e in evidence], default=0) if assessed else 0
        passed = [e for e in evidence if e["gate_outcome"] == "pass"]

        factors[key] = {
            "label": meta["label"],
            "vv40_reference": meta["vv40_reference"],
            "question": meta["question"],
            "assessment_status": "assessed" if assessed else "not_assessed",
            "not_assessed_reason": (None if assessed else
                                    ("no evidence in this run traces to this factor"
                                     if not has_evidence else
                                     "requires a context of use supplied by the customer")),
            "activity_rigor": rigor if assessed else None,
            "activity_note": ACTIVITIES[key] if assessed else None,
            "evidence": evidence,
            "gates_passed": len(passed),
            "gates_total": len(evidence),
        }

    coverage = sum(f["activity_rigor"] or 0 for f in factors.values())
    ceiling = sum(max([e["activity_rigor"] for e in f["evidence"]], default=0) for f in factors.values())
    if coverage > ceiling:
        raise ValueError("coverage %d exceeds ceiling %d" % (coverage, ceiling))

    not_assessed = [f["label"] for f in factors.values() if f["assessment_status"] == "not_assessed"]
    headline = ("credibility not assessed" if not_assessed
                else "every factor has evidence in this run; this is still coverage, not a "
                     "credibility verdict")
    return {
        "headline": headline,
        "framework": "ASME V&V 40-2018 style credibility matrix (engineering evidence map, not a regulatory submission and not a credibility verdict)",
        "regulatory_status": "not_a_regulatory_submission",
        "model": result.get("model"),
        "cases": result.get("cases"),
        "context_of_use": context_of_use,
        "evidence_gaps": _gaps(factors, result),
        "factors": factors,
        "coverage": {
            "achieved": coverage,
            "ceiling": ceiling,
            "note": "coverage counts the rigor of the activities performed; it is not a credibility score",
        },
        "boundary": _boundary(result),
    }


def _gaps(factors, result):
    """What this run does not establish, stated in the artefact rather than implied."""
    gaps = []
    if result.get("synthetic_only", True):
        gaps.append({
            "gap": "real-world validation evidence",
            "why": "every case in this run comes from the synthetic benchmark, so nothing here is evidence about a real recording or a real patient population",
        })
    for key, factor in factors.items():
        if factor["assessment_status"] == "not_assessed":
            gaps.append({
                "gap": "%s is not assessed" % factor["label"],
                "why": factor["not_assessed_reason"],
            })
    gaps.append({
        "gap": "model-risk tier and decision consequence",
        "why": "V&V 40 ties required rigor to what the model's output is used for, which the harness cannot know from the data alone",
    })
    return gaps


def _boundary(result):
    """The validity boundary the run itself establishes, in the run's own numbers."""
    gates = result["gates"]
    notes = []
    share = gates.get("attributable_share", {}).get("metrics", {}).get("median_share_of_raw")
    if share is not None:
        notes.append("the raw swing is %.0f per cent concentration-following, so a raw target overstates the drug effect" % (100.0 * share))
    mask = gates.get("mask_sensitivity", {}).get("metrics", {})
    if mask.get("epoch_attrition") is not None:
        notes.append("a stricter maintenance threshold moves the epoch count by %.0f per cent and the share by %.3f" % (
            100.0 * mask["epoch_attrition"], mask.get("worst_share_change") or 0.0))
    lag = gates.get("lag_sensitivity", {}).get("metrics", {})
    if lag.get("share_retained") is not None:
        notes.append("a %d-epoch lag leaves %.0f per cent of the attributable share" % (
            lag.get("lag_epochs", 0), 100.0 * lag["share_retained"]))
    pc = gates.get("positive_control", {}).get("metrics", {})
    if pc.get("null_floor") is not None:
        notes.append("the null arm recovers %.2f, which is the detection floor of this run" % pc["null_floor"])
    if pc.get("detection_limit_share") is not None:
        notes.append("the lowest designed share this run could detect is %.2f" % pc["detection_limit_share"])
    return {"statements": notes}
