"""Round 12's tests: a bundle a reviewer can check, or one that says it cannot be.

The two that carry the weight: `test_the_same_run_bundles_to_the_same_bytes`, and
`test_a_reviewer_can_unzip_it_elsewhere_and_re_execute_it`, which deletes the
original run and inputs and works only from the archive.
"""
import hashlib
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from cnseeg_audit import bundle, runschema, verify


def make_demo(tmp_path, name="run"):
    out = tmp_path / name
    subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "demo", "--out", str(out)],
                   check=True, capture_output=True)
    subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "render", "--run-dir", str(out)],
                   check=True, capture_output=True)
    return out


def make_customer_run(tmp_path, name="cust"):
    work = tmp_path / name
    work.mkdir()
    example = work / "ex"
    subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "example", "--out", str(example)],
                   check=True, capture_output=True)
    run = work / "run"
    subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "run", "--clock-uncertainty", "0",
                    "--data", str(example / "epochs.csv"),
                    "--predictions", str(example / "predictions.csv"), "--out", str(run)],
                   check=True, capture_output=True)
    return run, example


def test_the_same_run_bundles_to_the_same_bytes(tmp_path):
    run = make_demo(tmp_path)
    first = bundle.build_bundle(run, tmp_path / "a.zip")
    second = bundle.build_bundle(run, tmp_path / "b.zip")
    assert first["sha256"] == second["sha256"]


def test_members_carry_a_fixed_timestamp_and_mode(tmp_path):
    run = make_demo(tmp_path)
    path = bundle.build_bundle(run, tmp_path / "a.zip")["path"]
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            assert info.date_time == (1980, 1, 1, 0, 0, 0), info.filename
            assert (info.external_attr >> 16) & 0o777 == 0o644, info.filename


def test_the_readme_hashes_match_the_bytes_inside(tmp_path):
    run = make_demo(tmp_path)
    path = bundle.build_bundle(run, tmp_path / "a.zip")["path"]
    with zipfile.ZipFile(path) as archive:
        readme = archive.read("README.md").decode()
        for name in archive.namelist():
            if name == "README.md":
                continue
            digest = hashlib.sha256(archive.read(name)).hexdigest()
            assert "| %s | %d | %s |" % (name, len(archive.read(name)), digest) in readme


def test_the_derived_files_carry_no_absolute_paths_and_the_run_files_are_verbatim(tmp_path):
    run, _example = make_customer_run(tmp_path)
    path = bundle.build_bundle(run, tmp_path / "a.zip")["path"]
    with zipfile.ZipFile(path) as archive:
        for name in ("README.md", "verify.json"):
            text = archive.read(name).decode("utf-8", errors="replace")
            assert str(tmp_path) not in text, name
            assert "/home/" not in text, name
        # the run's own record travels untouched, paths and all
        assert archive.read("gates.json") == (run / "gates.json").read_bytes()
        assert str(tmp_path) in archive.read("gates.json").decode()
        assert "Every other file here has paths reduced to file names" in archive.read("README.md").decode()


def test_without_inputs_the_bundle_says_a_reviewer_cannot_re_execute_it(tmp_path):
    run = make_demo(tmp_path)
    result = bundle.build_bundle(run, tmp_path / "a.zip")
    assert result["self_verifiable"] is False
    with zipfile.ZipFile(result["path"]) as archive:
        readme = archive.read("README.md").decode()
    assert "No. This bundle carries no input files" in readme


def test_a_reviewer_can_unzip_it_elsewhere_and_re_execute_it(tmp_path):
    run, example = make_customer_run(tmp_path)
    result = bundle.build_bundle(run, tmp_path / "a.zip", include_inputs=True)
    assert result["self_verifiable"] is True

    elsewhere = tmp_path / "reviewer"
    elsewhere.mkdir()
    with zipfile.ZipFile(result["path"]) as archive:
        archive.extractall(elsewhere)
    shutil.rmtree(tmp_path / "cust")  # the run and its inputs are gone

    report = verify.verify_run(elsewhere, inputs_dir=elsewhere / "inputs")
    assert report["reproduced"] is True
    assert report["inputs"] == "verified"

    # and the numbers inside can be checked against the extracted documents
    with zipfile.ZipFile(result["path"]) as archive:
        assert "report.md" in archive.namelist()
        assert "verify.json" in archive.namelist()
        assert json.loads(archive.read("verify.json"))["reproduced"] is True


def test_a_changed_input_inside_the_archive_is_caught(tmp_path):
    run, _example = make_customer_run(tmp_path)
    path = bundle.build_bundle(run, tmp_path / "a.zip", include_inputs=True)["path"]
    elsewhere = tmp_path / "reviewer"
    elsewhere.mkdir()
    with zipfile.ZipFile(path) as archive:
        archive.extractall(elsewhere)
    shutil.rmtree(tmp_path / "cust")  # only the archive is left to check
    target = elsewhere / "inputs" / "epochs.csv"
    target.write_text(target.read_text() + "c99,0.0,0.0,0.0,0\n")
    with pytest.raises(runschema.RunSchemaError) as exc:
        verify.verify_run(elsewhere, inputs_dir=elsewhere / "inputs")
    assert "epochs.csv" in str(exc.value)


def test_a_refused_render_in_the_directory_stops_the_bundle(tmp_path):
    run = make_demo(tmp_path)
    (run / "rendered" / "report.html.stale").write_text("withdrawn")
    with pytest.raises(runschema.RunSchemaError) as exc:
        bundle.build_bundle(run, tmp_path / "a.zip")
    assert "refused render" in str(exc.value)


def test_an_unknown_schema_version_is_refused(tmp_path):
    run = make_demo(tmp_path)
    result = json.loads((run / "gates.json").read_text())
    result["schema_version"] = "3.0"
    (run / "gates.json").write_text(json.dumps(result))
    with pytest.raises(runschema.RunSchemaError):
        bundle.build_bundle(run, tmp_path / "a.zip")


def test_asking_for_inputs_a_run_never_recorded_is_refused(tmp_path):
    run = make_demo(tmp_path)  # a demo records no inputs
    with pytest.raises(runschema.RunSchemaError) as exc:
        bundle.build_bundle(run, tmp_path / "a.zip", include_inputs=True)
    assert "nothing to include" in str(exc.value)
