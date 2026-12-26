"""Build one epoch table from many recordings, without hiding what differs.

A cohort built case by case can look uniform and not be: one case measured in a
different band, one case with a different epoch length, one case quietly dropped
because its dosing record did not cover it. Every one of those produces a table that
reads as a single comparable cohort and is not one.

So this module refuses instead:

- a duplicate case id, because two cases with one name cannot be told apart later;
- a case whose channel, band, relative flag or epoch length differs from the
  cohort's, because a band measured differently in one case is a different quantity;
- a case that fails for any reason, naming it, rather than dropping it and carrying
  on with a shorter cohort that looks complete.

What it writes is one table with every case, and one context file that carries each
case's own acquisition context and the hashes of its raw files.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import dosing, edf, runschema

MANIFEST_KEYS = ("case_id", "recording", "channel", "dosing")
SHARED_KEYS = ("band", "relative", "epoch_seconds")
# What the recording itself says, which the manifest cannot promise and a buyer would
# assume is uniform: two prefilters are two different signals, whatever the table says.
HEADER_KEYS = ("prefilter", "transducer", "sampling_rate_hz", "unit")


class CohortError(Exception):
    """A cohort this build will not build."""


def read_manifest(path):
    """[(case dict)] from a cohort manifest, either a JSON list or a CSV."""
    path = Path(path)
    if not path.exists():
        raise CohortError("no such cohort manifest: %s" % path)
    if path.suffix.lower() == ".json":
        try:
            rows = json.loads(path.read_text())
        except ValueError as exc:
            raise CohortError("%s is not valid JSON: %s" % (path, exc))
        if isinstance(rows, dict):
            rows = rows.get("cases") or []
    else:
        import csv
        rows = list(csv.DictReader(path.open(newline="", encoding="utf-8-sig")))
    if not rows:
        raise CohortError("%s names no cases" % path)
    cases = []
    for index, row in enumerate(rows, start=1):
        missing = [key for key in MANIFEST_KEYS if not row.get(key)]
        if missing:
            raise CohortError("%s case %d is missing %s" % (path, index, ", ".join(missing)))
        cases.append(dict(row))
    return cases


def build_cohort(manifest_path, band=None, relative=False, epoch_seconds=None,
                 allow_tail=False, max_gap_seconds=None, root=None):
    """Every case's rows, plus one context per case. Refuses rather than dropping."""
    root = Path(root) if root else Path(manifest_path).resolve().parent
    cases = read_manifest(manifest_path)
    seen = set()
    rows = []
    contexts = {}
    for case in cases:
        case_id = str(case["case_id"]).strip()
        if case_id in seen:
            raise CohortError(
                "case id %r appears twice in %s. Two cases with one name cannot be told apart in "
                "the table or in the report." % (case_id, manifest_path))
        seen.add(case_id)
        recording = Path(case["recording"])
        if not recording.is_absolute():
            recording = root / recording
        dosing_path = Path(case["dosing"])
        if not dosing_path.is_absolute():
            dosing_path = root / dosing_path
        case_band = case.get("band") or band
        case_relative = bool(case.get("relative", relative))
        case_epoch = float(case.get("epoch_seconds") or epoch_seconds or 4.0)
        try:
            data = edf.read_channel(recording, case["channel"])
            points = dosing.read_dosing(dosing_path)
            case_rows = dosing.build_epochs(
                data["samples"], data["sampling_rate_hz"], points, case_epoch, case_id,
                allow_tail=allow_tail, max_gap_seconds=max_gap_seconds,
                band=case_band, relative=case_relative)
        except (edf.EdfError, dosing.DosingError, OSError) as exc:
            raise CohortError("case %r: %s" % (case_id, exc))
        contexts[case_id] = dosing.acquisition_context(
            data, band=case_band, relative=case_relative, epoch_seconds=case_epoch,
            sources=[
                {"role": "recording", "path": str(recording.resolve()),
                 "sha256": runschema.sha256_file(recording)},
                {"role": "dosing", "path": str(dosing_path.resolve()),
                 "sha256": runschema.sha256_file(dosing_path)},
            ])
        rows.extend(case_rows)

    # One cohort is only comparable if its cases were measured the same way.
    first_id = next(iter(contexts))
    reference = contexts[first_id]
    for case_id, context in contexts.items():
        for key in SHARED_KEYS + HEADER_KEYS:
            if context.get(key) != reference.get(key):
                raise CohortError(
                    "case %r was measured with %s=%r while case %r used %r. A cohort whose cases "
                    "were measured differently is not a cohort, so the table is refused."
                    % (case_id, key, context.get(key), first_id, reference.get(key)))
    # The same recording twice under two case ids would count one patient twice.
    seen_sources = {}
    for case_id, context in contexts.items():
        for source in context.get("sources", []):
            if source.get("role") != "recording":
                continue
            digest = source.get("sha256")
            if digest in seen_sources:
                raise CohortError(
                    "cases %r and %r point at the same recording (sha256 %s...). Counting one "
                    "recording as two cases would double its weight in every gate."
                    % (seen_sources[digest], case_id, digest[:12]))
            seen_sources[digest] = case_id

    referenced = {Path(source["path"]).resolve()
                  for context in contexts.values() for source in context.get("sources", [])}
    unreferenced = sorted(path.name for path in root.glob("*.edf")
                          if path.resolve() not in referenced)
    return {"rows": rows, "contexts": contexts, "unreferenced": unreferenced,
            "manifest": str(Path(manifest_path).resolve())}
