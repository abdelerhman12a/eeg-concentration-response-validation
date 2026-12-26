"""Render one audit run as a document a person can read.

Two outputs from the same data: Markdown for the repository and a single
self-contained HTML file with no external requests, so it opens offline, on a
phone, and in an air-gapped review machine.
"""
from __future__ import annotations

import html
import json
from pathlib import Path

STATUS_LABEL = {"pass": "PASS", "fail": "FAIL", "indeterminate": "INDETERMINATE"}

SCOPE = (
    "What this report establishes, and what it does not. It records what the harness measured "
    "on the data and model supplied: which falsification gates passed, which failed, which "
    "could not be decided, and why. It is a computational check of one model against one "
    "dataset. It is not a clinical validation, it is not a regulatory submission, and it does "
    "not establish that the model is biologically correct. The credibility matrix below is an "
    "evidence map in the style of ASME V&V 40 for the context of use written into this run, "
    "not an endorsement of that context of use by anyone."
)


def _fmt(value, digits=3):
    if isinstance(value, float):
        if value != value:
            return "n/a"
        return ("%%.%df" % digits) % value
    return str(value)


def status_cell(gate):
    """The status as the summary table shows it, with the interval caveat attached.

    A pass or fail that rests on a resampling interval is marked when the measurement does not
    support calling that interval a validated one at this unit count. The top table is what gets
    quoted; a caveat that lives only in a later section is a caveat nobody reads.
    """
    label = STATUS_LABEL.get(gate["status"], gate["status"])
    metrics = gate.get("metrics") or {}
    if metrics.get("decision_rests_on_interval") and not metrics.get("interval_validated", True):
        label += " (interval not validated)"
    return label


def _metric_lines(metrics, skip=("arms",)):
    """Sorted, so a report rendered from gates.json is the report the run wrote.

    gates.json is written with sorted keys; a renderer that followed insertion order would
    produce a different document from the same artefact, and verify could never compare the
    two. The document is a function of the artefact, not of the order it was built in."""
    out = []
    for key, value in sorted(metrics.items()):
        if key in skip or isinstance(value, (dict, list)):
            continue
        out.append("| %s | %s |" % (key.replace("_", " "), _fmt(value)))
    return out


def markdown(result, matrix, manifest=None):
    lines = []
    model = result.get("model", {})
    lines.append("# Audit run: %s" % model.get("name", "model"))
    lines.append("")
    lines.append("> %s" % SCOPE)
    lines.append("")
    counts = result.get("counts", {})
    withheld = result.get("verdict_withheld")
    if withheld:
        lines.append("**Verdict withheld: %s.** %s" % (
            withheld["reason"].replace("_", " ").upper(), withheld["statement"]))
        lines.append("")
        if withheld.get("shifts"):
            lines.append("Clock uncertainty %.3gs; per shift: %s." % (
                withheld.get("clock_uncertainty_seconds") or 0,
                ", ".join("%s moved %d, uncovered %d" % (shift, data["epochs_moved"],
                                                         data["uncovered_epochs"])
                          for shift, data in withheld["shifts"].items())))
            lines.append("")
    if result.get("clock_warning"):
        lines.append("Clock warning: %s" % result["clock_warning"]["statement"])
        lines.append("")
    lines.append("Cases submitted: %d, scored: %d, rejected: %d. Gates passed: %d of %d." % (
        counts.get("submitted", result.get("cases", 0)), result.get("cases", 0),
        counts.get("rejected", 0), result["summary"]["passed"], result["summary"]["gates"]))
    lines.append("")
    if withheld:
        lines.append("The gate outcomes below are what the harness measured; they are not a "
                     "verdict on the concentration-response question while the clock "
                     "sensitivity above stands.")
        lines.append("")
    lines.append("| Gate | Question | Status |")
    lines.append("|---|---|---|")
    for gate_id, gate in sorted(result["gates"].items()):
        lines.append("| %s | %s | %s |" % (gate_id, gate["question"], status_cell(gate)))
    lines.append("")
    for gate_id, gate in sorted(result["gates"].items()):
        lines.append("## %s: %s" % (gate_id, STATUS_LABEL.get(gate["status"], gate["status"])))
        lines.append("")
        lines.append(gate["question"])
        lines.append("")
        lines.append("| measurement | value |")
        lines.append("|---|---|")
        lines.extend(_metric_lines(gate["metrics"]))
        if "threshold" in gate and gate["threshold"]:
            lines.append("")
            lines.append("Threshold: `%s`" % json.dumps(gate["threshold"], sort_keys=True))
        if gate.get("reason"):
            lines.append("")
            lines.append("Why: %s" % gate["reason"])
        lines.append("")
    stability = result.get("stability")
    if stability:
        lines.append("## Stability")
        lines.append("")
        if stability.get("assessed"):
            lines.append(stability["statement"] + ".")
        else:
            lines.append("Not assessed: %s." % stability.get("reason"))
        joint = result.get("joint")
        if joint:
            lines.append("")
            lines.append(joint["statement"] + "." if joint.get("assessed")
                         else "Pairs not assessed: %s." % joint.get("reason"))
        lines.append("")
    if matrix:
        lines.append("## Credibility matrix")
        lines.append("")
        lines.append("**%s.** %s" % (matrix.get("headline", ""), matrix["framework"]))
        lines.append("")
        lines.append("| Factor | Assessment | Activity rigor | Gates passed | Evidence |")
        lines.append("|---|---|---|---|---|")
        for key, factor in matrix["factors"].items():
            ev = ", ".join("%s:%s" % (e["gate"], e["gate_outcome"]) for e in factor["evidence"]) or "none"
            rigor = factor["activity_rigor"]
            lines.append("| %s | %s | %s | %d of %d | %s |" % (
                factor["label"], factor["assessment_status"],
                "n/a" if rigor is None else rigor,
                factor["gates_passed"], factor["gates_total"], ev))
        lines.append("")
        lines.append("Evidence coverage: %d of %d. %s" % (
            matrix["coverage"]["achieved"], matrix["coverage"]["ceiling"], matrix["coverage"]["note"]))
        lines.append("")
        if matrix["boundary"]["statements"]:
            lines.append("### Validity boundary this run establishes")
            lines.append("")
            for statement in matrix["boundary"]["statements"]:
                lines.append("- %s" % statement)
            lines.append("")
    if manifest:
        lines.append("## Provenance")
        lines.append("")
        lines.append("- run id: `%s`" % manifest.get("run_id"))
        lines.append("- created: %s" % manifest.get("created_utc"))
        lines.append("- code: `%s`" % (manifest.get("code", {}).get("git_commit") or "not a git checkout"))
        lines.append("- python: %s" % manifest.get("environment", {}).get("python"))
        for item in manifest.get("inputs", []):
            lines.append("- input `%s` sha256 `%s`" % (item["path"], item["sha256"][:16]))
        # Output hashes are not printed here: a document cannot record its own hash, so the
        # report would either be stale or unrenderable. manifest.json lists every output hash.
        lines.append("")
    return "\n".join(lines) + "\n"


CSS = """
:root { color-scheme: light dark; }
body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif;
       margin: 0 auto; max-width: 46rem; padding: 1.5rem; line-height: 1.5; }
h1 { font-size: 1.5rem; margin: 0 0 .5rem; }
h2 { font-size: 1.1rem; margin: 1.75rem 0 .4rem; }
table { border-collapse: collapse; width: 100%; margin: .5rem 0 1rem; font-size: .92rem; }
th, td { text-align: left; padding: .35rem .5rem; border-bottom: 1px solid rgba(128,128,128,.35); }
.pass { color: #0a7a34; font-weight: 600; }
.fail { color: #b3261e; font-weight: 600; }
.indeterminate { color: #8a6d00; font-weight: 600; }
code { font-size: .88em; }
footer { margin-top: 2rem; font-size: .85rem; opacity: .75; }
@media print { body { max-width: none; padding: 0; } h2 { break-after: avoid; } table { break-inside: avoid; } }
"""


def html_document(result, matrix, manifest=None, title=None):
    model = result.get("model", {})
    title = title or ("Audit run: %s" % model.get("name", "model"))
    parts = ["<!doctype html>", '<html lang="en"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             "<title>%s</title>" % html.escape(title),
             "<style>%s</style>" % CSS, "</head><body>",
             "<h1>%s</h1>" % html.escape(title),
             "<p class=\"scope\">%s</p>" % html.escape(SCOPE),
             "%s" % (('<p class="withheld"><strong>Verdict withheld: %s.</strong> %s</p>' % (
                 html.escape(result["verdict_withheld"]["reason"].replace("_", " ").upper()),
                 html.escape(result["verdict_withheld"]["statement"])))
                 if result.get("verdict_withheld") else ""),
             "<p>Cases submitted: %d, scored: %d, rejected: %d. Gates passed: %d of %d.</p>" % (
                 result.get("counts", {}).get("submitted", result.get("cases", 0)),
                 result.get("cases", 0), result.get("counts", {}).get("rejected", 0),
                 result["summary"]["passed"], result["summary"]["gates"]),
             "<table><tr><th>Gate</th><th>Question</th><th>Status</th></tr>"]
    for gate_id, gate in sorted(result["gates"].items()):
        parts.append("<tr><td>%s</td><td>%s</td><td class=\"%s\">%s</td></tr>" % (
            html.escape(gate_id), html.escape(gate["question"]),
            gate["status"], html.escape(status_cell(gate))))
    parts.append("</table>")
    for gate_id, gate in sorted(result["gates"].items()):
        parts.append("<h2>%s: %s</h2>" % (html.escape(gate_id), STATUS_LABEL.get(gate["status"], gate["status"])))
        parts.append("<p>%s</p>" % html.escape(gate["question"]))
        parts.append("<table><tr><th>measurement</th><th>value</th></tr>")
        for line in _metric_lines(gate["metrics"]):
            cells = [c.strip() for c in line.strip("|").split("|")]
            parts.append("<tr><td>%s</td><td>%s</td></tr>" % (html.escape(cells[0]), html.escape(cells[1])))
        parts.append("</table>")
        if gate.get("threshold"):
            parts.append("<p><code>%s</code></p>" % html.escape(json.dumps(gate["threshold"], sort_keys=True)))
        if gate.get("reason"):
            parts.append("<p>Why: %s</p>" % html.escape(gate["reason"]))
    stability = result.get("stability")
    if stability:
        parts.append("<h2>Stability</h2>")
        parts.append("<p>%s</p>" % html.escape(
            stability["statement"] + "." if stability.get("assessed")
            else "Not assessed: %s." % stability.get("reason")))
        joint = result.get("joint")
        if joint:
            parts.append("<p>%s</p>" % html.escape(
                joint["statement"] + "." if joint.get("assessed")
                else "Pairs not assessed: %s." % joint.get("reason")))
    if matrix:
        parts.append("<h2>Credibility matrix</h2>")
        parts.append("<p>%s</p>" % html.escape(matrix["framework"]))
        parts.append("<table><tr><th>Factor</th><th>Assessment</th><th>Activity rigor</th><th>Gates passed</th><th>Evidence</th></tr>")
        for factor in matrix["factors"].values():
            ev = ", ".join("%s:%s" % (e["gate"], e["gate_outcome"]) for e in factor["evidence"]) or "none"
            rigor = factor["activity_rigor"]
            parts.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%d of %d</td><td>%s</td></tr>" % (
                html.escape(factor["label"]), html.escape(factor["assessment_status"]),
                "n/a" if rigor is None else rigor, factor["gates_passed"], factor["gates_total"], html.escape(ev)))
        parts.append("</table>")
        parts.append("<p>Evidence coverage: %d of %d. %s</p>" % (
            matrix["coverage"]["achieved"], matrix["coverage"]["ceiling"], html.escape(matrix["coverage"]["note"])))
        if matrix["boundary"]["statements"]:
            parts.append("<h2>Validity boundary this run establishes</h2><ul>")
            for statement in matrix["boundary"]["statements"]:
                parts.append("<li>%s</li>" % html.escape(statement))
            parts.append("</ul>")
    if manifest:
        parts.append("<h2>Provenance</h2><ul>")
        parts.append("<li>run id <code>%s</code></li>" % html.escape(str(manifest.get("run_id"))))
        parts.append("<li>created %s</li>" % html.escape(str(manifest.get("created_utc"))))
        parts.append("<li>code <code>%s</code></li>" % html.escape(str(manifest.get("code", {}).get("git_commit") or "not a git checkout")))
        # No output hashes here: a document cannot record its own hash. See manifest.json.
        parts.append("</ul>")
    parts.append("<footer>Generated by cnseeg-audit. Engineering evidence, not a clinical or regulatory claim.</footer>")
    parts.append("</body></html>")
    return "\n".join(parts)


def write_all(result, matrix, manifest, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = {}
    paths["gates"] = out / "gates.json"
    paths["gates"].write_text(json.dumps(result, indent=2, sort_keys=True, default=_default) + "\n")
    paths["matrix"] = out / "credibility_matrix.json"
    paths["matrix"].write_text(json.dumps(matrix, indent=2, sort_keys=True, default=_default) + "\n")
    paths["markdown"] = out / "report.md"
    paths["markdown"].write_text(markdown(result, matrix, manifest))
    paths["html"] = out / "report.html"
    paths["html"].write_text(html_document(result, matrix, manifest))
    if manifest is not None:
        paths["manifest"] = out / "manifest.json"
        paths["manifest"].write_text(json.dumps(manifest, indent=2, sort_keys=True, default=_default) + "\n")
    return {k: str(v) for k, v in paths.items()}


def _default(obj):
    try:
        import numpy as np
        if isinstance(obj, (np.floating,)):
            return float(obj)
        if isinstance(obj, (np.integer,)):
            return int(obj)
        if isinstance(obj, np.ndarray):
            return obj.tolist()
    except ImportError:
        pass
    return str(obj)
