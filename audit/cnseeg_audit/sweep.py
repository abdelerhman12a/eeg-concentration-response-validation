"""Ask the gates the same question at every clock offset the customer allows.

A single verdict from one alignment of the dosing log and the recording is a verdict that
assumes the two clocks agreed. The harness cannot know whether they did, so it is told how
far they may have disagreed and it re-answers the question across that range. The point is
not that any epoch moved: it is whether the answer moves. A shift that changes no gate has
cost nothing; a shift that flips one gate is the difference between a pass and a fail, and
no single alignment can then be reported as the answer.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from . import adapters, dosing, edf, gates, schema


def shifts(uncertainty_seconds, steps=2):
    """The grid: zero, and both ends, with the half-way points when the range allows."""
    uncertainty_seconds = float(uncertainty_seconds)
    if uncertainty_seconds <= 0:
        raise dosing.DosingError("a clock uncertainty must be a positive number of seconds")
    grid = [0.0]
    for index in range(1, steps + 1):
        offset = uncertainty_seconds * index / steps
        grid.extend([-offset, offset])
    return sorted(grid)


def _statuses(rows, predictions, workdir, shift):
    table = Path(workdir) / ("shift%+.1f.csv" % shift)
    dosing.write_table(rows, table)
    cases = adapters.load_cases(table)
    model = adapters.TimeKeyedPredictionModel(predictions)
    accepted = []
    for case in cases:
        problems = schema.validate_case(case)
        if problems:
            raise dosing.DosingError("%s at shift %+gs: %s"
                                     % (case.get("case_id"), shift, "; ".join(problems)))
        model.bind(case["case_id"], case["t"])
        accepted.append(case)
    result = gates.run_all(accepted, model)
    return {gate_id: gate["status"] for gate_id, gate in result["gates"].items()}


def sweep(file, channel, dosing_path, predictions, uncertainty_seconds, epoch_seconds=4.0,
          band=None, microvolts=False, steps=2):
    """The gates' answer at each offset, and whether any offset changes an answer."""
    data = edf.read_channel(file, channel, microvolts=microvolts)
    points = dosing.read_dosing(dosing_path)
    answers = {}
    with tempfile.TemporaryDirectory() as workdir:
        for shift in shifts(uncertainty_seconds, steps=steps):
            shifted = [(t + shift, c) for t, c in points]
            try:
                rows = dosing.build_epochs(data["samples"], data["sampling_rate_hz"], shifted,
                                           epoch_seconds, Path(file).stem, allow_tail=False,
                                           band=band)
            except dosing.DosingError as exc:
                answers["%+g" % shift] = {"refused": str(exc)}
                continue
            answers["%+g" % shift] = {"gates": _statuses(rows, predictions, workdir, shift)}
    baseline = answers.get("+0", {}).get("gates")
    if baseline is None:
        raise dosing.DosingError("the recording cannot be audited at zero offset: %s"
                                 % answers.get("+0", {}).get("refused", "no answer"))
    sensitive = False
    differing = []
    for shift, answer in answers.items():
        if "refused" in answer:
            sensitive = True
            differing.append(shift)
            continue
        if answer["gates"] != baseline:
            sensitive = True
            differing.append(shift)
    return {
        "clock_uncertainty_seconds": float(uncertainty_seconds),
        "shifts": answers,
        "baseline": baseline,
        "sensitive": sensitive,
        "differing_shifts": differing,
    }
