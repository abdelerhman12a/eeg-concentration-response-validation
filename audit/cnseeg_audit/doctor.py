"""Say what a run would refuse, before it refuses it.

The danger in a pre-flight check is drift: a second implementation of the rules that
passes something the real run then rejects, which teaches a customer to distrust both.
So this module does not re-implement any rule. It calls the same functions the run calls,
in the same order, and stops before anything is written.
"""
from __future__ import annotations

from pathlib import Path

from . import adapters, cohort, dosing, edf


def check(file=None, channel=None, dosing_path=None, predictions=None, cohort_path=None,
          epoch_seconds=4.0, band=None, microvolts=False):
    problems = []
    notes = []

    if cohort_path:
        try:
            built = cohort.build_cohort(cohort_path, band=band, epoch_seconds=epoch_seconds)
            notes.append("%d cases would build, %d epochs in total"
                         % (len(built["contexts"]), len(built["rows"])))
            if built["unreferenced"]:
                notes.append("recordings the manifest does not name: %s"
                             % ", ".join(built["unreferenced"]))
        except (cohort.CohortError, OSError) as exc:
            problems.append(str(exc))
        return {"problems": problems, "notes": notes, "ok": not problems}

    if not (file and channel and dosing_path):
        problems.append("give a recording, a channel and a dosing file, or a cohort manifest")
        return {"problems": problems, "notes": notes, "ok": False}

    data = None
    try:
        data = edf.read_channel(file, channel, microvolts=microvolts)
    except (edf.EdfError, OSError) as exc:
        problems.append(str(exc))
    if data is not None:
        try:
            points = dosing.read_dosing(dosing_path)
            rows = dosing.build_epochs(data["samples"], data["sampling_rate_hz"], points,
                                       epoch_seconds, Path(file).stem, allow_tail=False,
                                       band=band)
            notes.append("%d epochs would build from %s" % (len(rows), Path(file).name))
        except (dosing.DosingError, OSError) as exc:
            problems.append(str(exc))

    if predictions:
        try:
            header = next(iter(__import__("csv").DictReader(open(predictions, newline="",
                                                                 encoding="utf-8-sig"))), {}) or {}
            keys = {key.strip().lower() for key in header}
            if keys & set(adapters.TIME_COLUMNS):
                model = adapters.TimeKeyedPredictionModel(predictions)
                notes.append("predictions would be matched by time within %gs" % model.tolerance)
                if data is not None:
                    times = [index * epoch_seconds for index in range(
                        len(data["samples"]) // max(1, int(round(data["sampling_rate_hz"] * epoch_seconds))))]
                    try:
                        model.bind(Path(file).stem, times)
                        notes.append("every epoch would find a prediction")
                    except ValueError as exc:
                        problems.append(str(exc))
            else:
                adapters.load_predictions(predictions)
                notes.append("predictions would be paired by row order")
        except (ValueError, OSError) as exc:
            problems.append(str(exc))

    return {"problems": problems, "notes": notes, "ok": not problems}
