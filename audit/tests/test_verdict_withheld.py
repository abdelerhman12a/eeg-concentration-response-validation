"""Round 28: a table whose concentrations depend on the clock must not carry a verdict.

All three reviewers said the same thing in different words: clock uncertainty is a
validity question, not a footnote. A run whose every gate passes is still not an answer
if a clock offset the harness was told about would have moved the concentrations the
gates were measured against.
"""
import csv
import json
import math
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def cli(*args):
    return subprocess.run([sys.executable, "-m", "cnseeg_audit.cli"] + [str(a) for a in args],
                          capture_output=True, text=True, cwd=str(ROOT))


def recording(path, seconds=120.0, fs=25.0):
    def pad(text, width):
        return text.encode("latin-1")[:width].ljust(width, b" ")

    count = int(seconds * fs)
    values = [int(1000 * math.sin(2 * math.pi * 10.0 * index / fs)) for index in range(count)]
    header = (pad("0", 8) + pad("X X X X", 80) + pad("start", 80) + pad("01.01.26", 8)
              + pad("00.00.00", 8) + pad("512", 8) + pad("", 44) + pad("1", 8)
              + pad(str(count / fs), 8) + pad("1", 4))
    block = (pad("EEG Fpz-Cz", 16) + pad("AgAg", 80) + pad("uV", 8)
             + pad("-100", 8) + pad("100", 8) + pad("-32768", 8) + pad("32767", 8)
             + pad("HP:0.1Hz LP:45Hz", 80) + pad(str(count), 8) + pad("", 32))
    path.write_bytes(header + block + struct.pack("<%dh" % count, *values))
    return path


def build(tmp_path, uncertainty=None):
    """An epoch table, its context, and a prediction export for it."""
    out = tmp_path / "e.csv"
    dosing_path = tmp_path / "d.csv"
    dosing_path.write_text("time_s,concentration\n" + "\n".join(
        "%g,%g" % (second, 0.2 + 1.6 * second / 120.0) for second in range(0, 125, 5)) + "\n")
    args = ["epochs", "--file", recording(tmp_path / "r.edf"), "--channel", "EEG Fpz-Cz",
            "--dosing", dosing_path, "--out", out]
    if uncertainty:
        args += ["--clock-uncertainty", str(uncertainty)]
    assert cli(*args).returncode == 0
    predictions = tmp_path / "p.csv"
    with open(out) as handle, open(predictions, "w") as target:
        target.write("case_id,t,prediction\n")
        for row in csv.DictReader(handle):
            target.write("r,%s,%s\n" % (row["t"], 1.0 + float(row["ce"])))
    return out, Path(str(out) + ".context.json"), predictions


def test_a_clock_sensitive_table_withholds_the_verdict(tmp_path):
    table, context, predictions = build(tmp_path, uncertainty=30)
    proc = cli("run", "--clock-uncertainty", "0", "--data", table, "--predictions", predictions, "--context", context,
               "--out", tmp_path / "out")
    assert proc.returncode == 3, proc.stderr
    report = (tmp_path / "out" / "report.md").read_text()
    assert "Verdict withheld" in report
    assert "CLOCK SENSITIVE" in report
    assert "verdict withheld: clock_sensitive" in proc.stdout


def test_a_silent_clock_withholds_the_verdict(tmp_path):
    """Silence is not zero. Omitting the flag must not be the way around the withholding."""
    table, context, predictions = build(tmp_path, uncertainty=None)
    assert json.loads(context.read_text())["timing"] == {"stated": False}
    proc = cli("run", "--data", table, "--predictions", predictions, "--context", context,
               "--out", tmp_path / "out")
    assert proc.returncode == 3, proc.stdout + proc.stderr
    report = (tmp_path / "out" / "report.md").read_text()
    assert "Verdict withheld" in report
    assert "CLOCK UNSTATED" in report


def test_an_explicit_zero_is_a_statement_and_allows_a_verdict(tmp_path):
    """Zero is the customer asserting the clocks are exact, recorded as theirs."""
    table, context, predictions = build(tmp_path, uncertainty=None)
    proc = cli("run", "--clock-uncertainty", "0", "--data", table, "--predictions", predictions,
               "--context", context, "--out", tmp_path / "out")
    assert proc.returncode in (0, 1, 2, 3, 4), proc.stderr
    assert "Verdict withheld" not in (tmp_path / "out" / "report.md").read_text()
    gates = json.loads((tmp_path / "out" / "gates.json").read_text())
    assert gates["clock_uncertainty"] == {"seconds": 0.0, "source": "asserted by the caller"}


def test_a_run_where_every_gate_passes_is_still_withheld(tmp_path):
    """The point of the whole step: a clean sweep of gates is not a verdict here."""
    from cnseeg_audit import report, runschema

    result = {
        "model": {"name": "test model"},
        "counts": {"submitted": 1, "rejected": 0},
        "cases": 1,
        "summary": {"passed": 2, "failed": 0, "gates": 2},
        "gates": {
            "a": {"question": "q1", "status": "pass", "metrics": {}},
            "b": {"question": "q2", "status": "pass", "metrics": {}},
        },
    }
    acquisition = {"timing": {"sensitive": True, "clock_uncertainty_seconds": 30,
                              "shifts": {"+30": {"epochs_moved": 5, "uncovered_epochs": 0},
                                         "-30": {"epochs_moved": 5, "uncovered_epochs": 0}}}}
    assert runschema.withhold_for_timing(result, acquisition) is True
    assert result["verdict_withheld"]["reason"] == "clock_sensitive"
    text = report.markdown(result, None)
    assert "Verdict withheld" in text
    assert "they are not a verdict" in text


def test_a_moved_epoch_is_a_warning_when_the_gates_do_not_move(tmp_path):
    """Too eager is its own failure: a warning the customer can act on beats a blanket refusal.

    On a steep ramp a small offset moves every epoch's concentration and changes no gate's
    answer. Withholding there would teach the customer to type zero to get past the tool.
    """
    table, context, predictions = build(tmp_path, uncertainty=30)
    sweep_file = tmp_path / "sweep.json"
    made = cli("sweep", "--file", tmp_path / "r.edf", "--channel", "EEG Fpz-Cz",
               "--dosing", tmp_path / "d.csv", "--predictions", predictions,
               "--clock-uncertainty", "2", "--json")
    assert made.returncode == 0, made.stdout + made.stderr
    sweep_file.write_text(made.stdout)

    proc = cli("run", "--data", table, "--predictions", predictions, "--context", context,
               "--sweep", sweep_file, "--out", tmp_path / "out")
    assert proc.returncode in (0, 1, 2, 3, 4), proc.stdout + proc.stderr
    report = (tmp_path / "out" / "report.md").read_text()
    assert "Verdict withheld" not in report
    assert "Clock warning" in report


def test_a_sweep_that_changes_an_answer_still_withholds(tmp_path):
    table, context, predictions = build(tmp_path, uncertainty=30)
    sweep_file = tmp_path / "sweep.json"
    made = cli("sweep", "--file", tmp_path / "r.edf", "--channel", "EEG Fpz-Cz",
               "--dosing", tmp_path / "d.csv", "--predictions", predictions,
               "--clock-uncertainty", "30", "--json")
    assert made.returncode == 3, made.stdout + made.stderr
    sweep_file.write_text(made.stdout)

    proc = cli("run", "--data", table, "--predictions", predictions, "--context", context,
               "--sweep", sweep_file, "--out", tmp_path / "out")
    assert proc.returncode == 3, proc.stdout + proc.stderr
    assert "Verdict withheld" in (tmp_path / "out" / "report.md").read_text()
