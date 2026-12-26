"""Customer data in, cases out.

A customer brings two things: their recordings, already reduced to one row per
epoch, and their model. The model can be a Python callable or a CSV of
predictions they exported. Both are accepted; both are validated loudly.
"""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np

REQUIRED = ("case_id", "t", "ce", "observed")


def load_cases(path, awake_epochs=40):
    """Load one row per epoch. Columns: case_id, t, ce, observed [, artifact, awake]."""
    path = Path(path)
    rows = list(csv.DictReader(path.open(newline="")))
    if not rows:
        raise ValueError("%s has no rows" % path)
    missing = [c for c in REQUIRED if c not in rows[0]]
    if missing:
        raise ValueError("%s is missing required columns: %s" % (path, ", ".join(missing)))

    by_case = {}
    for r in rows:
        by_case.setdefault(r["case_id"], []).append(r)

    cases = []
    for case_id, rs in by_case.items():
        rs.sort(key=lambda r: float(r["t"]))
        ce = np.array([float(r["ce"]) for r in rs], dtype=float)
        observed = np.array([float(r["observed"]) for r in rs], dtype=float)
        artifact = np.array([str(r.get("artifact", "0")).lower() in ("1", "true", "yes") for r in rs], dtype=bool)
        if "awake" in rs[0]:
            awake = np.array([float(r["awake"]) for r in rs], dtype=float)
            awake = awake[np.isfinite(awake)]
        else:
            awake = observed[:awake_epochs]
        cases.append({
            "case_id": case_id,
            "t": np.array([float(r["t"]) for r in rs], dtype=float),
            "ce": ce,
            "observed": observed,
            "artifact": artifact,
            "awake": awake,
            "true_share": None,
        })
    return cases


class CsvPredictionModel:
    """A customer model delivered as exported predictions, one row per epoch.

    Predictions are matched by case id and by epoch index, so a case that is
    scored more than once, or with a different mask, always receives the same
    rows. A case with no predictions, or an index past the end of its column,
    fails loudly instead of shifting every row by one.
    """

    kind = "csv-predictions"

    def __init__(self, path, name="customer-csv"):
        self.name = name
        self._by_case = load_predictions(path)

    def reset(self):
        return None

    def describe(self):
        return {"name": self.name, "kind": self.kind, "cases": len(self._by_case)}

    def covers(self, case_id, n_epochs):
        """True when this table has a prediction for every epoch of the case."""
        arr = self._by_case.get(case_id)
        return arr is not None and arr.size >= n_epochs

    def predict(self, ce, case_id=None, index=None):
        if case_id is None:
            raise ValueError("a prediction table needs a case id to index by")
        arr = self._by_case.get(case_id)
        if arr is None:
            raise ValueError("no predictions for case %r" % (case_id,))
        if index is None:
            out = arr[:len(ce)]
        else:
            index = np.asarray(index, dtype=int)
            if index.size and int(index.max()) >= arr.size:
                raise ValueError("case %r: epoch index %d is past the end of its %d predictions"
                                 % (case_id, int(index.max()), arr.size))
            out = arr[index]
        if out.size != len(ce):
            raise ValueError("prediction column for %r has %d rows, the case asked for %d"
                             % (case_id, arr.size, len(ce)))
        return out


def load_predictions(path):
    """Read predictions into {case_id: array}."""
    by_case = {}
    with Path(path).open(newline="") as fh:
        rows = list(csv.DictReader(fh))
    if not rows or "case_id" not in rows[0] or "prediction" not in rows[0]:
        raise ValueError("%s needs columns: case_id, prediction" % path)
    for r in rows:
        by_case.setdefault(r["case_id"], []).append(float(r["prediction"]))
    return {k: np.asarray(v, dtype=float) for k, v in by_case.items()}
