"""Round 35: the buyer's own table is where this tool meets real data.

All three reviewers put the first ten minutes' failure in the same place: the demo works, and
then the customer's own file has different column names, a NaN, duplicate timestamps, or a
semicolon delimiter. A raw traceback tells them the software broke. What has to happen is a
refusal that names the column, the row or the assumption, and never a verdict built on values
that were misread.
"""
import csv
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def cli(*args):
    return subprocess.run([sys.executable, "-m", "cnseeg_audit.cli"] + [str(a) for a in args],
                          capture_output=True, text=True, cwd=str(ROOT))


def rows():
    table = [["case_id", "t", "ce", "observed", "artifact"]]
    for case_id in ("a", "b"):
        for index in range(40):
            table.append([case_id, index * 4.0, 0.2 + 1.5 * index / 39, 3.0 + 0.05 * index, 0])
    return table


def write(path, table, delimiter=","):
    with open(path, "w", newline="") as handle:
        csv.writer(handle, delimiter=delimiter).writerows(table)
    return path


def build(tmp_path):
    table = rows()
    made = {}
    made["good"] = write(tmp_path / "good.csv", table)
    made["renamed"] = write(tmp_path / "renamed.csv",
                            [["case", "time", "conc", "obs", "art"]] + table[1:])
    made["nan"] = write(tmp_path / "nan.csv", table[:20] + [["a", 80.0, "nan", 3.0, 0]] + table[21:])
    made["duplicate"] = write(tmp_path / "duplicate.csv", table[:10] + [table[9]] + table[10:])
    made["unsorted"] = write(tmp_path / "unsorted.csv",
                             table[:10] + [table[12], table[11]] + table[13:])
    made["semicolon"] = write(tmp_path / "semicolon.csv", table, delimiter=";")
    predictions = tmp_path / "p.csv"
    predictions.write_text("case_id,t,prediction\n" + "".join(
        "%s,%g,%g\n" % (row[0], row[1], 3.0 + 0.05 * (index % 40))
        for index, row in enumerate(table[1:])))
    return made, predictions


DIRTY = {
    "renamed": "missing required columns",
    "nan": "inf or nan",
    "duplicate": "not strictly increasing",
    "unsorted": "not strictly increasing",
    "semicolon": "missing required columns",
}


@pytest.mark.parametrize("name", sorted(DIRTY))
def test_a_dirty_table_is_refused_in_words_not_a_traceback(name, tmp_path):
    made, predictions = build(tmp_path)
    proc = cli("run", "--data", made[name], "--predictions", predictions,
               "--clock-uncertainty", "0", "--out", tmp_path / "out")
    assert "Traceback" not in proc.stderr, proc.stderr
    assert proc.returncode in (1, 2), proc.stdout + proc.stderr
    assert DIRTY[name] in (proc.stderr + proc.stdout), proc.stderr


def test_a_clean_table_still_runs(tmp_path):
    """The guard must refuse bad tables without refusing good ones."""
    made, predictions = build(tmp_path)
    proc = cli("run", "--data", made["good"], "--predictions", predictions,
               "--clock-uncertainty", "0", "--out", tmp_path / "out")
    assert "Traceback" not in proc.stderr, proc.stderr
    assert (tmp_path / "out" / "gates.json").exists(), proc.stderr
