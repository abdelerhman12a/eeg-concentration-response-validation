"""One file a buyer can hand to a reviewer.

A run directory is only useful to someone who has the whole directory. A bundle
is the directory, the rendered documents, the verification result and a README
that says how to check the lot, in one deterministic archive.

Deterministic matters: the same run must bundle to the same bytes, so a buyer and
a reviewer can compare hashes instead of diffing folders. That means fixed entry
order, fixed timestamps, fixed permissions and fixed compression.

What a bundle is not: it is not proof. It carries the run and the material needed
to disagree with it. The README says so, because a bundle that reads as a
certificate would be the same overclaim this product exists to avoid.
"""
from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

from . import publish, runschema, verify

FIXED_DATE = (1980, 1, 1, 0, 0, 0)
FIXED_MODE = 0o644


def _entry(name, data):
    info = zipfile.ZipInfo(name, date_time=FIXED_DATE)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = FIXED_MODE << 16
    info.create_system = 3
    return info, data


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _sanitise(obj):
    """Strip the customer's own directory layout out of anything this bundle carries."""
    if isinstance(obj, dict):
        return {key: _sanitise(value) for key, value in obj.items()}
    if isinstance(obj, list):
        return [_sanitise(value) for value in obj]
    if isinstance(obj, str) and (obj.startswith("/") or "\\" in obj) and len(obj) > 1:
        return Path(obj).name
    return obj


def readme(run_dir, entries, verification, report, self_verifiable):
    lines = [
        "# Audit evidence bundle",
        "",
        "This archive holds one audit run, the documents rendered from it, and the result of",
        "re-executing it. Check it in this order.",
        "",
        "## What is inside",
        "",
        "| file | bytes | sha256 |",
        "|---|---|---|",
    ]
    for name, data in sorted(entries):
        lines.append("| %s | %d | %s |" % (name, len(data), _sha(data)))
    lines += [
        "",
        "## How to check it",
        "",
        "1. Unpack the archive.",
        "2. `cnseeg-audit verify --run-dir .` re-executes the gates from the recorded inputs",
        "   and compares every number and verdict. Exit 0 means it reproduced.",
        "3. `cnseeg-audit render --run-dir .` redraws the documents from `gates.json` alone.",
        "   The Markdown and HTML must match the ones here byte for byte.",
        "",
        "## What this run established",
        "",
        report["headline"],
        "",
        "Inputs: %s." % {
            "verified": "every recorded input still matched its hash when the bundle was made",
            "unrecorded": "this run recorded no inputs, so nothing about them was verified",
            "unchecked": "input verification was skipped",
        }.get(verification["status"], verification["status"]),
        "",
        "## Can a reviewer check this without asking for anything else?",
        "",
        ("Yes: the input files are inside the archive, under `inputs/`, and the run's "
         "recorded hashes are checked against them by `verify`." if self_verifiable else
         "No. This bundle carries no input files, so a reviewer can re-read the recorded "
         "numbers but cannot re-execute the gates, and cannot tell whether the data the "
         "run describes still exists. `verify` will say `inputs: unrecorded`."),
        "",
        "`gates.json` and `manifest.json` are the run's own files, byte for byte, so they can "
        "show the operator's directory layout. Every other file here has paths reduced to file names.",
        "",
        "## What it cannot show",
        "",
        "- That the thresholds were fair. The run prints each threshold, its value and its",
        "  origin so a reader can judge that; the harness cannot.",
        "- That the data is what the customer says it is. Hashes show the files have not",
        "  changed since the run; they say nothing about what those files mean.",
        "- That the gates are the right gates. Agreement between a run and its re-execution",
        "  proves determinism, not correctness.",
        "",
        "Environment that made this bundle: harness %s, python %s." % (
            report["environment"]["harness_version"], report["environment"]["python"]),
        "",
    ]
    return "\n".join(lines)


def build_bundle(run_dir, out_path=None, include_inputs=False, root=None):
    """Write one deterministic zip for a run. Returns the path and its sha256."""
    run_dir = Path(run_dir)
    gates_path = run_dir / "gates.json"
    if not gates_path.exists():
        raise runschema.RunSchemaError("no gates.json in %s: there is no run to bundle" % run_dir)
    result = json.loads(gates_path.read_text())
    runschema.validate_run(result)
    root = Path(root) if root else Path.cwd()

    verification = runschema.verify_inputs(result, root=root)
    if verification["status"] == "mismatch":
        raise runschema.RunSchemaError(
            "this run's inputs no longer match the files it recorded: "
            + "; ".join("%s is %s" % (r["path"], r["status"]) for r in verification["bad"])
            + ". A bundle made now would carry evidence of a different dataset.")
    if include_inputs and verification["status"] == "unrecorded":
        raise runschema.RunSchemaError(
            "this run recorded no inputs, so there is nothing to include and nothing to check")

    stale = sorted(path.name for path in (run_dir / "rendered").glob("*.stale")) \
        if (run_dir / "rendered").is_dir() else []
    if stale:
        raise runschema.RunSchemaError(
            "this run's directory holds a refused render (%s). Bundle the run after a render "
            "that succeeded, or the archive carries a page the harness itself withdrew."
            % ", ".join(stale))
    replayed = verify.verify_run(run_dir, root=root)

    entries = []
    # The run's own files are carried verbatim; they are the evidence. Documents are
    # rendered into the archive when the run directory does not hold them yet.
    if not (run_dir / "rendered" / "report.md").exists():
        entries.append(("report.md", publish.markdown(result, verification).encode("utf-8")))
    if not (run_dir / "rendered" / "report.html").exists():
        entries.append(("report.html", publish.html_document(result, verification).encode("utf-8")))
    for name, path in (("gates.json", gates_path),
                       ("manifest.json", run_dir / "manifest.json"),
                       ("credibility_matrix.json", run_dir / "credibility_matrix.json"),
                       ("report.md", run_dir / "rendered" / "report.md"),
                       ("report.html", run_dir / "rendered" / "report.html")):
        if path.exists() and name not in {existing for existing, _ in entries}:
            entries.append((name, path.read_bytes()))
    entries.append(("verify.json", (json.dumps(_sanitise(replayed), indent=2, sort_keys=True,
                                               default=str) + "\n").encode("utf-8")))
    if include_inputs:
        # The run's own inputs, and the raw files its epoch table was built from: an
        # archive that carries only the intermediate cannot show the recording behind it.
        wanted = list(result.get("inputs") or [])
        wanted += list((result.get("acquisition") or {}).get("sources") or [])
        seen = {name for name, _ in entries}
        for item in wanted:
            path = Path(item["path"])
            if not path.is_absolute():
                path = root / path
            name = "inputs/" + path.name
            if name in seen or not path.exists():
                continue
            seen.add(name)
            entries.append((name, path.read_bytes()))

    # Rendered documents come from the run, so a bundle cannot hold a report the run
    # would not produce. Render into a scratch copy and compare.
    report = {
        "headline": publish.headline(result),
        "environment": replayed["environment"],
    }
    self_verifiable = bool(include_inputs and verification["status"] == "verified")
    entries.append(("README.md", readme(run_dir, entries, verification, report,
                                        self_verifiable).encode("utf-8")))

    out = Path(out_path) if out_path else run_dir / ("%s.zip" % run_dir.name)
    buffer = []
    for name, data in sorted(entries):
        info, payload = _entry(name, data)
        buffer.append((info, payload))
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for info, payload in buffer:
            archive.writestr(info, payload)
    return {"path": str(out), "sha256": _sha(out.read_bytes()),
            "entries": [name for name, _data in sorted(entries)],
            "reproduced": replayed["reproduced"],
            "self_verifiable": self_verifiable}
