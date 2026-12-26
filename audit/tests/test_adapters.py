"""Customer data in: a CSV epoch table and a CSV of predictions."""
import numpy as np
import pytest

from cnseeg_audit import adapters, gates, models, synthetic


def write_epoch_csv(path, cases):
    lines = ["case_id,t,ce,observed,artifact"]
    for case in cases:
        for i in range(len(case["t"])):
            lines.append("%s,%.3f,%.6f,%.6f,%d" % (
                case["case_id"], case["t"][i], case["ce"][i], case["observed"][i], int(case["artifact"][i])))
    path.write_text("\n".join(lines) + "\n")
    return path


def test_a_round_trip_through_csv(tmp_path):
    cases = synthetic.generate_arm(seed=5, share=0.51, n_cases=2, epochs=120)
    path = write_epoch_csv(tmp_path / "epochs.csv", cases)
    loaded = adapters.load_cases(path)
    assert [c["case_id"] for c in loaded] == [c["case_id"] for c in cases]
    assert np.allclose(loaded[0]["observed"], cases[0]["observed"])
    assert np.allclose(loaded[0]["ce"], cases[0]["ce"])
    assert loaded[0]["artifact"].dtype == bool


def test_a_missing_column_is_named(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("case_id,t,ce\nc1,0,1\n")
    with pytest.raises(ValueError) as excinfo:
        adapters.load_cases(path)
    assert "observed" in str(excinfo.value)


def test_two_passes_over_the_same_case_give_the_same_predictions(tmp_path):
    cases = synthetic.generate_arm(seed=6, share=0.51, n_cases=1, epochs=60)
    lines = ["case_id,prediction"]
    for value in models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0).predict(cases[0]["ce"]):
        lines.append("%s,%.6f" % (cases[0]["case_id"], value))
    path = tmp_path / "pred.csv"
    path.write_text("\n".join(lines) + "\n")
    model = adapters.CsvPredictionModel(path)
    idx = np.array([0, 2, 4])
    first = model.predict(cases[0]["ce"][idx], case_id=cases[0]["case_id"], index=idx)
    second = model.predict(cases[0]["ce"][idx], case_id=cases[0]["case_id"], index=idx)
    assert np.allclose(first, second)


def test_predictions_are_matched_by_case_id(tmp_path):
    cases = synthetic.generate_arm(seed=6, share=0.51, n_cases=2, epochs=60)
    lines = ["case_id,prediction"]
    for case in cases:
        for value in models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0).predict(case["ce"]):
            lines.append("%s,%.6f" % (case["case_id"], value))
    path = tmp_path / "pred.csv"
    path.write_text("\n".join(lines) + "\n")

    model = adapters.CsvPredictionModel(path)
    idx = np.arange(len(cases[0]["ce"]))
    first = model.predict(cases[0]["ce"], case_id=cases[0]["case_id"], index=idx)
    second = model.predict(cases[1]["ce"], case_id=cases[1]["case_id"], index=idx)
    assert first.shape == cases[0]["ce"].shape
    assert second.shape == cases[1]["ce"].shape
    assert not np.allclose(first, second)


def test_a_case_without_predictions_fails_loudly(tmp_path):
    path = tmp_path / "pred.csv"
    path.write_text("case_id,prediction\nother,1.0\n")
    model = adapters.CsvPredictionModel(path)
    with pytest.raises(ValueError):
        model.predict(np.zeros(5), case_id="missing", index=np.arange(5))


def test_a_short_prediction_column_fails_loudly(tmp_path):
    path = tmp_path / "pred.csv"
    path.write_text("case_id,prediction\nc1,1.0\nc1,2.0\n")
    model = adapters.CsvPredictionModel(path)
    with pytest.raises(ValueError):
        model.predict(np.zeros(5), case_id="c1", index=np.arange(5))


def test_the_gates_accept_a_csv_prediction_model(tmp_path):
    cases = synthetic.generate_arm(seed=7, share=0.51, n_cases=2, epochs=400)
    lines = ["case_id,prediction"]
    for case in cases:
        for value in models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0).predict(case["ce"]):
            lines.append("%s,%.6f" % (case["case_id"], value))
    path = tmp_path / "pred.csv"
    path.write_text("\n".join(lines) + "\n")
    result = gates.run_all(cases, adapters.CsvPredictionModel(path))
    assert result["gates"]["amplitude_sign"]["status"] in ("pass", "fail", "indeterminate")
    assert result["cases"] >= 1


def test_a_case_that_falls_below_the_maintenance_mask_is_reported_not_skipped(tmp_path):
    # 200 epochs at this trajectory never satisfies a 0.002 per-epoch threshold:
    # the run must say it scored nothing rather than report a pass on no data.
    cases = synthetic.generate_arm(seed=7, share=0.51, n_cases=1, epochs=200)
    lines = ["case_id,prediction"]
    for value in models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0).predict(cases[0]["ce"]):
        lines.append("%s,%.6f" % (cases[0]["case_id"], value))
    path = tmp_path / "pred.csv"
    path.write_text("\n".join(lines) + "\n")
    result = gates.run_all(cases, adapters.CsvPredictionModel(path))
    assert result["cases"] == 0
    assert result["gates"]["amplitude_sign"]["status"] == "indeterminate"
    assert result["summary"]["passed"] == 0
