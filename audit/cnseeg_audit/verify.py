"""Re-execute a run and compare it to what was written down.

The point: a buyer can hand a run to a reviewer who does not trust the seller's
arithmetic, and get either the same answer or an explicit disagreement naming
the field.

What this can and cannot show, stated because a verifier that oversells itself
is the same problem as a renderer that does:

- It shows the recorded numbers follow from the recorded inputs and the gate
  code in this environment. Same-machine agreement proves determinism, not
  portability and not correctness: identical bugs agree with themselves.
- It cannot show the thresholds were fair. It prints their values and origins so
  a reader can judge that, which is all a verifier can do about it.
- It cannot tell how close a passing gate was to its threshold: thresholds are
  recorded as comparisons, not as numbers with a direction, so no margin is
  computed here. What it does instead is compare every leaf exactly, so a
  threshold edited after the fact shows up.

The parameters of the comparison (tolerances, which fields are compared, how a
model is rebuilt) are fixed in this file. A run may supply its data and a
customer threshold; it may not supply the rules by which it is checked.
"""
from __future__ import annotations

import hashlib
import json
import math
import platform
import sys
from pathlib import Path

from . import __version__, adapters, gates, models, runschema, schema, synthetic

TOLERANCE = 1e-9

# The only settings a run may supply, because they describe the customer's data
# rather than the harness's judgement. Everything else the harness chose itself
# comes from this build, so a run cannot loosen the rules it is checked by.
CUSTOMER_INPUT_KEYS = ("maintenance_threshold",)

# Fields compared exactly, as strings or integers.
EXACT_PATHS = ("synthetic_only", "cases", "counts.submitted", "counts.scored",
               "counts.rejected", "summary.gates", "summary.passed", "summary.failed")

# The sections a reader takes as the verdict. They are recomputed from the same inputs and
# compared leaf by leaf, because a sentence nobody re-derives is a sentence nobody checks.
SECTION_PATHS = ("stability.assessed", "stability.unit", "stability.units", "stability.cases",
                 "stability.scored", "stability.statement", "stability.flips",
                 "stability.not_evaluated", "stability.moved_most",
                 "joint.assessed", "joint.statement", "joint.pairs_tested",
                 "joint.pairs_skipped", "joint.found",
                 "disagreements", "cohort.verdicts", "summary.heterogeneous")


def _has(obj, path):
    cur = obj
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return False
        cur = cur[part]
    return True


def _get(obj, path):
    cur = obj
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _same(recorded, recomputed):
    if isinstance(recorded, (list, tuple)) or isinstance(recomputed, (list, tuple)):
        # JSON has no tuples: a recorded [0.5, 2.0] and a recomputed (0.5, 2.0) agree.
        try:
            a, b = list(recorded), list(recomputed)
        except TypeError:
            return False
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    if isinstance(recorded, float) or isinstance(recomputed, float):
        try:
            a, b = float(recorded), float(recomputed)
        except (TypeError, ValueError):
            return recorded == recomputed
        if math.isnan(a) and math.isnan(b):
            return True
        return math.isclose(a, b, rel_tol=TOLERANCE, abs_tol=TOLERANCE)
    return recorded == recomputed


def resolve_recorded(path_text, root, inputs_dir=None):
    """Where a recorded file is now. A reviewer relocating a run gets to say where."""
    path = Path(path_text)
    if path.is_absolute() and path.exists():
        return path
    if not path.is_absolute() and (root / path).exists():
        return root / path
    if inputs_dir:
        candidate = Path(inputs_dir) / path.name
        if candidate.exists():
            return candidate
    return path if path.is_absolute() else root / path


def rebuild(result, manifest, root, inputs_dir=None):
    """Recompute the run from its recorded inputs, using this build's gate code."""
    config = (manifest or {}).get("config") or {}
    recorded_cfg = result.get("config") or {}
    notes = []

    # Only inputs travel with the run. Everything the harness chose itself comes
    # from this build's defaults, so a doctored run cannot loosen its own rules.
    cfg = {}
    for key, value in recorded_cfg.items():
        if key not in gates.DEFAULTS:
            notes.append("ignored a config key this build does not know: %s" % key)
        elif value != gates.DEFAULTS[key]:
            if key in CUSTOMER_INPUT_KEYS:
                cfg[key] = value
                notes.append("carried the customer's %s from the run: %r" % (key, value))
            else:
                notes.append("ignored a non-default %s recorded by the run: %r (only %s may be "
                             "supplied by a run)" % (key, value, ", ".join(CUSTOMER_INPUT_KEYS)))

    # A run that recorded a stability section is verified against a stability section this
    # build computes, not against the words the run wrote down about itself.
    want_stability = bool(result.get("stability"))

    if "seed" in config:  # a demo run regenerates its benchmark from the seed
        benchmark = synthetic.generate_benchmark(seed=config["seed"], n_cases=config["cases"],
                                                 epochs=config["epochs"])
        cases = benchmark[synthetic.ARMS[0]]
        model = _rebuild_model(result, config, root, inputs_dir)
        return gates.run_all(cases, model, benchmark=benchmark, synthetic_only=True,
                             with_stability=want_stability), notes

    data = resolve_recorded(config.get("data", ""), root, inputs_dir)
    if not data.exists():
        raise runschema.RunSchemaError("the epoch table this run read is not here: %s" % data)
    cases = adapters.load_cases(str(data))
    model = _rebuild_model(result, config, root, inputs_dir)
    accepted, rejected = [], []
    for case in cases:
        problems = schema.validate_case(case)
        if not problems and isinstance(model, adapters.CsvPredictionModel):
            if not model.covers(case["case_id"], len(case["t"])):
                problems = ["no prediction for every epoch of this case"]
        (rejected if problems else accepted).append(case if not problems else
                                                    {"case_id": case.get("case_id"),
                                                     "problems": problems})
    if not accepted:
        raise runschema.RunSchemaError("no case from this run's data can be scored any more")
    if isinstance(model, adapters.TimeKeyedPredictionModel):
        # The predictions were matched by time when the run was made; match them the
        # same way here, or the comparison is between two different pairings.
        for case in accepted:
            model.bind(case["case_id"], case["t"])
    fresh = gates.run_all(accepted, model, cfg=cfg or None,
                          synthetic_only=bool(config.get("provenance", "synthetic") == "synthetic"),
                          with_stability=want_stability)
    return fresh, notes


def _rebuild_model(result, config, root, inputs_dir=None):
    described = result.get("model") or {}
    kind = described.get("kind")
    if kind == "emax":
        return models.EmaxModel(ec50=described.get("ec50"), hill=described.get("hill"),
                                amp=described.get("amp"), offset=described.get("offset", 0.0))
    predictions = config.get("predictions")
    if kind == "csv-predictions-time" and predictions:
        return adapters.TimeKeyedPredictionModel(
            str(resolve_recorded(predictions, root, inputs_dir)),
            tolerance=described.get("time_tolerance_seconds"))
    if kind in ("csv", "customer-csv", "csv-predictions") and predictions:
        return adapters.CsvPredictionModel(str(resolve_recorded(predictions, root, inputs_dir)))
    raise runschema.RunSchemaError("this build cannot rebuild the model kind %r" % (kind,))


def compare(recorded, recomputed):
    """Every leaf, by JSON path. A field that is not compared is a field nobody checks."""
    drift = []
    for path in EXACT_PATHS:
        a, b = _get(recorded, path), _get(recomputed, path)
        if not _same(a, b):
            drift.append({"field": path, "recorded": a, "recomputed": b})
    recorded_cfg = recorded.get("config") or {}
    recomputed_cfg = recomputed.get("config") or {}
    for key in sorted(recorded_cfg):
        if key in recomputed_cfg and not _same(recorded_cfg[key], recomputed_cfg[key]):
            drift.append({"field": "config.%s" % key, "recorded": recorded_cfg[key],
                          "recomputed": recomputed_cfg[key]})
    for gate_id, by_case in sorted((recorded.get("per_case") or {}).items()):
        fresh_by_case = (recomputed.get("per_case") or {}).get(gate_id) or {}
        for case_id in sorted(by_case):
            if by_case[case_id] != fresh_by_case.get(case_id):
                drift.append({"field": "per_case.%s.%s" % (gate_id, case_id),
                              "recorded": by_case[case_id],
                              "recomputed": fresh_by_case.get(case_id)})
    for path in SECTION_PATHS:
        if not _has(recorded, path):
            continue
        a = _get(recorded, path)
        if not _has(recomputed, path):
            drift.append({"field": path, "recorded": a, "recomputed": "missing from this build"})
        elif not _same(a, _get(recomputed, path)):
            drift.append({"field": path, "recorded": a, "recomputed": _get(recomputed, path)})
    recorded_gates = recorded.get("gates") or {}
    recomputed_gates = recomputed.get("gates") or {}
    for gate_id in sorted(recorded_gates):
        gate = recorded_gates[gate_id]
        fresh = recomputed_gates.get(gate_id)
        if fresh is None:
            drift.append({"field": "gates.%s" % gate_id, "recorded": "present",
                          "recomputed": "missing from this build"})
            continue
        if gate.get("status") != fresh.get("status"):
            drift.append({"field": "gates.%s.status" % gate_id,
                          "recorded": gate.get("status"), "recomputed": fresh.get("status")})
        if gate.get("threshold") != fresh.get("threshold"):
            drift.append({"field": "gates.%s.threshold" % gate_id,
                          "recorded": gate.get("threshold"), "recomputed": fresh.get("threshold")})
        metrics = gate.get("metrics") or {}
        fresh_metrics = fresh.get("metrics") or {}
        for key in sorted(metrics):
            if key not in fresh_metrics:
                drift.append({"field": "gates.%s.metrics.%s" % (gate_id, key),
                              "recorded": metrics[key], "recomputed": "missing"})
            elif not _same(metrics[key], fresh_metrics[key]):
                drift.append({"field": "gates.%s.metrics.%s" % (gate_id, key),
                              "recorded": metrics[key], "recomputed": fresh_metrics[key]})
    return drift


def check_rendered(run_dir, manifest):
    """The documents the run recorded must still be the documents on disk.

    A reviewer reads report.md, not gates.json, so a sentence edited in the report has to show
    up here. The manifest records a hash of every output; this re-hashes each file at the path
    the manifest names, which works wherever the run is read from. Two limits are reported
    rather than hidden: a manifest cannot record its own hash, and a document in this directory
    that the manifest does not name (a published bundle writes its own report next to a copy of
    the run's manifest) is marked unbound instead of being called checked.
    """
    state, drift = {}, []
    named = set()
    for item in (manifest or {}).get("outputs", []) or []:
        recorded = Path(item.get("path", ""))
        name = recorded.name
        if name not in ("report.md", "report.html"):
            # gates.json and the matrix are compared leaf by leaf above; what is checked here
            # is the document a person reads.
            continue
        named.add(name)
        path = recorded if recorded.is_absolute() else Path(run_dir) / recorded
        if not path.exists():
            state[name] = "absent"
            continue
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != item.get("sha256"):
            state[name] = "differs"
            drift.append({"field": "rendered.%s" % name,
                          "recorded": (item.get("sha256") or "")[:16],
                          "recomputed": actual[:16]})
        else:
            state[name] = "checked"
    for name in ("report.md", "report.html"):
        if name not in named and (Path(run_dir) / name).exists():
            state[name] = "unbound"
    return state, drift


def verify_run(run_dir, root=None, inputs_dir=None):
    run_dir = Path(run_dir)
    gates_path = run_dir / "gates.json"
    if not gates_path.exists():
        raise runschema.RunSchemaError("no gates.json in %s: nothing to verify" % run_dir)
    result = json.loads(gates_path.read_text())
    runschema.validate_run(result)
    root = Path(root) if root else Path.cwd()
    manifest_path = run_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}

    if inputs_dir:
        # A relocated run names its files absolutely; the reviewer says where they are now.
        result = dict(result)
        result["inputs"] = [dict(item, path=str(resolve_recorded(item.get("path", ""), root, inputs_dir)))
                            for item in (result.get("inputs") or [])]
    sources = ((result.get("acquisition") or {}).get("sources") or [])
    if sources:
        stale = []
        for item in sources:
            path = resolve_recorded(item.get("path", ""), root, inputs_dir)
            if not path.exists():
                stale.append("%s is missing" % item.get("role", path.name))
            elif runschema.sha256_file(path) != item.get("sha256"):
                stale.append("%s no longer matches the hash recorded when the table was built"
                             % item.get("role", path.name))
        if stale:
            raise runschema.RunSchemaError(
                "this run's raw inputs have changed since the epoch table was built: "
                + "; ".join(stale))
    recorded_code = (result.get("code") or {}).get("sha256")
    if not recorded_code:
        raise runschema.RunSchemaError(
            "this run recorded no code fingerprint, so there is no way to tell whether the "
            "numbers came from the code that is running now")
    current_code = runschema.code_fingerprint()["sha256"]
    if current_code != recorded_code:
        raise runschema.RunSchemaError(
            "this run was made by different code: it recorded %s and this build is %s. The "
            "numbers were not compared, because a comparison across two builds answers a "
            "question nobody asked" % (recorded_code[:12], current_code[:12]))

    inputs = runschema.verify_inputs(result, root=root)
    if inputs["status"] == "mismatch":
        raise runschema.RunSchemaError(
            "this run's inputs no longer match the files it recorded: "
            + "; ".join("%s is %s" % (r["path"], r["status"]) for r in inputs["bad"]))

    fresh, notes = rebuild(result, manifest, root, inputs_dir)
    # The acquisition context is an input the run recorded, not a value the gates compute;
    # what is checked is the raw files behind it, above.
    fresh["acquisition"] = result.get("acquisition")
    drift = compare(result, fresh)
    rendered, rendered_drift = check_rendered(run_dir, manifest)
    drift.extend(rendered_drift)
    recorded_runtime = result.get("runtime") or {}
    current_runtime = runschema.runtime_fingerprint()
    runtime_differs = {key: (recorded_runtime.get(key), current_runtime.get(key))
                       for key in current_runtime
                       if recorded_runtime.get(key) != current_runtime.get(key)}
    summary = result.get("summary") or {}
    return {
        "reproduced": not drift,
        "runtime": {"recorded": recorded_runtime, "current": current_runtime,
                    "differs": runtime_differs},
        "state": summary.get("state"),
        "exit_code": summary.get("exit_code"),
        "drift": drift,
        "rendered": rendered,
        "inputs": inputs["status"],
        "notes": notes,
        "environment": {
            "harness_version": __version__,
            "python": sys.version.split()[0],
            "platform": platform.platform(),
        },
        "run_harness_version": result.get("harness_version"),
        "thresholds": [{"gate": gate_id, "origin": gate.get("threshold_origin"),
                        "value": gate.get("threshold_value"),
                        "threshold": gate.get("threshold")}
                       for gate_id, gate in sorted((result.get("gates") or {}).items())],
        "limits": ("agreement here shows the recorded numbers follow from the recorded inputs "
                   "in this environment; it cannot show the thresholds were fair, and it cannot "
                   "show how close a passing gate was to its threshold"),
    }
