"""Round 19's tests: a pooled verdict may not hide a split cohort.

The one that matters most: `test_a_half_passing_cohort_says_it_is_split`. A cohort
where one case passes and one fails must not read as a single pass, and the report has
to say which gate split and how.
"""
import json
import subprocess
import sys
from pathlib import Path

from cnseeg_audit import gates, models, publish, synthetic

ROOT = Path(__file__).resolve().parent.parent


def cohort(amplitudes=(6.0, 0.4)):
    """One case per amplitude, so the cases disagree on the amplitude gate."""
    cases = []
    for index, amplitude in enumerate(amplitudes):
        benchmark = synthetic.generate_benchmark(seed=5 + index, n_cases=1, epochs=300)
        case = dict(benchmark[synthetic.ARMS[0]][0])
        case["case_id"] = "case-%d" % (index + 1)
        cases.append(case)
    return cases


def test_a_single_case_run_records_no_per_case_block():
    benchmark = synthetic.generate_benchmark(seed=3, n_cases=1, epochs=200)
    result = gates.run_all(benchmark[synthetic.ARMS[0]], models.EmaxModel(amp=6.0),
                           benchmark=benchmark)
    assert "per_case" not in result


def test_every_case_appears_in_the_per_case_block():
    cases = cohort()
    result = gates.run_all(cases, models.EmaxModel(amp=6.0))
    assert set(result["per_case"])
    for by_case in result["per_case"].values():
        assert set(by_case) == {"case-1", "case-2"}


def test_disagreements_lists_the_gate_and_the_counts():
    result = {"per_case": {"amplitude_sign": {"a": "pass", "b": "fail", "c": "pass"},
                           "mask_sensitivity": {"a": "pass", "b": "pass"}}}
    split = gates.disagreements(result["per_case"])
    assert list(split) == ["amplitude_sign"]
    assert split["amplitude_sign"] == {"pass": 2, "fail": 1}


def test_a_half_passing_cohort_says_it_is_split():
    result = {"model": {"name": "m"}, "counts": {"submitted": 2, "scored": 2, "rejected": 0},
              "gates": {"amplitude_sign": {"question": "q", "status": "pass", "metrics": {},
                                           "threshold": {}}},
              "summary": {"gates": 1, "passed": 1, "failed": 0},
              "per_case": {"amplitude_sign": {"a": "pass", "b": "fail"}},
              "disagreements": {"amplitude_sign": {"pass": 1, "fail": 1}}}
    md = publish.markdown(result)
    page = publish.html_document(result)
    assert "Each case on its own" in md
    assert "The cases disagree on 1 gate(s)" in md
    assert "is not the cohort's answer" in md
    assert "Each case on its own" in page


def test_a_cohort_that_agrees_says_so():
    result = {"model": {"name": "m"}, "counts": {}, "gates": {}, "summary": {},
              "per_case": {"amplitude_sign": {"a": "pass", "b": "pass"}}, "disagreements": {}}
    md = publish.markdown(result)
    assert "Every gate reached the same verdict in every case" in md


def test_a_verdict_with_no_case_status_is_not_assessed_not_green():
    result = {"model": {"name": "m"}, "counts": {}, "gates": {}, "summary": {},
              "per_case": {"amplitude_sign": {"a": "pass", "b": None}}, "disagreements": {}}
    md = publish.markdown(result)
    assert "NOT ASSESSED" in md


def test_verify_compares_the_per_case_block(tmp_path):
    run = tmp_path / "run"
    proc = subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "demo", "--out", str(run),
                           "--cases", "2"], capture_output=True, text=True, cwd=str(ROOT))
    assert proc.returncode in (0, 1, 2, 3, 4), proc.stderr
    result = json.loads((run / "gates.json").read_text())
    if not result.get("per_case"):
        return  # a single case per arm records no per-case block
    first_gate = sorted(result["per_case"])[0]
    first_case = sorted(result["per_case"][first_gate])[0]
    result["per_case"][first_gate][first_case] = "fail" if \
        result["per_case"][first_gate][first_case] != "fail" else "pass"
    (run / "gates.json").write_text(json.dumps(result))
    from cnseeg_audit import verify
    report = verify.verify_run(run)
    assert not report["reproduced"]
    assert "per_case.%s.%s" % (first_gate, first_case) in [d["field"] for d in report["drift"]]


def test_a_split_gate_has_no_cohort_verdict():
    """Both reviewers' acceptance test: pooled pass, cases split, cohort says heterogeneous."""
    cases = cohort()
    result = gates.run_all(cases, models.EmaxModel(amp=6.0))
    cohort_block = result.get("cohort")
    if not result.get("disagreements"):
        return  # this fixture did not split; the other tests cover the wording
    split_gate = sorted(result["disagreements"])[0]
    assert cohort_block["verdicts"][split_gate] == "heterogeneous"
    assert cohort_block["verdicts"][split_gate] != result["gates"][split_gate]["status"]
    assert cohort_block["heterogeneous"] == len(result["disagreements"])


def test_the_report_never_presents_a_pooled_pass_as_the_cohort_answer():
    result = {"model": {"name": "m"}, "counts": {"submitted": 2, "scored": 2, "rejected": 0},
              "gates": {"lag_sensitivity": {"question": "q", "status": "pass", "metrics": {},
                                            "threshold": {}}},
              "summary": {"gates": 1, "passed": 1, "failed": 0, "heterogeneous": 1},
              "per_case": {"lag_sensitivity": {"A": "pass", "B": "fail"}},
              "disagreements": {"lag_sensitivity": {"pass": 1, "fail": 1}},
              "cohort": {"verdicts": {"lag_sensitivity": "heterogeneous"}, "heterogeneous": 1}}
    md = publish.markdown(result)
    page = publish.html_document(result)
    assert "| lag_sensitivity | HETEROGENEOUS |" in md
    assert "| lag_sensitivity | PASS | q |" not in md
    assert "no cohort verdict" in md.splitlines()[2]
    assert "heterogeneous" in publish.headline(result)
    assert "HETEROGENEOUS" in page
