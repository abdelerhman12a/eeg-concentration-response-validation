"""Provenance: the difference between a result and a claim."""
import json
import subprocess
import sys
from pathlib import Path

from cnseeg_audit import manifest

ROOT = Path(__file__).resolve().parent.parent


def test_sha256_of_a_known_file(tmp_path):
    path = tmp_path / "a.txt"
    path.write_text("abc")
    # sha256 of b"abc"
    assert manifest.sha256_file(path) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_manifest_records_inputs_outputs_and_argv(tmp_path):
    src = tmp_path / "in.csv"
    src.write_text("case_id,t,ce,observed\n")
    out = tmp_path / "out.json"
    out.write_text("{}")
    built = manifest.build("run-1", ["cnseeg-audit", "demo"], {"seed": 42},
                           inputs=[src], outputs=[out], root=ROOT)
    assert built["run_id"] == "run-1"
    assert built["argv"] == ["cnseeg-audit", "demo"]
    assert built["config"]["seed"] == 42
    assert built["inputs"][0]["sha256"] == manifest.sha256_file(src)
    assert built["outputs"][0]["sha256"] == manifest.sha256_file(out)
    assert built["environment"]["python"]
    assert "git_commit" in built["code"]


def test_a_missing_file_is_not_recorded_as_present(tmp_path):
    built = manifest.build("run-2", [], {}, inputs=[tmp_path / "nope.csv"], root=ROOT)
    assert built["inputs"] == []


def test_the_manifest_is_stable_for_identical_content(tmp_path):
    a = tmp_path / "a.json"
    b = tmp_path / "b.json"
    a.write_text('{"x": 1}')
    b.write_text('{"x": 1}')
    assert manifest.sha256_file(a) == manifest.sha256_file(b)


def test_write_produces_sorted_json(tmp_path):
    built = manifest.build("run-3", [], {}, root=ROOT)
    path = tmp_path / "manifest.json"
    manifest.write(built, path)
    text = path.read_text()
    assert text.endswith("\n")
    assert json.loads(text)["run_id"] == "run-3"
    assert list(json.loads(text)) == sorted(json.loads(text))
