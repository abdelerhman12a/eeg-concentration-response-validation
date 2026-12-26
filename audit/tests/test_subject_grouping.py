"""A subject split across case IDs is still one person.

The interval gates resample cases. A customer whose table gives one person's epochs two case
IDs therefore looks like a bigger cohort than it is: four case IDs, two people, and an interval
quoted as if it came from four. With a subject column the gates resample subjects and say which
count the coverage sentence is about.
"""
import numpy as np
import pytest

from cnseeg_audit import adapters, gates, models, synthetic


def split_subjects(benchmark, per_case=2):
    """Two real cases, each relabelled as two case IDs of the same person."""
    cases = []
    for i, case in enumerate(benchmark[synthetic.ARMS[0]]):
        for j in range(per_case):
            copy = dict(case)
            copy["case_id"] = "%s-%d" % (case["case_id"], j)
            copy["subject_id"] = "S%d" % (i + 1)
            cases.append(copy)
    return cases


def benchmark(n=2, seed=7):
    return synthetic.generate_benchmark(seed=seed, n_cases=n, epochs=400)


def test_the_subject_column_reaches_the_cases(tmp_path):
    case = benchmark()[synthetic.ARMS[0]][0]
    lines = ["case_id,subject_id,t,ce,observed"]
    for t, ce, obs in zip(case["t"], case["ce"], case["observed"]):
        lines.append("%s,S1,%.3f,%.6f,%.6f" % (case["case_id"], t, ce, obs))
    path = tmp_path / "one.csv"
    path.write_text("\n".join(lines) + "\n")
    cases = adapters.load_cases(path)
    assert [c["subject_id"] for c in cases] == ["S1"]


def test_the_gate_quotes_subjects_not_case_ids():
    cases = split_subjects(benchmark())
    result = gates.run_all(cases, models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0))
    metrics = result["gates"]["attributable_share"]["metrics"]
    assert metrics["grouping"] == (
        "4 case ID(s) across 2 subject(s); resampling is by subject, so the interval is drawn "
        "over the 2 subjects, not the 4 case IDs")
    assert "not a validated 95% interval" in metrics["interval_claim"]
    assert "over 2 case(s)" in metrics["interval_note"]
    assert "over 4 case(s)" not in metrics["interval_note"]


def test_the_lag_gate_says_the_same_thing():
    cases = split_subjects(benchmark())
    result = gates.run_all(cases, models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0))
    metrics = result["gates"]["lag_sensitivity"]["metrics"]
    assert "2 subject(s)" in metrics["grouping"]
    assert "over 2 case(s)" in metrics["interval_note"]


def test_the_interval_is_built_from_subjects_not_case_ids():
    # Two people, two case IDs each. Resampling cases would spread the interval over the four
    # case values; resampling subjects can only land on a person's own median, and with two
    # people the interval is as coarse as two people allow. That coarseness is why the coverage
    # sentence quotes two units rather than four.
    honest = gates._bootstrap_bounds([0.1, 0.2, 0.3, 0.4], units=["S1", "S1", "S2", "S2"])
    naive = gates._bootstrap_bounds([0.1, 0.2, 0.3, 0.4])
    assert honest == pytest.approx((0.15, 0.35))
    assert naive == pytest.approx((0.1, 0.4))


def test_one_case_cannot_be_two_people(tmp_path):
    case = benchmark()[synthetic.ARMS[0]][0]
    lines = ["case_id,subject_id,t,ce,observed"]
    for t, ce, obs in zip(case["t"], case["ce"], case["observed"]):
        lines.append("%s,S1,%.3f,%.6f,%.6f" % (case["case_id"], t, ce, obs))
    for t, ce, obs in zip(case["t"], case["ce"], case["observed"]):
        lines.append("%s,S2,%.3f,%.6f,%.6f" % (case["case_id"], t + 10000, ce, obs))
    path = tmp_path / "mixed.csv"
    path.write_text("\n".join(lines) + "\n")
    with pytest.raises(ValueError) as excinfo:
        adapters.load_cases(path)
    message = str(excinfo.value)
    assert "2 subjects" in message and "cannot be several people" in message


def test_a_table_without_the_column_is_unchanged():
    cases = split_subjects(benchmark())
    for case in cases:
        case["subject_id"] = None
    result = gates.run_all(cases, models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0))
    metrics = result["gates"]["attributable_share"]["metrics"]
    assert metrics["grouping"] is None
    assert "over 4 case(s)" in metrics["interval_note"]
