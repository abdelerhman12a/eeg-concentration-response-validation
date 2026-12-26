"""The epoch table contract is enforced, with a reason."""
import numpy as np
import pytest

from cnseeg_audit.schema import require_valid, validate_case, validate_cases


def good_case(n=100):
    return {
        "case_id": "c1",
        "t": np.arange(n) * 5.0,
        "ce": np.linspace(0.6, 3.0, n),
        "observed": np.sin(np.linspace(0, 6, n)),
    }


def test_a_well_formed_case_passes():
    assert validate_case(good_case()) == []


def test_missing_column_is_named():
    case = good_case()
    del case["ce"]
    problems = validate_case(case)
    assert any("missing ce" in p for p in problems)


def test_short_case_is_rejected():
    assert any("at least 20" in p for p in validate_case(good_case(n=10)))


def test_nan_is_rejected():
    case = good_case()
    case["observed"][5] = np.nan
    assert any("NaN" in p for p in validate_case(case))


def test_non_monotone_time_is_rejected():
    case = good_case()
    case["t"][10] = case["t"][9]
    assert any("strictly increasing" in p for p in validate_case(case))


def test_non_positive_concentration_is_rejected():
    case = good_case()
    case["ce"][0] = 0.0
    assert any("ce must be positive" in p for p in validate_case(case))


def test_constant_concentration_is_rejected():
    case = good_case()
    case["ce"] = np.full(100, 2.0)
    assert any("no variation" in p for p in validate_case(case))


def test_duplicate_case_ids_are_rejected():
    assert any("duplicate" in p for p in validate_cases([good_case(), good_case()]))


def test_require_valid_raises_with_every_problem_listed():
    case = good_case(n=5)
    case["observed"][0] = np.inf
    with pytest.raises(ValueError) as excinfo:
        require_valid([case])
    message = str(excinfo.value)
    assert "at least 20" in message and "infinity" in message
