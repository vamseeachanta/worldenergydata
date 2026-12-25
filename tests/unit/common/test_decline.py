"""Hand calculations using the cited decline equations, without fitting."""

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from worldenergydata.common.decline import (
    exponential_rate,
    harmonic_rate,
    hyperbolic_rate,
)


def test_exponential_half_life():
    """Synthetic qi=100, D=ln(2), t=[0,1,2]: q=[100,50,25].

    Manual, Decline Curve Analysis, section 2.1.1 (accessed 2026-10-19):
    q=qi*exp(-D*t); exp(-ln(2)*t)=2**(-t).
    """
    np.testing.assert_allclose(
        exponential_rate([0, 1, 2], 100, np.log(2)), [100, 50, 25]
    )


@pytest.mark.parametrize("b", [0.5, 1, 2])
def test_hyperbolic_hand_calculation(b):
    """Synthetic qi=100, D=1, t=2/b: base=1+b*1*2/b=3.

    Manual section 2.1 (accessed 2026-10-19), q=qi*(1+b*D*t)**(-1/b).
    b=.5 gives 100/9, b=1 gives 100/3, b=2 gives 100/sqrt(3).
    """
    expected = {0.5: 100 / 9, 1: 100 / 3, 2: 100 / np.sqrt(3)}[b]
    assert hyperbolic_rate(2 / b, 100, 1, b) == pytest.approx(expected)


def test_exponential_and_harmonic_limits():
    """At t=1, qi=100, D=1: b=0 -> 100/e; b=1 -> 100/2=50.

    Manual sections 2.1.1 and 2.1.3 (accessed 2026-10-19).
    """
    assert hyperbolic_rate(1, 100, 1, 0) == pytest.approx(100 / np.e)
    assert harmonic_rate(1, 100, 1) == 50


def test_zero_decline_and_empty_times():
    """D=0 makes each equation q=qi; an empty time array stays empty."""
    for model in (exponential_rate, harmonic_rate):
        np.testing.assert_array_equal(model([0, 1], 100, 0), [100, 100])
        assert model([], 100, 0).size == 0
    np.testing.assert_array_equal(hyperbolic_rate([0, 1], 100, 0, 0.5), [100, 100])


# Input-sweep correction (PRO-74, worldenergydata #2500): b = -1 at
# b*D*t = -1 * 1 * 1 gives log1p(-1) = -inf, so main returned a rate of 0.0.
def test_hyperbolic_rate_refuses_negative_exponent():
    with pytest.raises(ValueError, match="b must be nonnegative"):
        hyperbolic_rate(1.0, 100.0, 1.0, -1.0)


# #2648: main returned NaN for a NaN time (NaN < 0 is false), and 0.0 or a
# plausible rate for the other values below. Each must raise ValueError.
NOT_A_NUMBER = {
    "nan": float("nan"),
    "inf": float("inf"),
    "None": None,
    "bool": True,
    "numpy bool": np.True_,
    "masked": np.ma.masked,
    "complex": 1 + 0j,
    "timedelta": dt.timedelta(days=1),
    "numpy timedelta": np.timedelta64(1, "D"),
    "datetime": dt.datetime(2020, 1, 1),
    "numpy datetime": np.datetime64("2020-01-01"),
    "numeric text": "1",
    "malformed text": "abc",
    "pandas NA": pd.NA,
}
NOT_A_TIME_ARRAY = {
    "NaN entry": [1.0, float("nan")],
    "fully missing column": pd.Series([np.nan, np.nan]),
    "None entry": [1.0, None],
    "bool array": [True, False],
    "masked entry": np.ma.masked_array([1.0, 2.0], mask=[False, True]),
    "complex array": np.array([1 + 1j]),
    "text array": ["1", "2"],
    "timedelta array": np.array([1, 2], dtype="m8[D]"),
}
MODELS = {
    "exponential": lambda t, qi, d, b: exponential_rate(t, qi, d),
    "hyperbolic": hyperbolic_rate,
    "harmonic": lambda t, qi, d, b: harmonic_rate(t, qi, d),
}
VALID = {"time": 1.0, "initial_rate": 100.0, "nominal_decline": 0.1, "b": 0.5}


@pytest.mark.parametrize("model", MODELS)
def test_nan_time_is_refused(model):
    with pytest.raises(ValueError, match="^time "):
        MODELS[model](float("nan"), 1000.0, 0.1, 0.5)


@pytest.mark.parametrize("value", NOT_A_NUMBER.values(), ids=NOT_A_NUMBER)
@pytest.mark.parametrize("name", VALID)
@pytest.mark.parametrize("model", MODELS)
def test_every_input_refuses_values_outside_the_domain(model, name, value):
    if name == "b" and model != "hyperbolic":
        pytest.skip("exponent fixed by the model")
    args = {**VALID, name: value}
    with pytest.raises(ValueError, match=rf"^{name} "):
        MODELS[model](*args.values())


@pytest.mark.parametrize("time", NOT_A_TIME_ARRAY.values(), ids=NOT_A_TIME_ARRAY)
@pytest.mark.parametrize("model", MODELS)
def test_time_arrays_refuse_entries_outside_the_domain(model, time):
    with pytest.raises(ValueError, match="^time "):
        MODELS[model](time, 100.0, 0.1, 0.5)


def test_numpy_integer_and_float32_inputs_match_python_numbers():
    """qi=100, D=0.5, b=1, t=[1, 2]: exponential 100*exp(-0.5*t) =
    [60.653066, 36.787944]; harmonic 100/(1+0.5*t) = [66.666667, 50]."""
    time = np.array([1, 2], dtype=np.int32)
    np.testing.assert_allclose(
        exponential_rate(time, np.int32(100), np.float32(0.5)),
        [60.65306597, 36.78794412],
    )
    np.testing.assert_allclose(
        hyperbolic_rate(time, np.int64(100), 0.5, np.int32(1)), [200 / 3, 50]
    )
    unmasked = np.ma.masked_array([1.0, 2.0], mask=[False, False])
    np.testing.assert_allclose(harmonic_rate(unmasked, 100, 0.5), [200 / 3, 50])


# Round 2: pandas 2 gives an empty Series, and an empty frame column, object
# dtype; an object Series of plain numbers is also valid time. Main returned
# these values. 100*exp(-0.1) = 90.4837418, 100*exp(-0.2) = 81.8730753.
OBJECT_TIMES = {
    "empty Series": (lambda: pd.Series([], dtype=object), []),
    "empty frame column": (lambda: pd.DataFrame(columns=["t"])["t"], []),
    "object floats": (
        lambda: pd.Series([1.0, 2.0], dtype=object),
        [90.4837418, 81.87307531],
    ),
    "object mixed numbers": (
        lambda: pd.Series([1, np.int32(2)], dtype=object),
        [90.4837418, 81.87307531],
    ),
}


@pytest.mark.parametrize("case", OBJECT_TIMES)
def test_object_dtype_time_of_numbers_is_accepted(case):
    make, expected = OBJECT_TIMES[case]
    time = make()
    assert time.dtype == object
    result = exponential_rate(time, 100.0, 0.1)
    assert result.dtype == np.float64
    np.testing.assert_allclose(result, expected)


NOT_A_TIME_OBJECT = {
    "None": [1.0, None],
    "pandas NA": [1.0, pd.NA],
    "NaN": [1.0, float("nan")],
    "bool": [1.0, True],
    "numpy bool": [1.0, np.True_],
    "numpy timedelta": [1.0, np.timedelta64(1, "D")],
    "timedelta": [1.0, dt.timedelta(days=1)],
    "timestamp": [1.0, pd.Timestamp("2020-01-01")],
    "masked": [1.0, np.ma.masked],
    "complex": [1.0, 1 + 0j],
    "text": [1.0, "2"],
    "huge int": [1.0, 10**400],
}


@pytest.mark.parametrize("items", NOT_A_TIME_OBJECT.values(), ids=NOT_A_TIME_OBJECT)
@pytest.mark.parametrize("model", MODELS)
def test_object_dtype_time_refuses_entries_outside_the_domain(model, items):
    time = pd.Series(items, dtype=object)
    with pytest.raises(ValueError, match="^time "):
        MODELS[model](time, 100.0, 0.1, 0.5)


@pytest.mark.parametrize("container", [np.array, pd.Series])
@pytest.mark.parametrize("name", ["initial_rate", "nominal_decline", "b"])
def test_scalar_inputs_refuse_a_one_element_array(name, container):
    args = {**VALID, name: container([VALID[name]])}
    with pytest.raises(ValueError, match=rf"^{name} "):
        hyperbolic_rate(*args.values())
