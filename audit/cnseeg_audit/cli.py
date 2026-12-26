"""Command line entry point for cnseeg-audit."""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path

from . import __version__, bundle, cohort, doctor, dosing, edf, gates, manifest, models, publish, report, runschema, spectral, synthetic, vv40, verify


def capabilities():
    """What this build does, in a form a pipeline can pin and compare.

    Every entry is derived from the code that does the work, not written here twice:
    a list maintained by hand is a promise the code can quietly stop keeping.
    """
    from . import dosing, edf, spectral
    return {
        "name": "cnseeg-audit",
        "version": __version__,
        "run_schema_versions": list(runschema.SUPPORTED_VERSIONS),
        "run_schema_written": runschema.SCHEMA_VERSION,
        "gates": sorted(gates.GATE_IDS),
        "bands": {name: list(band) for name, band in sorted(spectral.BANDS.items())},
        "spectral_settings": {"window": "hann", "segment_seconds": spectral.SEGMENT_SECONDS,
                              "overlap": spectral.OVERLAP},
        "units_understood": sorted(edf.UNIT_TO_MICROVOLTS),
        "epoch_table_columns": ["case_id", "t", "ce", "observed", "artifact"],
        "concentration_source": dosing.INTERPOLATED_NOTE,
        "verdicts": sorted(publish.VERDICTS),
        "refuses": [
            "a truncated or unclosed EDF, an EDF+D recording, a channel it cannot scale",
            "a dosing record that does not cover the recording, or that goes backwards",
            "a band past Nyquist for the channel's sampling rate",
            "a prediction export with a missing, duplicated or shifted epoch",
            "a cohort whose cases were measured differently, or one recording under two ids",
            "a run whose schema version it does not know",
            "a run whose inputs no longer match their recorded hashes",
            "a report or bundle claiming more than the run established",
        ],
    }


def build_parser():
    parser = argparse.ArgumentParser(
        prog="cnseeg-audit",
        description="Bring-your-own-data audit harness for EEG drug-effect models.",
    )
    parser.add_argument("--version", action="version", version="cnseeg-audit %s" % __version__)
    sub = parser.add_subparsers(dest="command")

    version = sub.add_parser("version", help="print the harness version")
    version.add_argument("--json", action="store_true", help="emit JSON")

    demo = sub.add_parser("demo", help="run every gate on the synthetic benchmark and write a report")
    demo.add_argument("--out", default="runs/demo", help="output directory")
    demo.add_argument("--seed", type=int, default=42, help="benchmark seed")
    demo.add_argument("--cases", type=int, default=6, help="cases per arm")
    demo.add_argument("--epochs", type=int, default=400, help="epochs per case")
    demo.add_argument("--amplitude", type=float, default=6.0,
                      help="amplitude of the model under audit (a sign flip is a useful negative control)")
    demo.add_argument("--json", action="store_true", help="print the result set as JSON")

    run = sub.add_parser("run", help="audit a customer epoch table and a customer model")
    run.add_argument("--data", required=True, help="epoch table CSV (see SPEC.md)")
    run.add_argument("--predictions", help="CSV of model predictions: case_id, prediction")
    run.add_argument("--amplitude", type=float, default=None,
                     help="instead of --predictions, audit a built-in Emax model with this amplitude")
    run.add_argument("--ec50", type=float, default=1.8, help="EC50 for the built-in Emax model")
    run.add_argument("--hill", type=float, default=2.5, help="Hill coefficient for the built-in Emax model")
    run.add_argument("--threshold", type=float, default=None,
                     help="maintenance threshold in concentration units per epoch, from the customer's own epoch length")
    run.add_argument("--provenance", choices=("synthetic", "customer"), default="synthetic",
                     help="what the data is: 'customer' must be declared, it is never inferred from the run path")
    run.add_argument("--sweep", default=None,
                     help="a sweep --json report: the gate answer at each offset")
    run.add_argument("--clock-uncertainty", type=float, default=None, metavar="SECONDS",
                     help="how far the dosing clock may be off; 0 is an assertion that it is exact")
    run.add_argument("--time-tolerance", type=float, default=None,
                     help="seconds of slack when matching a time-keyed prediction export "
                          "(default: half the export's own median spacing)")
    run.add_argument("--context", default=None,
                     help="the acquisition context written by 'epochs' (a .context.json file)")
    run.add_argument("--out", default="runs/audit", help="output directory")
    run.add_argument("--json", action="store_true", help="print the result set as JSON")

    render = sub.add_parser("render", help="render an existing run directory as Markdown and HTML")
    render.add_argument("--run-dir", required=True, help="a directory holding gates.json, written by demo or run")
    render.add_argument("--out-dir", default=None, help="where to write (default: the run directory)")
    render.add_argument("--no-verify-inputs", dest="verify_inputs", action="store_false",
                        help="skip re-hashing the files the run recorded")
    render.add_argument("--json", action="store_true", help="print the written paths as JSON")

    verify_cmd = sub.add_parser("verify", help="re-execute a run and compare it to what it recorded")
    verify_cmd.add_argument("--run-dir", required=True, help="a directory holding gates.json")
    verify_cmd.add_argument("--inputs-dir", default=None,
                            help="where the run's input files are now, if they moved")
    verify_cmd.add_argument("--json", action="store_true", help="print the comparison as JSON")

    bundle_cmd = sub.add_parser("bundle", help="write one deterministic archive a reviewer can check")
    bundle_cmd.add_argument("--run-dir", required=True, help="a directory holding gates.json")
    bundle_cmd.add_argument("--out", default=None, help="where to write the zip")
    bundle_cmd.add_argument("--include-inputs", action="store_true",
                            help="put the input files in the archive so a reviewer can re-execute")
    bundle_cmd.add_argument("--json", action="store_true", help="print the result as JSON")

    edf_cmd = sub.add_parser("edf", help="report what an EDF/EDF+ file contains, and what the harness cannot do with it")
    edf_cmd.add_argument("--file", required=True, help="an EDF or EDF+ file")
    edf_cmd.add_argument("--channel", default=None, help="report one channel's samples as well")
    edf_cmd.add_argument("--json", action="store_true", help="print the description as JSON")

    epochs_cmd = sub.add_parser("epochs", help="build an epoch table from a recording and a dosing record")
    epochs_cmd.add_argument("--file", default=None, help="an EDF or EDF+ file")
    epochs_cmd.add_argument("--channel", default=None, help="the channel to measure")
    epochs_cmd.add_argument("--dosing", default=None, help="dosing CSV: time and concentration")
    epochs_cmd.add_argument("--cohort", default=None,
                            help="a cohort manifest (JSON or CSV) naming each case, its recording, "
                                 "channel and dosing file, instead of --file/--channel/--dosing")
    epochs_cmd.add_argument("--epoch-seconds", type=float, default=4.0, help="epoch length")
    epochs_cmd.add_argument("--case-id", default=None, help="case id for the table (default: file stem)")
    epochs_cmd.add_argument("--allow-tail", action="store_true",
                            help="drop samples that do not fill a whole epoch, deliberately")
    epochs_cmd.add_argument("--max-gap-seconds", type=float, default=None,
                            help="refuse to interpolate across a dosing gap longer than this; "
                                 "by default a gap is interpolated across and the table says so")
    epochs_cmd.add_argument("--microvolts", action="store_true",
                            help="convert a channel given in mV or V to microvolts before measuring")
    epochs_cmd.add_argument("--band", default=None,
                            help="measure this band instead of broadband amplitude (%s)"
                                 % ", ".join(sorted(spectral.BANDS)))
    epochs_cmd.add_argument("--relative", action="store_true",
                            help="with --band, measure the band's share of total power")
    epochs_cmd.add_argument("--out", required=True, help="where to write the epoch table")
    epochs_cmd.add_argument("--clock-uncertainty", type=float, default=None, metavar="SECONDS",
                            help="how far the dosing clock may be off; reports what that would move")
    epochs_cmd.add_argument("--json", action="store_true", help="print a summary as JSON")

    sweep_cmd = sub.add_parser("sweep", help="re-run the gates at every clock offset the customer allows")
    sweep_cmd.add_argument("--file", required=True, help="an EDF or EDF+ file")
    sweep_cmd.add_argument("--channel", required=True)
    sweep_cmd.add_argument("--dosing", required=True, help="dosing CSV: time and concentration")
    sweep_cmd.add_argument("--predictions", required=True, help="a prediction export")
    sweep_cmd.add_argument("--clock-uncertainty", type=float, required=True, metavar="SECONDS")
    sweep_cmd.add_argument("--epoch-seconds", type=float, default=4.0)
    sweep_cmd.add_argument("--band", default=None)
    sweep_cmd.add_argument("--microvolts", action="store_true")
    sweep_cmd.add_argument("--json", action="store_true")
    doctor_cmd = sub.add_parser("doctor", help="say what a run would refuse, without writing anything")
    doctor_cmd.add_argument("--out", default=None,
                            help="the path the run would write, to check it could be written")
    doctor_cmd.add_argument("--out-is-dir", action="store_true",
                            help="the output is a directory the run would write into")
    doctor_cmd.add_argument("--file", default=None, help="an EDF or EDF+ file")
    doctor_cmd.add_argument("--channel", default=None, help="the channel to measure")
    doctor_cmd.add_argument("--dosing", default=None, help="dosing CSV: time and concentration")
    doctor_cmd.add_argument("--predictions", default=None, help="a prediction export")
    doctor_cmd.add_argument("--cohort", default=None, help="a cohort manifest instead of one recording")
    doctor_cmd.add_argument("--epoch-seconds", type=float, default=4.0)
    doctor_cmd.add_argument("--band", default=None)
    doctor_cmd.add_argument("--microvolts", action="store_true")
    doctor_cmd.add_argument("--json", action="store_true")

    example = sub.add_parser("example", help="write a worked customer dataset: an epoch table and two prediction exports")
    example.add_argument("--out", default="examples/customer", help="directory to write into")
    example.add_argument("--seed", type=int, default=7, help="generator seed")
    example.add_argument("--cases", type=int, default=6, help="how many cases")
    example.add_argument("--epochs", type=int, default=400, help="epochs per case")

    return parser


def _example(args):
    """Write the files a customer hands over, so the documented flow can be
    reproduced with no data and no account."""
    out = Path(args.out)
    refused = _refuse_unwritable(out, out_is_dir=True)
    if refused:
        return refused
    out.mkdir(parents=True, exist_ok=True)
    cases = synthetic.generate_arm(seed=args.seed, share=0.51, n_cases=args.cases, epochs=args.epochs)

    epochs = out / "epochs.csv"
    lines = ["case_id,t,ce,observed,artifact"]
    for case in cases:
        for i in range(len(case["t"])):
            lines.append("%s,%.3f,%.6f,%.6f,%d" % (case["case_id"], case["t"][i], case["ce"][i],
                                                    case["observed"][i], int(case["artifact"][i])))
    epochs.write_text("\n".join(lines) + "\n")

    good = models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0)
    # The negative example is a sign flip, not a lag: an 8-epoch lag on this slow
    # concentration ramp barely moves the response and still passes, which is a
    # fact worth knowing rather than a failing worth shipping in a README.
    inverted = models.EmaxModel(ec50=1.8, hill=2.5, amp=-6.0)
    for name, model in (("predictions.csv", good), ("predictions_inverted.csv", inverted)):
        rows = ["case_id,prediction"]
        for case in cases:
            for value in model.predict(case["ce"], case_id=case["case_id"]):
                rows.append("%s,%.6f" % (case["case_id"], value))
        (out / name).write_text("\n".join(rows) + "\n")

    (out / "SYNTHETIC.json").write_text(json.dumps({
        "synthetic": True,
        "generator": "cnseeg-audit example",
        "seed": args.seed,
        "cases": args.cases,
        "epochs": args.epochs,
        "note": "this table was generated by the harness, not supplied by a customer",
    }, indent=2) + "\n")

    print("wrote %s, %s and %s" % (epochs, out / "predictions.csv", out / "predictions_inverted.csv"))
    return 0


def _refuse_unwritable(out, out_is_dir=False, inputs=()):
    """Return an exit code when the output path would not take the result, else None.

    The doctor and the run call this one function, so they cannot disagree about
    whether an output path would take a result.
    """
    problem = doctor.output_problem(out, out_is_dir=out_is_dir, inputs=inputs)
    if problem:
        print(problem, file=sys.stderr)
        return 2
    return None


def _demo(args):
    benchmark = synthetic.generate_benchmark(seed=args.seed, n_cases=args.cases, epochs=args.epochs)
    cases = benchmark[synthetic.ARMS[0]]
    model = models.EmaxModel(ec50=1.8, hill=2.5, amp=args.amplitude)
    result = gates.run_all(cases, model, benchmark=benchmark, synthetic_only=True, with_stability=True)
    matrix = vv40.build_matrix(result)

    out = Path(args.out)
    refused = _refuse_unwritable(out, out_is_dir=True)
    if refused:
        return refused
    out.mkdir(parents=True, exist_ok=True)
    run_id = "demo-%s" % uuid.uuid4().hex[:12]
    config = {"seed": args.seed, "cases": args.cases, "epochs": args.epochs,
              "amplitude": args.amplitude, "arms": list(synthetic.ARMS)}

    # The manifest is built once, before anything is written, so the timestamp in the report is
    # the timestamp in manifest.json and the report can be re-rendered from it. Output hashes
    # are added afterwards, to the manifest only: a document cannot record its own hash.
    built = manifest.build(run_id, sys.argv, config, inputs=[], outputs=[], root=Path.cwd())
    paths = report.write_all(result, matrix, built, out)
    final = manifest.build(run_id, sys.argv, config, inputs=[],
                           outputs=[p for k, p in paths.items() if k != "manifest"],
                           root=Path.cwd())
    final["created_utc"] = built.get("created_utc")
    manifest.write(final, out / "manifest.json")
    paths["manifest"] = str(out / "manifest.json")

    if args.json:
        print(json.dumps({"run_id": run_id, "summary": result["summary"], "paths": paths}, indent=2))
    else:
        print("cnseeg-audit demo: %d of %d gates passed" % (result["summary"]["passed"], result["summary"]["gates"]))
        for gate_id, gate in result["gates"].items():
            print("  %-20s %s" % (gate_id, gate["status"].upper()))
        print("written to %s" % out)
    return exit_code_for(result)


# What a finished run exits with. A run whose gates are not all decided is not a pass: a CI job
# reads the status code, not the reasons, and "no failures" once read as "release".
EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_REFUSED = 2
EXIT_WITHHELD = 3
EXIT_INDETERMINATE = 4
EXIT_INTERNAL = 70


def run_state(result, rejected=0):
    """The one statement of what this run is, from which every output is derived.

    The exit code, the summary block and the terminal line used to be built separately, so a run
    could describe itself three ways. This is the only place that decides.
    """
    if result.get("verdict_withheld"):
        return "withheld", EXIT_WITHHELD
    counts = result.get("counts") or {}
    submitted, scored = counts.get("submitted"), counts.get("scored")
    if submitted and scored == 0 and rejected and len(rejected) == submitted:
        # Every case was refused before a gate saw it. A run that scored no rows for any other
        # reason - every epoch masked out, say - was judged and has an undecided answer, which
        # is a different statement from "your table was refused".
        return "refused", EXIT_REFUSED
    if rejected:
        return "failed", EXIT_FAIL
    if result["summary"]["failed"]:
        return "failed", EXIT_FAIL
    if result["summary"].get("indeterminate"):
        return "undecided", EXIT_INDETERMINATE
    return "passed", EXIT_PASS


def exit_code_for(result):
    """The exit status a run's own numbers justify."""
    if result.get("verdict_withheld"):
        return EXIT_WITHHELD
    summary = result["summary"]
    if summary["failed"]:
        return EXIT_FAIL
    if summary.get("indeterminate"):
        return EXIT_INDETERMINATE
    return EXIT_PASS


REFUSAL_MARKER = "refused.json"
SUPERSEDED_DIR = "superseded-by-refusal"
RUN_ARTEFACTS = ("gates.json", "credibility_matrix.json", "report.md", "report.html",
                 "manifest.json")


def _record_refusal(out, reason, data=None):
    """Say, in the output directory, that this run was refused and what is still sitting there.

    A refused table used to return before the output directory was touched, so a directory that
    held a passing run from yesterday still held it, with nothing to say the new input never
    reached a gate. The next person to open that folder reads yesterday's pass as today's.
    """
    path = Path(out)
    if not path.is_dir():
        return []
    stale = sorted(p.name for p in path.iterdir() if p.name in RUN_ARTEFACTS)
    moved = []
    aside_rel = None
    if stale:
        # Naming a stale pass in a marker is not enough: CI and reviewers open gates.json and
        # report.md, not the marker. The earlier run's files are moved aside, not deleted, so a
        # reader cannot pick up yesterday's verdict at today's path. Each refusal gets its own
        # folder: a fixed one would overwrite the first quarantine on a third use, or nest.
        import datetime as _dt
        stamp = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        aside = path / SUPERSEDED_DIR / stamp
        suffix = 1
        while aside.exists():
            suffix += 1
            aside = path / SUPERSEDED_DIR / ("%s-%d" % (stamp, suffix))
        aside.mkdir(parents=True)
        aside_rel = aside.relative_to(path).as_posix()
        for name in stale:
            try:
                (path / name).replace(aside / name)
                moved.append(name)
            except OSError:
                pass
    payload = {"state": "refused", "exit_code": EXIT_REFUSED, "reason": reason,
               "data": str(data) if data else None, "stale_artefacts": stale,
               "superseded_dir": aside_rel if moved else None,
               "moved_aside": moved,
               "statement": ("this run was refused before any gate ran; anything an earlier run "
                             "left here has been moved to %s and does not describe this input"
                             % aside_rel if moved else
                             "this run was refused before any gate ran")}
    try:
        (path / REFUSAL_MARKER).write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    except OSError:
        return stale
    return stale


def _run(args):
    from . import adapters, schema

    if not args.predictions and args.amplitude is None:
        raise SystemExit("give --predictions or --amplitude: an audit needs a model to audit")

    # A table the harness generated is not customer data, whatever the caller
    # declares. The marker next to the data wins over --provenance, because the
    # alternative is an artefact that presents a self-made example as evidence.
    marker = Path(args.data).resolve().parent / "SYNTHETIC.json"
    forced_synthetic = False
    if marker.exists():
        try:
            forced_synthetic = bool(json.loads(marker.read_text()).get("synthetic"))
        except (OSError, ValueError):
            forced_synthetic = True
        if forced_synthetic and args.provenance == "customer":
            print("note: %s is marked synthetic, so the run is recorded as synthetic evidence" % marker)
            args.provenance = "synthetic"

    try:
        cases = adapters.load_cases(args.data)
    except (ValueError, OSError) as exc:
        # A customer's first table is where this tool meets real data: a raw traceback
        # tells them the software broke, when what happened is that their file said
        # something the harness will not guess at.
        print(str(exc), file=sys.stderr)
        stale = _record_refusal(args.out, str(exc), args.data)
        if stale:
            print("not judged: input refused; %s still holds %s from an earlier run"
                  % (args.out, ", ".join(stale)), file=sys.stderr)
        return EXIT_REFUSED
    submitted = len(cases)
    if args.predictions:
        # A time column means the export is keyed by time, so it is matched by time.
        # Pairing it by row order is how an offset or re-sorted export becomes a
        # plausible wrong number.
        header = next(iter(__import__("csv").DictReader(open(args.predictions, newline="",
                                                              encoding="utf-8-sig"))), {}) or {}
        keys = {key.strip().lower() for key in header}
        if keys & set(adapters.TIME_COLUMNS):
            try:
                model = adapters.TimeKeyedPredictionModel(
                    args.predictions, tolerance=args.time_tolerance)
            except ValueError as exc:
                print(str(exc), file=sys.stderr)
                stale = _record_refusal(args.out, str(exc), args.predictions)
                if stale:
                    print("not judged: input refused; %s still holds %s from an earlier run"
                          % (args.out, ", ".join(stale)), file=sys.stderr)
                return EXIT_REFUSED
            print("note: %s is keyed by time, so predictions are matched to epochs by timestamp "
                  "within %gs, not by row order" % (args.predictions, model.tolerance))
        else:
            model = adapters.CsvPredictionModel(args.predictions)
    else:
        model = models.EmaxModel(ec50=args.ec50, hill=args.hill, amp=args.amplitude)

    accepted, rejected = [], []
    for case in cases:
        problems = schema.validate_case(case)
        if not problems and isinstance(model, adapters.TimeKeyedPredictionModel):
            try:
                model.bind(case["case_id"], case["t"])
            except ValueError as exc:
                problems = [str(exc)]
        if not problems and isinstance(model, adapters.CsvPredictionModel):
            if not model.covers(case["case_id"], len(case["t"])):
                problems = ["%s: no prediction for every epoch of this case" % case["case_id"]]
        if problems:
            rejected.append({"case_id": case.get("case_id"), "problems": problems})
        else:
            accepted.append(case)
    if not accepted:
        reason = "every case was rejected:\n- " + "\n- ".join(
            "%s: %s" % (r["case_id"], "; ".join(r["problems"])) for r in rejected)
        print(reason, file=sys.stderr)
        stale = _record_refusal(args.out, reason, args.data)
        if stale:
            print("not judged: input refused; %s still holds %s from an earlier run"
                  % (args.out, ", ".join(stale)), file=sys.stderr)
        return EXIT_REFUSED

    if isinstance(model, adapters.TimeKeyedPredictionModel):
        residual = model.describe()["max_alignment_residual_seconds"]
        if residual is not None:
            print("note: every epoch was matched; the largest gap between an epoch and its "
                  "prediction was %.6fs" % residual)

    cfg = {}
    if args.threshold is not None:
        cfg["maintenance_threshold"] = args.threshold
    result = gates.run_all(accepted, model, cfg=cfg or None,
                           synthetic_only=(args.provenance == "synthetic"),
                           with_stability=True)
    matrix = vv40.build_matrix(result)

    out = Path(args.out)
    refused = _refuse_unwritable(out, out_is_dir=True)
    if refused:
        return refused
    out.mkdir(parents=True, exist_ok=True)
    run_id = "audit-%s" % uuid.uuid4().hex[:12]
    config = {"data": args.data, "predictions": args.predictions, "threshold": args.threshold,
              "provenance": args.provenance, "cases_submitted": submitted,
              "cases_accepted": len(accepted), "cases_rejected": len(rejected)}
    inputs = [args.data] + ([args.predictions] if args.predictions else [])
    # Record what the run read, so a later render can tell whether the data moved.
    acquisition = None
    if getattr(args, "context", None):
        acquisition = json.loads(Path(args.context).read_text())
    runschema.annotate(result, acquisition=acquisition, inputs=[{"path": str(Path(p).resolve()),
                                        "sha256": runschema.sha256_file(p)}
                                       for p in inputs])
    sweep_report = None
    if getattr(args, "sweep", None):
        sweep_report = json.loads(Path(args.sweep).read_text())
    runschema.withhold_for_clock(result, acquisition,
                                 asserted=getattr(args, "clock_uncertainty", None),
                                 sweep=sweep_report)
    state, code = run_state(result, rejected)
    result["summary"]["state"] = state
    result["summary"]["exit_code"] = code
    extra = {"rejected_cases": rejected}
    built = manifest.build(run_id, sys.argv, config, inputs=inputs, outputs=[],
                           root=Path.cwd(), extra=extra)
    paths = report.write_all(result, matrix, built, out)
    final = manifest.build(run_id, sys.argv, config, inputs=inputs,
                           outputs=[p for k, p in paths.items() if k != "manifest"],
                           root=Path.cwd(), extra=extra)
    final["created_utc"] = built.get("created_utc")
    manifest.write(final, out / "manifest.json")
    paths["manifest"] = str(out / "manifest.json")

    if args.json:
        print(json.dumps({"run_id": run_id, "summary": result["summary"],
                          "cases": result["cases"], "rejected": rejected, "paths": paths}, indent=2))
    else:
        print("cnseeg-audit run: %d submitted, %d scored, %d rejected"
              % (submitted, result["cases"], len(rejected)))
        for rejection in rejected:
            print("  rejected %s: %s" % (rejection["case_id"], "; ".join(rejection["problems"])))
        for gate_id, gate in result["gates"].items():
            print("  %-20s %s" % (gate_id, gate["status"].upper()))
        if result.get("verdict_withheld"):
            print("  verdict withheld: %s" % result["verdict_withheld"]["reason"])
        print("  run state: %s (exit %d)" % (result["summary"]["state"],
                                             result["summary"]["exit_code"]))
        print("written to %s" % out)
    if code == EXIT_REFUSED and not args.json:
        print("not judged: input refused")
    return code


def _sweep(args):
    from . import sweep as sweep_module

    try:
        report = sweep_module.sweep(args.file, args.channel, args.dosing, args.predictions,
                                    args.clock_uncertainty, epoch_seconds=args.epoch_seconds,
                                    band=args.band, microvolts=args.microvolts)
    except (edf.EdfError, dosing.DosingError, spectral.SpectralError, OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        gate_ids = sorted(report["baseline"] or {})
        print("cnseeg-audit sweep: clock uncertainty %gs, shifts %s"
              % (report["clock_uncertainty_seconds"],
                 ", ".join(sorted(report["shifts"], key=float))))
        for shift, answer in sorted(report["shifts"].items(), key=lambda item: float(item[0])):
            if "refused" in answer:
                print("  %-5s refused: %s" % (shift, answer["refused"]))
                continue
            print("  %-5s %s" % (shift, "  ".join("%s=%s" % (gate_id, answer["gates"][gate_id])
                                                  for gate_id in gate_ids)))
        if report["sensitive"]:
            print("  the answer changes at %s: no single alignment of the clocks can carry "
                  "a verdict" % ", ".join(sorted(report["differing_shifts"], key=float)))
        else:
            print("  every shift gives the same answer, so the uncertainty costs nothing here")
    return 3 if report["sensitive"] else 0


def _doctor(args):
    report = doctor.check(file=args.file, channel=args.channel, dosing_path=args.dosing,
                          predictions=args.predictions, cohort_path=args.cohort,
                          epoch_seconds=args.epoch_seconds, band=args.band,
                          microvolts=args.microvolts, out=args.out,
                          out_is_dir=args.out_is_dir,
                          inputs=(args.file, args.dosing, args.predictions, args.cohort))
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        if report["ok"]:
            print("cnseeg-audit doctor: these inputs and settings would be accepted")
        else:
            print("cnseeg-audit doctor: this run would fail")
        for note in report["notes"]:
            print("  %s: %s" % (note["state"], note["text"]))
        for problem in report["problems"]:
            print("  fail: %s" % problem)
    return 0 if report["ok"] else 1


def _epochs(args):
    if args.cohort:
        return _epochs_cohort(args)
    if not (args.file and args.channel and args.dosing):
        print("give --file, --channel and --dosing, or --cohort", file=sys.stderr)
        return 2
    if getattr(args, "clock_uncertainty", None) is not None and args.cohort:
        print("--clock-uncertainty needs a single recording and a dosing file; a cohort "
              "manifest is not supported with it", file=sys.stderr)
        return 2
    refused = _refuse_unwritable(args.out, inputs=(args.file, args.dosing,
                                                   getattr(args, "predictions", None)))
    if refused:
        return refused
    try:
        data = edf.read_channel(args.file, args.channel, microvolts=args.microvolts)
        points = dosing.read_dosing(args.dosing)
        rows = dosing.build_epochs(
            data["samples"], data["sampling_rate_hz"], points, args.epoch_seconds,
            args.case_id or Path(args.file).stem, allow_tail=args.allow_tail,
            max_gap_seconds=args.max_gap_seconds, band=args.band, relative=args.relative)
    except (edf.EdfError, dosing.DosingError, spectral.SpectralError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    timing = None
    if getattr(args, "clock_uncertainty", None) is not None:
        try:
            timing = dosing.timing_sensitivity(rows, points, args.clock_uncertainty)
        except dosing.DosingError as exc:
            print(str(exc), file=sys.stderr)
            return 2
    path = dosing.write_table(rows, args.out)
    context_path = Path(str(args.out) + ".context.json")
    context = dosing.acquisition_context(data, band=args.band, relative=args.relative,
                                         epoch_seconds=args.epoch_seconds,
                                         sources=[
                                             {"role": "recording", "path": str(Path(args.file).resolve()),
                                              "sha256": runschema.sha256_file(args.file)},
                                             {"role": "dosing", "path": str(Path(args.dosing).resolve()),
                                              "sha256": runschema.sha256_file(args.dosing)},
                                         ])
    context["timing"] = timing or {"stated": False}
    context_path.write_text(json.dumps(context, indent=2, sort_keys=True) + "\n")
    dropped = 0.0
    if args.allow_tail:
        per_epoch = int(round(data["sampling_rate_hz"] * args.epoch_seconds))
        dropped = (len(data["samples"]) - len(rows) * per_epoch) / data["sampling_rate_hz"]
    summary = {
        "table": str(path),
        "case_id": rows[0]["case_id"],
        "epochs": len(rows),
        "epoch_seconds": args.epoch_seconds,
        "flagged_artifacts": sum(1 for row in rows if row["artifact"]),
        "ce_range": [min(row["ce"] for row in rows), max(row["ce"] for row in rows)],
        "concentration_note": dosing.INTERPOLATED_NOTE,
        "dropped_tail_seconds": round(dropped, 6),
        "context": str(context_path),
        "measure": ("%s%s band power" % ("relative " if args.relative else "", args.band)
                    if args.band else "broadband RMS amplitude"),
    }
    if args.json:
        print(json.dumps(summary, indent=2, sort_keys=True))
    else:
        print("cnseeg-audit epochs: %d epochs of %gs written to %s" % (
            len(rows), args.epoch_seconds, path))
        print("  %d flagged as artifact; concentration %.4g to %.4g" % (
            summary["flagged_artifacts"], summary["ce_range"][0], summary["ce_range"][1]))
        if summary["dropped_tail_seconds"]:
            print("  dropped %.3fs that did not fill a whole epoch, because --allow-tail was given"
                  % summary["dropped_tail_seconds"])
        print("  acquisition context written to %s" % context_path)
    if timing:
        print("  clock uncertainty %gs: %s" % (
            timing["clock_uncertainty_seconds"],
            "the concentration attached to an epoch would move" if timing["sensitive"]
            else "no epoch's concentration would move"))
        print("  observed is %s" % summary["measure"])
        print("  %s" % dosing.INTERPOLATED_NOTE)
    return 0


def _epochs_cohort(args):
    refused = _refuse_unwritable(args.out, inputs=(args.cohort,))
    if refused:
        return refused
    try:
        built = cohort.build_cohort(args.cohort, band=args.band, relative=args.relative,
                                    epoch_seconds=args.epoch_seconds, allow_tail=args.allow_tail,
                                    max_gap_seconds=args.max_gap_seconds)
    except (cohort.CohortError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    path = dosing.write_table(built["rows"], args.out)
    first = next(iter(built["contexts"].values()))
    context = dict(first)
    context["cohort"] = built["manifest"]
    context["cases"] = built["contexts"]
    context["sources"] = [source for case in built["contexts"].values()
                          for source in case.get("sources", [])]
    context["channel"] = "per case"
    context_path = Path(str(args.out) + ".context.json")
    context_path.write_text(json.dumps(context, indent=2, sort_keys=True) + "\n")
    summary = {
        "table": str(path),
        "cases": len(built["contexts"]),
        "epochs": len(built["rows"]),
        "per_case_epochs": {case_id: sum(1 for row in built["rows"] if row["case_id"] == case_id)
                            for case_id in built["contexts"]},
        "context": str(context_path),
        "unreferenced_recordings": built["unreferenced"],
        "measure": ("%s%s band power" % ("relative " if args.relative else "", args.band)
                    if args.band else "broadband RMS amplitude"),
        "concentration_note": dosing.INTERPOLATED_NOTE,
    }
    if args.json:
        print(json.dumps(summary, indent=2, sort_keys=True))
    else:
        print("cnseeg-audit epochs: %d cases, %d epochs written to %s"
              % (summary["cases"], summary["epochs"], path))
        print("  acquisition context per case written to %s" % context_path)
        if built["unreferenced"]:
            print("  note: %d recording(s) in the cohort folder are not named by the manifest: %s"
                  % (len(built["unreferenced"]), ", ".join(built["unreferenced"])))
        print("  observed is %s" % summary["measure"])
        print("  %s" % dosing.INTERPOLATED_NOTE)
    return 0


def _edf(args):
    try:
        described = edf.describe(args.file, args.channel)
    except edf.EdfError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(described, indent=2, sort_keys=True, default=str))
        return 0
    print("cnseeg-audit edf: %s" % described["path"])
    print("  %d records of %ss, %.1fs total, start %s" % (
        described["records"], described["record_duration_seconds"],
        described["duration_seconds"], described["start"] or "unstated"))
    print("  channels: %s" % ", ".join(described["channels"]))
    if described.get("channel"):
        row = described["channel"]
        print("  %s: %d samples at %.2f Hz in %s, range %s to %s, mean %s" % (
            row["label"], row["samples"], row["sampling_rate_hz"], row["unit"] or "no unit",
            row["minimum"], row["maximum"], row["mean"]))
    print("  %s" % described["concentration_note"])
    return 0


def _bundle(args):
    try:
        result = bundle.build_bundle(args.run_dir, args.out, include_inputs=args.include_inputs)
    except runschema.RunSchemaError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print("cnseeg-audit bundle: %d files, sha256 %s" % (len(result["entries"]), result["sha256"]))
        print("  %s" % result["path"])
        print("  reviewer can re-execute the gates: %s" % ("yes" if result["self_verifiable"] else "no, no inputs included"))
        print("  the run reproduced when bundled: %s" % ("yes" if result["reproduced"] else "no"))
    return 0


def _verify(args):
    try:
        report = verify.verify_run(args.run_dir, inputs_dir=args.inputs_dir)
    except runschema.RunSchemaError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True, default=str))
    else:
        if report["reproduced"]:
            print("cnseeg-audit verify: reproduced every recorded number and verdict")
        else:
            print("cnseeg-audit verify: %d fields do not reproduce" % len(report["drift"]))
            for item in report["drift"]:
                print("  %s: recorded %r, recomputed %r" % (
                    item["field"], item["recorded"], item["recomputed"]))
        unbound = sorted(name for name, state in (report.get("rendered") or {}).items()
                         if state == "unbound")
        if unbound:
            print("  documents not in the manifest, so not hash-checked: %s"
                  % ", ".join(unbound))
        print("  inputs: %s" % report["inputs"])
        print("  environment: harness %s, python %s" % (
            report["environment"]["harness_version"], report["environment"]["python"]))
        for row in report["thresholds"]:
            print("  threshold %-18s origin %-8s value %s" % (
                row["gate"], row["origin"], row["value"]))
        print("  limits: %s" % report["limits"])
        runtime = report.get("runtime") or {}
        if runtime.get("differs"):
            print("  environment differs: " + "; ".join(
                "%s recorded %s, this is %s" % (key, old, new)
                for key, (old, new) in runtime["differs"].items())
                + " - a number that moved may be this, not the data")
        print("  the run itself: %s (exit %s)" % (report.get("state"),
                                                  report.get("exit_code")))
    if not report["reproduced"]:
        return EXIT_FAIL
    # Reproducing a run is not the same as passing it. A CI job that runs `verify` and then
    # releases would otherwise turn a failing, withheld or undecided run green by proving it
    # reproducible.
    recorded = report.get("exit_code")
    return recorded if isinstance(recorded, int) else EXIT_PASS


def _render(args):
    paths = publish.render_run(args.run_dir, args.out_dir, verify=args.verify_inputs)
    tally = paths["tally"]
    if args.json:
        print(json.dumps(paths, indent=2, sort_keys=True))
    else:
        print("cnseeg-audit render: %d of %d gates assessed, %d not assessed"
              % (tally["assessed"], tally["total"], tally["grey"]))
        print("written to %s and %s" % (paths["markdown"], paths["html"]))
    # A page with an unassessed gate is a legitimate page; the exit code says
    # whether every gate was decided, so a pipeline can gate on it.
    return 0 if tally["grey"] == 0 else 1


def main(argv=None):
    """Dispatch, and never let a harness bug read as a failed model.

    An uncaught exception exits 1, which is also what a model that failed a gate exits with. A
    buyer's engineer would chase their data for a day over a bug in this program, so an internal
    error gets its own code and says plainly that nothing was judged.
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return _dispatch(parser, args)
    except (SystemExit, KeyboardInterrupt):
        raise
    except Exception as exc:  # noqa: BLE001 - the whole point is to catch everything here
        print("not judged: internal error (%s: %s)" % (type(exc).__name__, exc), file=sys.stderr)
        return EXIT_INTERNAL


def _dispatch(parser, args):
    if args.command == "version":
        if args.json:
            print(json.dumps(capabilities(), indent=2, sort_keys=True))
        else:
            print("cnseeg-audit %s" % __version__)
        return 0
    if args.command == "sweep":
        return _sweep(args)
    if args.command == "doctor":
        return _doctor(args)
    if args.command == "epochs":
        return _epochs(args)
    if args.command == "edf":
        return _edf(args)
    if args.command == "bundle":
        return _bundle(args)
    if args.command == "verify":
        return _verify(args)
    if args.command == "render":
        return _render(args)
    if args.command == "example":
        return _example(args)
    if args.command == "demo":
        return _demo(args)
    if args.command == "run":
        return _run(args)
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
