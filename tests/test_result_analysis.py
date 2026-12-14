import numpy as np
import pytest

from fiberx.result_analysis import CurveFitter


@pytest.fixture
def fitter():
    return CurveFitter()


# --- func_on ---


def test_func_on_at_zero(fitter):
    # a*(1 - exp(0)) = 0
    assert fitter.func_on(0, a=-1.0, k=0.5) == pytest.approx(0.0)


def test_func_on_at_infinity(fitter):
    # a*(1 - exp(-inf)) = a
    result = fitter.func_on(1000, a=-1.0, k=10.0)
    assert result == pytest.approx(-1.0, abs=1e-3)


def test_func_on_shape(fitter):
    x = np.linspace(0, 10, 100)
    y = fitter.func_on(x, a=-1.0, k=0.5)
    # monotonically decreasing (a is negative)
    assert np.all(np.diff(y) < 0)


# --- func_off ---


def test_func_off_at_zero(fitter):
    # a*exp(0) - a = 0
    assert fitter.func_off(0, a=-1.0, k=0.5) == pytest.approx(0.0)


def test_func_off_at_infinity(fitter):
    # a*exp(-inf) - a = -a
    result = fitter.func_off(1000, a=-1.0, k=10.0)
    assert result == pytest.approx(1.0, abs=1e-3)


def test_func_off_shape(fitter):
    x = np.linspace(0, 10, 100)
    y = fitter.func_off(x, a=-1.0, k=0.5)
    # monotonically increasing (a negative → -a positive)
    assert np.all(np.diff(y) > 0)


# --- fit_on ---


def test_fit_on_recovers_parameters(fitter):
    x = np.linspace(0, 20, 200)
    a_true, k_true = -2.0, 0.3
    y = fitter.func_on(x, a=a_true, k=k_true)
    (a_fit, k_fit), y_fit = fitter.fit_on(x, y)
    assert a_fit == pytest.approx(a_true, rel=1e-3)
    assert k_fit == pytest.approx(k_true, rel=1e-3)


def test_fit_on_returns_correct_shape(fitter):
    x = np.linspace(0, 10, 50)
    y = fitter.func_on(x, a=-1.0, k=0.5)
    _, y_fit = fitter.fit_on(x, y)
    assert y_fit.shape == x.shape


# --- fit_off ---


def test_fit_off_recovers_parameters(fitter):
    x = np.linspace(0, 20, 200)
    a_true, k_true = -2.0, 0.2
    y = fitter.func_off(x, a=a_true, k=k_true)
    (a_fit, k_fit), y_fit = fitter.fit_off(x, y)
    assert a_fit == pytest.approx(a_true, rel=1e-3)
    assert k_fit == pytest.approx(k_true, rel=1e-3)


def test_fit_off_returns_correct_shape(fitter):
    x = np.linspace(0, 10, 50)
    y = fitter.func_off(x, a=-1.0, k=0.3)
    _, y_fit = fitter.fit_off(x, y)
    assert y_fit.shape == x.shape
