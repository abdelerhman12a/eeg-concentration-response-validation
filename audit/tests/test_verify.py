"""Round 11's tests: verify must check every leaf, and must work on a moved run.

The one that matters most is `test_every_leaf_is_actually_compared`: a verifier
that quietly skips a field reports "reproduced" about something it never looked
at. It is written as a loop over every numeric metric and every verdict in a
real run, so adding a metric without teaching the comparison about it fails here.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from cnseeg_audit import runschema, verify


def make_run(tmp_path, name="run"):
    out = tmp_path / name
    proc = subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "demo", "--out", str(out)],
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    return out


def leaves(result):
    """Every numeric metric and every verdict, by the path verify should name."""
    found = []
    for gate_id, gate in sorted(result["gates"].items()):
        found.append(("gates.%s.status" % gate_id, gate.get("status")))
        for key, value in sorted((gate.get("metrics") or {}).items()):
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                found.append(("gates.%s.metrics.%s" % (gate_id, key), value))
    return found


def test_a_fresh_run_reproduces(tmp_path):
    report = verify.verify_run(make_run(tmp_path))
    assert report["reproduced"] is True
    assert report["drift"] == []


def test_every_leaf_is_actually_compared(tmp_path):
    source = make_run(tmp_path, "source")
    result = json.loads((source / "gates.json").read_text())
    checked = leaves(result)
    assert len(checked) >= 15  # six gates' worth of numbers and verdicts
    missed = []
    for index, (path, value) in enumerate(checked):
        target = tmp_path / ("mutant-%02d" % index)
        shutil.copytree(source, target)
        mutant = json.loads((target / "gates.json").read_text())
        node = mutant
        parts = path.split(".")
        for part in parts[:-1]:
            node = node[part]
        if parts[-1] == "status":
            node[parts[-1]] = "fail" if value != "fail" else "pass"
        else:
            node[parts[-1]] = float(value) + 1e-3
        (target / "gates.json").write_text(json.dumps(mutant))
        report = verify.verify_run(target)
        if report["reproduced"] or path not in [d["field"] for d in report["drift"]]:
            missed.append(path)
    assert missed == []


def test_an_edited_threshold_is_drift(tmp_path):
    run = make_run(tmp_path)
    result = json.loads((run / "gates.json").read_text())
    result["gates"]["mask_sensitivity"]["threshold"] = {"expect": "ratio < 99"}
    (run / "gates.json").write_text(json.dumps(result))
    report = verify.verify_run(run)
    assert not report["reproduced"]
    assert "gates.mask_sensitivity.threshold" in [d["field"] for d in report["drift"]]


def test_a_run_cannot_loosen_its_own_rules(tmp_path):
    """A recorded default that differs from this build's default is a disagreement."""
    run = make_run(tmp_path)
    result = json.loads((run / "gates.json").read_text())
    result["config"]["ratio_band"] = [0.1, 0.2]
    (run / "gates.json").write_text(json.dumps(result))
    report = verify.verify_run(run)
    assert not report["reproduced"]
    fields = [d["field"] for d in report["drift"]]
    assert "config.ratio_band" in fields
    # and the gate was still judged by this build's band, not the one the run asked for
    assert "gates.mask_sensitivity.threshold" not in fields
    assert any("ignored a non-default ratio_band" in note for note in report["notes"])


def test_an_input_that_moved_with_the_run_is_found_again(tmp_path):
    """A reviewer who relocates a run says where the files went."""
    work = tmp_path / "work"
    work.mkdir()
    example = work / "ex"
    subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "example", "--out", str(example)],
                   check=True, capture_output=True)
    run = work / "run"
    subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "run", "--clock-uncertainty", "0",
                    "--data", str(example / "epochs.csv"),
                    "--predictions", str(example / "predictions.csv"), "--out", str(run)],
                   check=True, capture_output=True)

    moved = tmp_path / "reviewer"
    moved.mkdir()
    shutil.copytree(run, moved / "run")
    shutil.copytree(example, moved / "inputs")
    shutil.rmtree(work)  # the paths the run recorded no longer exist

    with pytest.raises(runschema.RunSchemaError):
        verify.verify_run(moved / "run")
    report = verify.verify_run(moved / "run", inputs_dir=moved / "inputs")
    assert report["reproduced"] is True
    assert report["inputs"] == "verified"


def test_the_report_says_what_it_cannot_show(tmp_path):
    report = verify.verify_run(make_run(tmp_path))
    assert "cannot show the thresholds were fair" in report["limits"]
    assert report["thresholds"], "thresholds and their origins must be printed"


def test_a_run_with_an_unknown_version_is_refused(tmp_path):
    run = make_run(tmp_path)
    result = json.loads((run / "gates.json").read_text())
    result["schema_version"] = "7.0"
    (run / "gates.json").write_text(json.dumps(result))
    with pytest.raises(runschema.RunSchemaError):
        verify.verify_run(run)
