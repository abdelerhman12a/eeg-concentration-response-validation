"""Round 21: the capability manifest has to be the code's own answer, not a second list.

The test that matters: every capability claimed is checked against the thing that does
the work, so a manifest cannot drift into a promise the code stopped keeping.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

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


def test_the_manifest_matches_a_live_run(tmp_path):
    """The manifest against what a run actually wrote, not only against the modules."""
    proc = subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "demo",
                           "--out", str(tmp_path / "run")],
                          capture_output=True, text=True, cwd=str(ROOT))
    assert proc.returncode in (0, 1, 2, 3, 4), proc.stderr
    written = json.loads((tmp_path / "run" / "gates.json").read_text())
    caps = manifest()
    assert caps["run_schema_written"] == written["schema_version"]
    assert set(caps["gates"]) == set(written["gates"])
    assert written["harness_version"] == caps["version"]


def test_every_declared_band_is_accepted_and_an_undeclared_one_is_not():
    for name in manifest()["bands"]:
        assert name in spectral.BANDS
        assert spectral.band_series([0.0] * 800, 100.0, 4.0, name) is not None
    with pytest.raises(spectral.SpectralError) as exc:
        spectral.band_series([0.0] * 800, 100.0, 4.0, "sigma")
    assert "no band called" in str(exc.value)


def test_an_undeclared_band_on_the_command_line_exits_non_zero(tmp_path):
    import struct
    recording = tmp_path / "r.edf"
    header = (b"0".ljust(8) + b"X".ljust(80) + b"start".ljust(80) + b"01.01.26" + b"00.00.00"
              + b"512".ljust(8) + b"".ljust(44) + b"1".ljust(8) + b"120".ljust(8) + b"1".ljust(4))
    block = (b"EEG Fpz-Cz".ljust(16) + b"AgAg".ljust(80) + b"uV".ljust(8)
             + b"-100".ljust(8) + b"100".ljust(8) + b"-32768".ljust(8) + b"32767".ljust(8)
             + b"".ljust(80) + b"30720".ljust(8) + b"".ljust(32))
    recording.write_bytes(header + block + struct.pack("<30720h", *([0] * 30720)))
    dosing_path = tmp_path / "d.csv"
    dosing_path.write_text("time_s,concentration\n0,1\n120,2\n")
    proc = subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "epochs", "--file", str(recording),
                           "--channel", "EEG Fpz-Cz", "--dosing", str(dosing_path),
                           "--band", "sigma", "--out", str(tmp_path / "e.csv")],
                          capture_output=True, text=True, cwd=str(ROOT))
    assert proc.returncode == 2
    assert "no band called" in proc.stderr
    assert not (tmp_path / "e.csv").exists()
