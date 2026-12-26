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
# Optional, and the difference between an honest interval and a flattering one: the same
# subject's rows split across several case IDs counts as several cases unless the table says
# who is who.
OPTIONAL_SUBJECT = "subject_id"


def load_cases(path, awake_epochs=40):
    """Load one row per epoch. Columns: case_id, t, ce, observed [, artifact, awake].

    Row order inside a case is preserved exactly as sent. Sorting it here would
    silently break alignment with a prediction export, which is matched by epoch
    index, so an out-of-order or duplicated timestamp is refused instead.
    """
    path = Path(path)
    # Excel writes a UTF-8 BOM, which would otherwise turn "case_id" into a column
    # nobody recognises and every case into a rejection for the wrong reason.
    rows = list(csv.DictReader(path.open(newline="", encoding="utf-8-sig")))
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
        try:
            ce = np.array([float(r["ce"]) for r in rs], dtype=float)
            observed = np.array([float(r["observed"]) for r in rs], dtype=float)
        except (TypeError, ValueError) as exc:
            raise ValueError("%s: a value is not a number (%s)" % (case_id, exc))
        if not (np.all(np.isfinite(ce)) and np.all(np.isfinite(observed))):
            raise ValueError("%s: a value is inf or nan; a non-finite number would poison every fit" % case_id)
        artifact = np.array([str(r.get("artifact", "0")).lower() in ("1", "true", "yes") for r in rs], dtype=bool)
        if "awake" in rs[0]:
            awake = np.array([float(r["awake"]) for r in rs], dtype=float)
            awake = awake[np.isfinite(awake)]
        else:
            awake = observed[:awake_epochs]
        t = np.array([float(r["t"]) for r in rs], dtype=float)
        if t.size > 1 and not np.all(np.diff(t) > 0):
            raise ValueError("%s: timestamps are not strictly increasing in the order sent; "
                             "reordering here would break alignment with a prediction export" % case_id)
        subject_id = None
        if OPTIONAL_SUBJECT in rs[0]:
            subjects = sorted({str(r.get(OPTIONAL_SUBJECT, "")).strip() for r in rs} - {""})
            if len(subjects) > 1:
                raise ValueError("%s: the rows of this case name %d subjects (%s); one case "
                                 "cannot be several people, and averaging them would hide the "
                                 "difference between them"
                                 % (case_id, len(subjects), ", ".join(subjects)))
            subject_id = subjects[0] if subjects else None
        cases.append({
            "case_id": case_id,
            "subject_id": subject_id,
            "t": t,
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


TIME_COLUMNS = ("t", "time", "time_s", "seconds", "t_seconds")


class TimeKeyedPredictionModel:
    """Predictions matched to epochs by timestamp, never by row order.

    An export sorted differently, offset by one epoch, or missing one is the
    ordinary case in the wild. Pairing it by row order returns a plausible wrong
    number, so this model refuses instead of pairing.
    """

    kind = "csv-predictions-time"

    def __init__(self, path, name="customer-csv-time", tolerance=None):
        self.name = name
        self.path = Path(path)
        rows = list(csv.DictReader(self.path.open(newline="", encoding="utf-8-sig")))
        if not rows:
            raise ValueError("%s has no rows" % self.path)
        header = {key.strip().lower(): key for key in rows[0]}
        time_key = next((header[column] for column in TIME_COLUMNS if column in header), None)
        if "case_id" not in header or "prediction" not in header or time_key is None:
            raise ValueError(
                "%s needs columns case_id, prediction and a time column (%s); it has %s"
                % (self.path, ", ".join(TIME_COLUMNS[:3]), ", ".join(rows[0])))
        self._points = {}
        for line, row in enumerate(rows, start=2):
            try:
                when = float(row[time_key])
                value = float(row["prediction"])
            except (TypeError, ValueError):
                raise ValueError("%s line %d: a value is not a number" % (self.path, line))
            if not (np.isfinite(when) and np.isfinite(value)):
                raise ValueError("%s line %d: a value is inf or nan" % (self.path, line))
            self._points.setdefault(row["case_id"], []).append((when, value))
        self._times = sorted({when for points in self._points.values() for when, _ in points})
        self.tolerance = tolerance if tolerance is not None else self._default_tolerance()
        self._bound = {}
        self._residuals = {}

    def _default_tolerance(self):
        """Half the export's own median spacing: near enough for rounding, not for a shift."""
        if len(self._times) < 2:
            return 0.0
        spacings = np.diff(np.asarray(self._times, dtype=float))
        spacings = spacings[spacings > 0]
        if spacings.size == 0:
            return 0.0
        # A quarter of the spacing: comfortably inside a grid, and never equal to the
        # point where a prediction sits halfway between two epochs.
        return float(np.median(spacings)) / 4.0

    def describe(self):
        return {"name": self.name, "kind": self.kind, "cases": len(self._points),
                "time_tolerance_seconds": self.tolerance,
                "max_alignment_residual_seconds": (max(self._residuals.values())
                                                   if self._residuals else None),
                "matched_by": "timestamp, not row order"}

    def reset(self):
        self._bound = {}
        self._residuals = {}

    def bind(self, case_id, times):
        """Match this case's epochs to the export once, and refuse anything ambiguous."""
        times = np.asarray(times, dtype=float)
        if times.size > 1:
            spacing = float(np.median(np.diff(np.sort(times))))
            if spacing > 0 and self.tolerance >= spacing / 2.0:
                raise ValueError(
                    "case %r: a tolerance of %gs against epochs %.3fs apart would let one "
                    "prediction answer for a neighbouring epoch. The tolerance must be below half "
                    "the epoch spacing (%gs)." % (case_id, self.tolerance, spacing, spacing / 2.0))
        points = self._points.get(case_id)
        if not points:
            raise ValueError("no predictions for case %r in %s" % (case_id, self.path))
        export_times = np.array([when for when, _ in points], dtype=float)
        values = np.array([value for _, value in points], dtype=float)
        order = np.argsort(export_times)
        export_times, values = export_times[order], values[order]
        if (times.min() < export_times.min() - self.tolerance
                or times.max() > export_times.max() + self.tolerance):
            raise ValueError(
                "case %r: the epoch table runs from %.3fs to %.3fs but the prediction export runs "
                "from %.3fs to %.3fs. Matching these would pair epochs with the wrong prediction."
                % (case_id, times.min(), times.max(), export_times.min(), export_times.max()))
        matched = np.empty(times.size, dtype=float)
        residuals = []
        for position, when in enumerate(times):
            gaps = np.abs(export_times - when)
            nearest = int(np.argmin(gaps))
            if gaps[nearest] > self.tolerance:
                unused = int(np.sum(gaps > self.tolerance))
                raise ValueError(
                    "case %r: no prediction within %gs of the epoch at t=%.3fs (nearest is %.3fs "
                    "away), and %d export row(s) are left unmatched. Filling it from a neighbour "
                    "would invent a prediction."
                    % (case_id, self.tolerance, when, float(gaps[nearest]), unused))
            if np.sum(gaps <= self.tolerance) > 1:
                raise ValueError(
                    "case %r: %d predictions fall within %gs of the epoch at t=%.3fs, so there is "
                    "no single prediction for it."
                    % (case_id, int(np.sum(gaps <= self.tolerance)), self.tolerance, when))
            matched[position] = values[nearest]
            residuals.append(float(gaps[nearest]))
        self._bound[case_id] = matched
        self._residuals[case_id] = max(residuals) if residuals else 0.0
        return matched

    def covers(self, case_id, n_epochs):
        bound = self._bound.get(case_id)
        return bound is not None and bound.size >= n_epochs

    def predict(self, ce, case_id=None, index=None):
        if case_id is None:
            raise ValueError("a prediction table needs a case id to index by")
        if case_id not in self._bound:
            raise ValueError("case %r has not been matched to its predictions by time" % (case_id,))
        arr = self._bound[case_id]
        if index is None:
            return arr[:len(ce)]
        index = np.asarray(index, dtype=int)
        return arr[index]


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
