"""Map gate results onto an ASME V&V 40 style credibility matrix.

This is an engineering map, not a regulatory claim. Each gate is evidence for
one credibility factor; the achieved level says how much of that factor the
run actually covers. Nothing here asserts that a model is validated.
"""
from __future__ import annotations

FACTORS = {
    "code_verification": {
        "label": "Code verification",
        "vv40_reference": "ASME V&V 40-2018, code verification",
        "question": "Is the implementation correct as software?",
    },
    "verification": {
        "label": "Solution verification and positive control",
        "vv40_reference": "ASME V&V 40-2018, verification; analytical/synthetic benchmark",
        "question": "Does the harness pass a case with a known answer and refuse a null?",
    },
    "validation": {
        "label": "Validation against measured effect",
        "vv40_reference": "ASME V&V 40-2018, validation",
        "question": "Does the model reproduce the measured effect that is attributable to the drug?",
    },
    "uncertainty": {
        "label": "Uncertainty quantification",
        "vv40_reference": "ASME V&V 40-2018, uncertainty quantification",
        "question": "Does a preprocessing or pharmacokinetic choice move the answer more than the effect?",
    },
    "applicability": {
        "label": "Applicability and validity boundary",
        "vv40_reference": "ASME V&V 40-2018, applicability; context of use",
        "question": "Where does the claim stop holding?",
    },
}

# Which gate is evidence for which factor, and at what achieved level a pass buys.
EVIDENCE = {
    "amplitude_sign": ("validation", 2),
    "attributable_share": ("validation", 3),
    "mask_sensitivity": ("uncertainty", 2),
    "lag_sensitivity": ("uncertainty", 2),
    "positive_control": ("verification", 3),
    "awake_baseline": ("applicability", 1),
}


def build_matrix(result):
    """Turn a gate result set into a credibility matrix."""
    factors = {}
    for key, meta in FACTORS.items():
        evidence = []
        for gate_id, (factor, level) in EVIDENCE.items():
            if factor != key:
                continue
            gate = result["gates"].get(gate_id)
            if gate is None:
                continue
            evidence.append({
                "gate": gate_id,
                "status": gate["status"],
                "achieved_level": level if gate["status"] == "pass" else 0,
                "claimed_level": level,
            })
        achieved = max([e["achieved_level"] for e in evidence], default=0)
        factors[key] = {
            "label": meta["label"],
            "vv40_reference": meta["vv40_reference"],
            "question": meta["question"],
            "evidence": evidence,
            "achieved_level": achieved,
            "max_level": max([e["claimed_level"] for e in evidence], default=0),
        }
    overall = sum(f["achieved_level"] for f in factors.values())
    ceiling = sum(f["max_level"] for f in factors.values())
    return {
        "framework": "ASME V&V 40-2018 style credibility matrix (engineering map, not a regulatory submission)",
        "model": result.get("model"),
        "cases": result.get("cases"),
        "factors": factors,
        "score": {"achieved": overall, "ceiling": ceiling},
        "boundary": _boundary(result),
    }


def _boundary(result):
    """The validity boundary the run itself establishes."""
    gates = result["gates"]
    notes = []
    share = gates.get("attributable_share", {}).get("metrics", {}).get("median_share_of_raw")
    if share is not None:
        notes.append("the raw swing is %.0f per cent concentration-following, so a raw target overstates the drug effect" % (100.0 * share))
    mask = gates.get("mask_sensitivity", {}).get("metrics", {})
    if mask.get("epoch_attrition") is not None:
        notes.append("a stricter maintenance threshold moves the epoch count by %.0f per cent" % (100.0 * mask["epoch_attrition"]))
    lag = gates.get("lag_sensitivity", {}).get("metrics", {})
    if lag.get("share_retained") is not None:
        notes.append("a %d-epoch lag leaves %.0f per cent of the attributable share" % (lag.get("lag_epochs", 0), 100.0 * lag["share_retained"]))
    pc = gates.get("positive_control", {}).get("metrics", {})
    if pc.get("null_floor") is not None:
        notes.append("the null arm recovers %.2f, which is the detection floor of this run" % pc["null_floor"])
    return {"statements": notes}
