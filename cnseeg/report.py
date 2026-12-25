"""One-page PDF for the customer, plus the JSON written by run.py."""
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

EST = [("raw", "raw p95-p5 across epochs"), ("emax", "Emax over the case's Ce trajectory"),
       ("quintile", "Ce quintile top-bottom")]


def _fmt(s):
    if not s or s.get("median") is None or s["median"] != s["median"]:
        return "n/a"
    return "%+.3f   [%+.3f, %+.3f]   n=%d" % (s["median"], s["q1"], s["q3"], s["n"])


def write_pdf(report, path, title="Concentration-attributable EEG drug effect"):
    ss = getSampleStyleSheet()
    h = ParagraphStyle("h", parent=ss["Title"], fontSize=14, spaceAfter=2)
    sub = ParagraphStyle("s", parent=ss["Normal"], fontSize=8, textColor=colors.grey, leading=10)
    body = ParagraphStyle("b", parent=ss["Normal"], fontSize=9, leading=12)
    doc = SimpleDocTemplate(path, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=13 * mm, bottomMargin=11 * mm)
    story = [Paragraph(title, h),
             Paragraph("cnseeg %s &nbsp;|&nbsp; source: %s &nbsp;|&nbsp; cases loaded: %d &nbsp;|&nbsp; "
                       "Emax fitted on: %s &nbsp;|&nbsp; evaluated on: %s"
                       % (report["version"], report["source"], report["n_cases_loaded"],
                          report["fit_split"], report["eval_split"]), sub),
             Spacer(1, 5 * mm)]

    for t, res in report["results"].items():
        s = res["summary"]
        v = report["verdicts"].get(t)
        story.append(Paragraph("<b>%s</b>" % t.upper(), body))
        rows = [["estimator", "median [IQR] across cases"]]
        for k, label in EST:
            rows.append([label, _fmt(s.get(k))])
        if s.get("ratio_emax_to_raw"):
            rows.append(["attributable / raw", "%.2f" % s["ratio_emax_to_raw"]["median"]])
        tbl = Table(rows, colWidths=[62 * mm, 100 * mm])
        tbl.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 8),
                                 ("GRID", (0, 0), (-1, -1), 0.25, colors.lightgrey),
                                 ("BACKGROUND", (0, 0), (-1, 0), colors.whitesmoke),
                                 ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
        story.append(tbl)
        story.append(Spacer(1, 1.5 * mm))
        story.append(Paragraph("concentration window covered: Ce p5 %.2f to p95 %.2f ug/mL, median %.0f maintenance epochs per case"
                               % (s["ce_p5"]["median"], s["ce_p95"]["median"], s["n_epochs"]["median"] or 0), sub))
        prim = report.get("verdict_on", "raw")
        if v and v.get(prim):
            verdict = "PASS" if v.get("pass") else "FAIL"
            story.append(Paragraph(
                "target %+.3f (source: %s) &nbsp;|&nbsp; accept band %.2f-%.2fx &nbsp;|&nbsp; "
                "verdict on the %s estimate: <b>%s</b> (ratio %.2f)"
                % (v[prim]["target"], report.get("target_source") or "not stated",
                   report["accept_band"][0], report["accept_band"][1], prim, verdict,
                   v[prim]["ratio"]), body))
        elif v:
            story.append(Paragraph("target %+.3f: no estimate available (too few cases or epochs)."
                                   % list(v.values())[0].get("target", float("nan"))
                                   if isinstance(list(v.values())[0], dict) else "", body))
        if res.get("emax_railed") and res["emax_railed"].get("hill_at_upper_bound"):
            story.append(Paragraph("note: the Emax Hill coefficient railed at its upper bound; its EC50 is not an "
                                   "identified quantity and should not be quoted alone.", sub))
        story.append(Spacer(1, 5 * mm))

    c = report["config"]
    n_cases = report["results"][list(report["results"])[0]]["summary"]["n_cases"]
    boot_txt = ("uncertainty is a case-level cluster bootstrap (%d draws) over %d evaluated cases" % (c["boot"], n_cases)
                if n_cases >= 5 else
                "single recording: no cross-case interval is shown, and no bootstrap was run")
    story.append(Paragraph(
        "Method: %g s epochs at %g Hz, %.1f Hz zero-phase high-pass, Hann periodogram, epochs rejected above %g uV "
        "peak-to-peak or %g NaN fraction; maintenance = |dCe/dt| &lt; %g ug/mL per epoch with at least %d epochs per "
        "case; 1/f exponent fitted over %s Hz excluding %s Hz; Emax bounds EC50 %s-%s, Hill %s-%s; %s; "
        "%d cases skipped."
        % (c["epoch_s"], c["fs"], c["highpass_hz"], c["max_ptp_uv"], c["max_nan_frac"],
           c["maintenance_dce_dt"], c["min_epochs"], list(c["exponent_band"]), list(c["exponent_exclude"]),
           c["emax_bounds"][0], c["emax_bounds"][1], c["emax_bounds"][2], c["emax_bounds"][3],
           boot_txt, len(report["skipped"])), sub))
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph(
        "Why three estimators: the raw p95-p5 is the quantity most published targets are stated in, and it mixes the "
        "drug effect with surgical stimulation, co-administered drugs, arousal and epoch-level estimation noise. The "
        "Emax and quintile estimates isolate the part of the swing that follows concentration. The attributable-to-raw "
        "ratio states how much of the raw swing that is; a model scored against a raw target is being scored against "
        "a number that is inflated by that factor.", sub))
    doc.build(story)
    return path
