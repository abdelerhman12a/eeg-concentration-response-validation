"""The first file a buyer sends will not be the tidy table in SPEC.md.

Each case here must either load correctly or be rejected with a reason naming the
case and the problem. None may silently mis-parse into a plausible wrong number.
"""
import numpy as np
import pytest

from cnseeg_audit import adapters, schema

HEADER = "case_id,t,ce,observed,artifact\n"


def rows(case_id="c1", n=40, observed=0.0):
    return "".join("%s,%.1f,%.3f,%.3f,0\n" % (case_id, i * 5.0, 1.0 + i * 0.01, observed + i * 0.01) for i in range(n))


def write(tmp_path, text, name="epochs.csv", newline="\n"):
    path = tmp_path / name
    path.write_text(text.replace("\n", newline), newline="")
    return path


def test_columns_in_a_different_order_load_correctly(tmp_path):
    text = "observed,case_id,ce,artifact,t\n" + "".join(
        "%.3f,%s,%.3f,0,%.1f\n" % (1.0 + i * 0.01, "c1", 1.0 + i * 0.01, i * 5.0) for i in range(40))
    cases = adapters.load_cases(write(tmp_path, text))
    assert len(cases) == 1
    assert np.allclose(cases[0]["ce"], cases[0]["observed"])


def test_extra_columns_are_ignored_not_misread(tmp_path):
    text = "case_id,t,ce,observed,artifact,notes\n" + "".join(
        "c1,%.1f,%.3f,%.3f,0,hello\n" % (i * 5.0, 1.0 + i * 0.01, 1.0 + i * 0.01) for i in range(40))
    cases = adapters.load_cases(write(tmp_path, text))
    assert len(cases) == 1 and cases[0]["observed"].size == 40


def test_crlf_line_endings_load(tmp_path):
    cases = adapters.load_cases(write(tmp_path, HEADER + rows(), newline="\r\n"))
    assert len(cases) == 1 and cases[0]["t"].size == 40


def test_a_quoted_case_id_containing_a_comma_survives(tmp_path):
    text = HEADER + "".join('"c1,second",%.1f,%.3f,%.3f,0\n' % (i * 5.0, 1.0 + i * 0.01, 1.0 + i * 0.01) for i in range(40))
    cases = adapters.load_cases(write(tmp_path, text))
    assert cases[0]["case_id"] == "c1,second"


def test_a_missing_optional_column_is_fine(tmp_path):
    text = "case_id,t,ce,observed\n" + "".join(
        "c1,%.1f,%.3f,%.3f\n" % (i * 5.0, 1.0 + i * 0.01, 1.0 + i * 0.01) for i in range(40))
    cases = adapters.load_cases(write(tmp_path, text))
    assert cases[0]["artifact"].sum() == 0


def test_a_missing_required_column_is_named(tmp_path):
    text = "case_id,t,ce\nc1,0.0,1.0\n"
    with pytest.raises(ValueError) as excinfo:
        adapters.load_cases(write(tmp_path, text))
    assert "observed" in str(excinfo.value)


def test_duplicate_rows_do_not_become_two_cases(tmp_path):
    cases = adapters.load_cases(write(tmp_path, HEADER + rows()))
    assert len(cases) == 1


def test_an_empty_file_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        adapters.load_cases(write(tmp_path, "case_id,t,ce,observed\n"))


def test_a_non_numeric_value_is_rejected_rather_than_read_as_zero(tmp_path):
    text = HEADER + rows().replace("1.000,", "not-a-number,", 1)
    with pytest.raises(ValueError):
        adapters.load_cases(write(tmp_path, text))


def test_out_of_order_timestamps_are_refused_not_silently_reordered(tmp_path):
    # sorting here would break alignment with a prediction export matched by index
    body = rows().splitlines(keepends=True)
    shuffled = "".join([body[0], body[3], body[1], body[2]] + body[4:])
    with pytest.raises(ValueError) as excinfo:
        adapters.load_cases(write(tmp_path, HEADER + shuffled))
    assert "strictly increasing" in str(excinfo.value)


def test_duplicate_timestamps_are_refused(tmp_path):
    body = rows().splitlines(keepends=True)
    with pytest.raises(ValueError):
        adapters.load_cases(write(tmp_path, HEADER + "".join([body[0], body[1], body[1]] + body[2:])))


def test_infinity_is_refused_at_load(tmp_path):
    text = HEADER + rows().replace("1.000,", "inf,", 1)
    with pytest.raises(ValueError) as excinfo:
        adapters.load_cases(write(tmp_path, text))
    assert "inf or nan" in str(excinfo.value)


def test_an_excel_bom_does_not_break_the_header(tmp_path):
    path = tmp_path / "epochs.csv"
    path.write_text("\ufeff" + HEADER + rows(), encoding="utf-8")
    cases = adapters.load_cases(path)
    assert len(cases) == 1 and cases[0]["observed"].size == 40


def test_a_single_epoch_case_is_rejected_by_the_schema(tmp_path):
    text = HEADER + "c1,0.0,1.000,1.000,0\n"
    cases = adapters.load_cases(write(tmp_path, text))
    problems = schema.validate_cases(cases)
    assert any("at least 20" in p for p in problems)


def test_two_cases_in_one_file_stay_separate(tmp_path):
    cases = adapters.load_cases(write(tmp_path, HEADER + rows("c1") + rows("c2")))
    assert sorted(c["case_id"] for c in cases) == ["c1", "c2"]
    assert all(c["t"].size == 40 for c in cases)
