"""Round 21: the capability manifest has to be the code's own answer, not a second list.

The test that matters: every capability claimed is checked against the thing that does
the work, so a manifest cannot drift into a promise the code stopped keeping.
"""
import json
import subprocess
import sys
from pathlib import Path

from cnseeg_audit import cli, dosing, edf, gates, publish, runschema, spectral

ROOT = Path(__file__).resolve().parent.parent


def manifest():
    return cli.capabilities()


def test_every_claimed_gate_exists():
    for gate_id in manifest()["gates"]:
        assert gate_id in gates.GATE_IDS


def test_every_claimed_band_matches_the_code():
    for name, band in manifest()["bands"].items():
        assert tuple(band) == spectral.BANDS[name]


def test_every_claimed_unit_is_one_the_reader_converts():
    for unit in manifest()["units_understood"]:
        assert edf.unit_scale(unit) is not None


def test_the_claimed_schema_is_the_one_this_build_writes():
    claimed = manifest()["run_schema_written"]
    assert claimed in manifest()["run_schema_versions"]
    assert claimed == runschema.SCHEMA_VERSION


def test_every_claimed_verdict_is_one_the_renderer_knows():
    for status in manifest()["verdicts"]:
        assert status in publish.VERDICTS


def test_the_epoch_columns_are_the_ones_the_writer_writes(tmp_path):
    path = tmp_path / "t.csv"
    dosing.write_table([{"case_id": "c", "t": 0.0, "ce": 1.0, "observed": 1.0, "artifact": 0}], path)
    header = path.read_text().splitlines()[0].split(",")
    assert header == manifest()["epoch_table_columns"]


def test_the_command_prints_it_and_it_is_json():
    proc = subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "version", "--json"],
                          capture_output=True, text=True, cwd=str(ROOT))
    assert proc.returncode == 0, proc.stderr
    body = json.loads(proc.stdout)
    assert body["name"] == "cnseeg-audit"
    assert body["refuses"], "a manifest that refuses nothing is not describing this tool"
