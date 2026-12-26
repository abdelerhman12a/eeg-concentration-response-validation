"""Model adapters: the thing under audit."""
import numpy as np
import pytest

from cnseeg_audit.models import CallableModel, EmaxModel, LaggedModel, LinearModel, NullModel


def test_emax_model_predicts_on_the_input_grid():
    ce = np.linspace(0.5, 3.0, 50)
    out = EmaxModel(ec50=1.8, hill=2.0, amp=6.0).predict(ce)
    assert out.shape == ce.shape
    assert np.all(np.diff(out) > 0)


def test_emax_model_handles_a_list():
    out = EmaxModel().predict([1.0, 2.0, 3.0])
    assert out.shape == (3,)


def test_linear_and_null_models():
    ce = np.array([1.0, 2.0, 3.0])
    assert np.allclose(LinearModel(slope=-2.0, offset=1.0).predict(ce), [-1.0, -3.0, -5.0])
    assert np.allclose(NullModel().predict(ce), 0.0)


def test_lagged_model_shifts_the_response_in_time():
    ce = np.concatenate([np.zeros(10), np.ones(10)])
    inner = LinearModel(slope=1.0, offset=0.0)
    lagged = LaggedModel(inner, tau_epochs=3).predict(ce)
    assert lagged[0] < 0.05, "the lagged model must not respond instantly"
    assert lagged[-1] > 0.9


def test_callable_model_wraps_a_customer_function():
    model = CallableModel(lambda ce: 2.0 * np.asarray(ce), name="customer")
    assert np.allclose(model.predict(np.array([1.0, 2.0])), [2.0, 4.0])
    assert model.describe()["name"] == "customer"


def test_callable_model_rejects_a_wrong_shape():
    model = CallableModel(lambda ce: np.zeros(3))
    with pytest.raises(ValueError):
        model.predict(np.zeros(5))


def test_describe_records_parameters():
    d = EmaxModel(ec50=1.5, hill=2.0, amp=3.0).describe()
    assert d["kind"] == "emax" and d["ec50"] == 1.5 and d["amp"] == 3.0
