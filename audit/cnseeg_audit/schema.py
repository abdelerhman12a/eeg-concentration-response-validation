"""The epoch table contract, enforced.

A case that breaks the contract is rejected with a reason. Nothing is silently
dropped, because a silently dropped case is a result that cannot be reproduced.
"""
from __future__ import annotations

import numpy as np

REQUIRED_KEYS = ("case_id", "t", "ce", "observed")
MIN_EPOCHS = 20


def validate_case(case, min_epochs=MIN_EPOCHS):
    """Return a list of problems with one case. Empty means valid."""
    problems = []
    case_id = case.get("case_id", "<unnamed>")
    for key in REQUIRED_KEYS:
        if key not in case:
            problems.append("%s: missing %s" % (case_id, key))
    if problems:
        return problems

    t = np.asarray(case["t"], dtype=float)
    ce = np.asarray(case["ce"], dtype=float)
    observed = np.asarray(case["observed"], dtype=float)

    for name, arr in (("t", t), ("ce", ce), ("observed", observed)):
        if arr.ndim != 1:
            problems.append("%s: %s must be one-dimensional" % (case_id, name))
    if problems:
        return problems

    if not (len(t) == len(ce) == len(observed)):
        problems.append("%s: t, ce and observed differ in length" % case_id)
        return problems

    if len(t) < min_epochs:
        problems.append("%s: %d epochs, at least %d required" % (case_id, len(t), min_epochs))

    for name, arr in (("t", t), ("ce", ce), ("observed", observed)):
        if not np.all(np.isfinite(arr)):
            problems.append("%s: %s contains NaN or infinity" % (case_id, name))

    if len(t) > 1 and not np.all(np.diff(t) > 0):
        problems.append("%s: t is not strictly increasing" % case_id)

    if np.all(np.isfinite(ce)) and np.any(ce <= 0):
        problems.append("%s: ce must be positive" % case_id)

    if len(ce) > 1 and float(np.percentile(ce, 95) - np.percentile(ce, 5)) <= 0:
        problems.append("%s: ce carries no variation, so nothing is identifiable" % case_id)

    return problems


def validate_cases(cases, min_epochs=MIN_EPOCHS):
    """Validate a list of cases. Returns a list of problems, empty when valid."""
    problems = []
    seen = set()
    for case in cases:
        problems.extend(validate_case(case, min_epochs=min_epochs))
        case_id = case.get("case_id")
        if case_id in seen:
            problems.append("%s: duplicate case_id" % case_id)
        seen.add(case_id)
    return problems


def require_valid(cases, min_epochs=MIN_EPOCHS):
    """Raise ValueError listing every problem, rather than auditing a bad table."""
    problems = validate_cases(cases, min_epochs=min_epochs)
    if problems:
        raise ValueError("epoch table rejected:\n- " + "\n- ".join(problems))
    return True
