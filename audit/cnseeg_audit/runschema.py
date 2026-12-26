"""A run is a document with a version, not a bag of numbers.

A run's JSON is read later, by someone else, possibly by a newer build. Two
things go wrong when it carries no version:

- a newer build reads an old run's fields under new rules and reports a verdict
  the old run never reached;
- a reader cannot tell where a threshold came from, so a default the harness
  chose looks the same as a tolerance the customer supplied.

So every run this build writes is stamped with a schema version, and every gate
record carries three things beside its numbers: the status it reached, a reason
sentence, and the origin of the threshold it was compared against. The renderer
copies those; it never infers them.

A run without a version, or with a version this build does not know, is refused
rather than interpreted.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

SCHEMA_VERSION = "1.0"

SUPPORTED_VERSIONS = ("1.0",)

STATUSES = ("pass", "fail", "indeterminate", "not_assessed")

# Where the threshold each gate compared against comes from. A gate not listed
# here is stamped "unrecorded", which is honest and shows up in the report.
THRESHOLD_SOURCE = {
    "amplitude_sign": "maintenance_threshold",
    "attributable_share": "maintenance_threshold",
    "awake_baseline": "maintenance_threshold",
    "mask_sensitivity": "ratio_band",
    "lag_sensitivity": "lag_epochs",
    "positive_control": "null_margin",
}

REASONS = {
    "pass": "every measured value met the threshold it was compared against",
    "fail": "at least one measured value missed the threshold it was compared against",
    "indeterminate": "the run did not produce enough to decide this gate either way",
    "not_assessed": "this run does not assess this gate",
}


class RunSchemaError(Exception):
    """A run that this build must not interpret."""


def reason_for(gate):
    status = gate.get("status")
    if status not in STATUSES:
        return "no status was recorded for this gate"
    return REASONS[status]


def origin_for(gate_id, customer_threshold=False):
    key = THRESHOLD_SOURCE.get(gate_id)
    if key is None:
        return "unrecorded"
    if key == "maintenance_threshold" and customer_threshold:
        return "customer"
    return "default"


TIMING_WITHHELD = (
    "The concentration attached to each epoch depends on when the dose was given, and the "
    "recording's clock and the pump's clock are not the same clock. Under the stated "
    "uncertainty this table would change, so no concentration-response verdict is reported."
)


def withhold_for_timing(result, acquisition):
    """A table whose concentrations depend on the clock cannot carry a verdict.

    The gates still run and are still listed: what they measured is real. What is not
    real is the claim that they answer the question, when a clock offset the harness was
    told about would have moved the concentrations they were measured against.
    """
    timing = (acquisition or {}).get("timing") or {}
    if not timing.get("sensitive"):
        return False
    result["verdict_withheld"] = {
        "reason": "clock_sensitive",
        "clock_uncertainty_seconds": timing.get("clock_uncertainty_seconds"),
        "shifts": timing.get("shifts"),
        "tolerance": timing.get("tolerance"),
        "statement": TIMING_WITHHELD,
    }
    return True


CLOCK_UNSTATED = (
    "No clock uncertainty was stated for this run. The recording's clock and the pump's "
    "clock are not the same clock, and the harness will not report a concentration-response "
    "verdict on an assumption the customer never made. State the uncertainty (0 is a "
    "statement too, that the clocks are exact) and run again."
)


def withhold_for_clock(result, acquisition, asserted=None, sweep=None):
    """Withhold when the clock question is answered badly or not answered at all.

    Silence is not zero: a run that says nothing about the clocks has assumed they agreed,
    and that assumption is the whole question. An explicit zero is different - the customer
    has asserted the clocks are exact, and the assertion is recorded as theirs.

    A stated uncertainty is judged by what it does to the answer, not by how far it moves
    the epochs. On a steep ramp every epoch can move and every gate can still agree; a tool
    that withheld there would teach the customer to type zero to get past it.
    """
    timing = (acquisition or {}).get("timing") or {}
    stated = timing.get("clock_uncertainty_seconds")
    if asserted is None and stated is None:
        result["verdict_withheld"] = {
            "reason": "clock_unstated",
            "statement": CLOCK_UNSTATED,
        }
        return True
    if sweep is not None:
        if sweep.get("sensitive"):
            withheld = withhold_for_timing(result, {"timing": dict(
                timing, sensitive=True,
                clock_uncertainty_seconds=sweep.get("clock_uncertainty_seconds"))})
            result["verdict_withheld"]["differing_shifts"] = sweep.get("differing_shifts")
            return withheld
        result["clock_uncertainty"] = {
            "seconds": asserted if asserted is not None else stated,
            "source": "asserted by the caller" if asserted is not None else "measured by epochs",
        }
        if timing.get("sensitive"):
            result["clock_warning"] = {
                "statement": (
                    "Under the stated clock uncertainty the concentration attached to some "
                    "epochs would move, but every gate answers the same at every offset in "
                    "that range, so the verdict stands. The moved epochs are reported."),
                "clock_uncertainty_seconds": timing.get("clock_uncertainty_seconds"),
                "shifts": timing.get("shifts"),
            }
        return False
    if timing.get("sensitive"):
        return withhold_for_timing(result, acquisition)
    result["clock_uncertainty"] = {
        "seconds": asserted if asserted is not None else stated,
        "source": "asserted by the caller" if asserted is not None else "measured by epochs",
    }
    return False


def code_fingerprint(package_dir=None):
    """A hash of the code that produced a run, from the files themselves.

    A version string and a git commit both lie about the case that matters: a patched or dirty
    install. Hashing the package's own source says what actually ran. It is not tamper-proof - a
    person who can edit gates.json can edit this too - but it makes "same version, different
    code" visible instead of silent.
    """
    import hashlib
    from pathlib import Path as _Path
    root = _Path(package_dir) if package_dir else _Path(__file__).resolve().parent
    digest = hashlib.sha256()
    files = sorted(p for p in root.rglob("*.py") if "__pycache__" not in p.parts)
    for path in files:
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return {"sha256": digest.hexdigest(), "files": len(files)}


def runtime_fingerprint():
    """The interpreter and the numerical stack a run was made with.

    The code hash says which code ran; it says nothing about the numpy underneath it. When those
    differ, a re-run can drift on a leaf and read as altered results rather than a different
    environment, so the run records both and verify names any difference.
    """
    import platform
    versions = {"python": platform.python_version()}
    try:
        import numpy as _np
        versions["numpy"] = _np.__version__
    except Exception:  # pragma: no cover - numpy is a hard dependency, but never fail a run here
        versions["numpy"] = None
    return versions


def annotate(result, customer_threshold=False, inputs=None, harness_version=None,
             acquisition=None):
    """Stamp a fresh run: schema version, harness version, per-gate reason and origin."""
    config = result.get("config") or {}
    for gate_id, gate in (result.get("gates") or {}).items():
        # Idempotent: a second pass (adding input hashes later) must not overwrite
        # the origin the first pass decided.
        gate.setdefault("reason", reason_for(gate))
        gate.setdefault("threshold_origin", origin_for(gate_id, customer_threshold))
        # The concrete number, not only where it came from: a report that says
        # "default" without the value hides what the gate actually compared against.
        key = THRESHOLD_SOURCE.get(gate_id)
        if key is not None and key in config:
            gate["threshold_value"] = config[key]
    result["schema_version"] = SCHEMA_VERSION
    if "code" not in result:
        result["code"] = code_fingerprint()
    if "runtime" not in result:
        result["runtime"] = runtime_fingerprint()
    if harness_version is not None:
        result["harness_version"] = harness_version
    if inputs is not None:
        result["inputs"] = list(inputs)
    if acquisition is not None:
        result["acquisition"] = dict(acquisition)
    return result


def comparable(one, other):
    """Whether two runs may be presented side by side, and why not when they may not."""
    first = (one or {}).get("acquisition")
    second = (other or {}).get("acquisition")
    if not first or not second:
        return False, ["at least one run records no acquisition context, so nothing says the two "
                       "were measured the same way"]
    reasons = []
    for key in ("channel", "unit", "sampling_rate_hz", "prefilter", "band", "relative",
                "epoch_seconds"):
        a, b = first.get(key), second.get(key)
        if a != b:
            reasons.append("%s differs: %r against %r" % (key, a, b))
    if first.get("spectral_settings") != second.get("spectral_settings"):
        reasons.append("spectral settings differ: %r against %r"
                       % (first.get("spectral_settings"), second.get("spectral_settings")))
    return (not reasons), reasons


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_inputs(result, root=None):
    """Re-hash the files the run says it read. A hash nobody compares is a label."""
    recorded = result.get("inputs") or []
    if not recorded:
        return {"status": "unrecorded", "rows": [],
                "note": "this run did not record the files it read, so nothing about its "
                        "inputs was verified"}
    root = Path(root) if root else Path.cwd()
    rows = []
    for item in recorded:
        path = Path(item.get("path", ""))
        if not path.is_absolute():
            path = root / path
        expected = item.get("sha256") or ""
        if not path.exists():
            rows.append({"path": item.get("path"), "status": "missing", "sha256": expected})
            continue
        actual = sha256_file(path)
        rows.append({"path": item.get("path"), "sha256": expected, "actual": actual,
                     "status": "match" if actual == expected else "mismatch"})
    bad = [r for r in rows if r["status"] != "match"]
    return {"status": "mismatch" if bad else "verified", "rows": rows, "bad": bad,
            "note": "" if not bad else "%d of %d recorded inputs do not match the files on disk"
            % (len(bad), len(rows))}


def validate_run(result):
    """Refuse a run this build cannot interpret, and name what is missing."""
    if not isinstance(result, dict) or "gates" not in result:
        raise RunSchemaError("this file is not a run: it has no gates")
    version = result.get("schema_version")
    if version is None:
        raise RunSchemaError(
            "this run carries no schema_version, so it predates version %s and this "
            "build will not guess what its fields meant; render it with the build that "
            "wrote it, or run it again" % SCHEMA_VERSION)
    if str(version) not in SUPPORTED_VERSIONS:
        raise RunSchemaError(
            "this run's schema version is %r and this build supports %s; refusing it "
            "rather than reading old fields under new rules"
            % (version, ", ".join(SUPPORTED_VERSIONS)))
    return True


def problems(result):
    """Gaps a reader should know about, without refusing the document."""
    found = []
    for gate_id, gate in (result.get("gates") or {}).items():
        if not isinstance(gate, dict):
            found.append("%s: not a gate record" % gate_id)
            continue
        if gate.get("status") not in STATUSES:
            found.append("%s: no recognised status" % gate_id)
        if not gate.get("reason"):
            found.append("%s: no reason recorded" % gate_id)
        if not gate.get("threshold_origin"):
            found.append("%s: no threshold origin recorded" % gate_id)
    return found
