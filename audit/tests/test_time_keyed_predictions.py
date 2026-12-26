"""Round 16's tests: predictions are matched by time, or the run is refused.

The one that matters most is `test_a_re_sorted_export_still_pairs_the_right_prediction`:
row-order pairing passes a sorted export and silently returns the wrong number for
every epoch after the sort, which is exactly the failure this step exists to stop.
"""
import csv
import subprocess
import sys

import pytest

from cnseeg_audit import adapters


def write_export(path, rows, columns=("case_id", "t", "prediction")):
    with open(path, "w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(columns)
        writer.writerows(rows)
    return path


def epoch_table(path, times, case="c1"):
    with open(path, "w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["case_id", "t", "ce", "observed", "artifact"])
        for when in times:
            writer.writerow([case, when, 1.0 + when / 100.0, 10.0 + when, 0])
    return path


def test_a_re_sorted_export_still_pairs_the_right_prediction(tmp_path):
    times = [0.0, 4.0, 8.0, 12.0]
    rows = [(when, 100.0 + when) for when in reversed(times)]
    path = write_export(tmp_path / "p.csv", [("c1", when, value) for when, value in rows])
    model = adapters.TimeKeyedPredictionModel(path)
    matched = model.bind("c1", times)
    assert list(matched) == [100.0, 104.0, 108.0, 112.0]


def test_an_offset_export_is_refused_rather_than_shifted(tmp_path):
    path = write_export(tmp_path / "p.csv",
                        [("c1", 2.0, 1.0), ("c1", 6.0, 2.0), ("c1", 10.0, 3.0)])
    model = adapters.TimeKeyedPredictionModel(path, tolerance=0.5)
    with pytest.raises(ValueError) as exc:
        model.bind("c1", [0.0, 4.0, 8.0])
    assert ("no prediction within" in str(exc.value)
            or "wrong prediction" in str(exc.value))


def test_a_missing_epoch_is_named(tmp_path):
    path = write_export(tmp_path / "p.csv",
                        [("c1", 0.0, 1.0), ("c1", 8.0, 3.0), ("c1", 12.0, 4.0)])
    model = adapters.TimeKeyedPredictionModel(path, tolerance=0.5)
    with pytest.raises(ValueError) as exc:
        model.bind("c1", [0.0, 4.0, 8.0, 12.0])
    assert "t=4.000s" in str(exc.value)


def test_two_predictions_for_one_epoch_are_refused(tmp_path):
    path = write_export(tmp_path / "p.csv",
                        [("c1", 0.0, 1.0), ("c1", 4.1, 2.0), ("c1", 4.2, 3.0)])
    model = adapters.TimeKeyedPredictionModel(path, tolerance=0.5)
    with pytest.raises(ValueError) as exc:
        model.bind("c1", [0.0, 4.0])
    assert "no single prediction" in str(exc.value)


def test_an_export_that_does_not_overlap_the_table_is_refused(tmp_path):
    path = write_export(tmp_path / "p.csv", [("c1", 500.0, 1.0), ("c1", 504.0, 2.0)])
    model = adapters.TimeKeyedPredictionModel(path, tolerance=0.5)
    with pytest.raises(ValueError) as exc:
        model.bind("c1", [0.0, 4.0])
    assert "wrong prediction" in str(exc.value)


def test_the_default_tolerance_is_a_quarter_of_the_exports_own_spacing(tmp_path):
    path = write_export(tmp_path / "p.csv", [("c1", 0.0, 1.0), ("c1", 4.0, 2.0), ("c1", 8.0, 3.0)])
    model = adapters.TimeKeyedPredictionModel(path)
    assert model.tolerance == pytest.approx(1.0)
    assert model.describe()["matched_by"] == "timestamp, not row order"


def test_the_command_matches_by_time_and_says_so(tmp_path):
    table = epoch_table(tmp_path / "e.csv", [0.0, 4.0, 8.0, 12.0, 16.0])
    path = write_export(tmp_path / "p.csv",
                        [("c1", when, 5.0) for when in (16.0, 8.0, 0.0, 12.0, 4.0)])
    proc = subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "run", "--data", str(table),
                           "--predictions", str(path), "--out", str(tmp_path / "run")],
                          capture_output=True, text=True)
    assert proc.returncode in (0, 1, 2, 3, 4), proc.stderr
    assert "matched to epochs by timestamp" in proc.stdout
    assert "no prediction" not in proc.stderr


def test_the_command_refuses_an_export_with_a_gap(tmp_path):
    times = [4.0 * index for index in range(24)]
    table = epoch_table(tmp_path / "e.csv", times)
    path = write_export(tmp_path / "p.csv",
                        [("c1", when, 5.0) for when in times if when not in (20.0, 24.0)])
    proc = subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "run", "--data", str(table),
                           "--predictions", str(path), "--out", str(tmp_path / "run")],
                          capture_output=True, text=True)
    assert proc.returncode == 1
    assert "every case was rejected" in proc.stderr
    assert "no prediction within" in proc.stderr


def test_a_shuffled_export_with_jitter_gives_every_epoch_its_own_prediction(tmp_path):
    """Both reviewers' acceptance test: shuffle the rows and jitter the times."""
    rng = __import__("random").Random(11)
    times = [5.0 * index for index in range(12)]
    rows = [("c1", when + rng.uniform(-0.2, 0.2), 1000.0 + when) for when in times]
    rng.shuffle(rows)
    path = write_export(tmp_path / "p.csv", rows)
    model = adapters.TimeKeyedPredictionModel(path, tolerance=0.5)
    matched = model.bind("c1", times)
    assert list(matched) == [1000.0 + when for when in times]
    assert model.describe()["max_alignment_residual_seconds"] <= 0.2


def test_a_tolerance_at_half_the_epoch_spacing_is_refused(tmp_path):
    path = write_export(tmp_path / "p.csv", [("c1", when, 1.0) for when in (0.0, 5.0, 10.0)])
    model = adapters.TimeKeyedPredictionModel(path, tolerance=2.5)
    with pytest.raises(ValueError) as exc:
        model.bind("c1", [0.0, 5.0, 10.0])
    assert "must be below half the epoch spacing" in str(exc.value)


def test_an_export_in_milliseconds_is_refused(tmp_path):
    path = write_export(tmp_path / "p.csv",
                        [("c1", 1000.0 * when, 1.0) for when in (0.0, 5.0, 10.0)])
    model = adapters.TimeKeyedPredictionModel(path, tolerance=0.5)
    with pytest.raises(ValueError) as exc:
        model.bind("c1", [0.0, 5.0, 10.0])
    assert ("wrong prediction" in str(exc.value)
            or "no prediction within" in str(exc.value))


def test_a_refused_export_writes_no_run(tmp_path):
    times = [4.0 * index for index in range(24)]
    table = epoch_table(tmp_path / "e.csv", times)
    path = write_export(tmp_path / "p.csv",
                        [("c1", when + 4.0, 5.0) for when in times])  # shifted one epoch
    out = tmp_path / "run"
    proc = subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "run", "--data", str(table),
                           "--predictions", str(path), "--out", str(out)],
                          capture_output=True, text=True)
    assert proc.returncode == 1
    assert not (out / "gates.json").exists()
