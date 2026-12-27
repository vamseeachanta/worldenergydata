"""Input domain of the Norway NPV revenue and OPEX steps (#2860).

Production volumes must be finite, real and non-negative; anything else is
refused with a ValueError instead of becoming NaN revenue or NaN NPV.
"""

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from worldenergydata.sodir.npv_norway import (
    NorwayNPVCalculator,
    NorwegianFinancialParameters,
)

COLUMNS = ["oil_production_mmbbl", "gas_production_bcf"]

BAD_VALUES = {
    "nan": np.nan,
    "inf": np.inf,
    "negative": -1.0,
    "none": None,
    "pd_na": pd.NA,
    "bool": True,
    "numpy_bool": np.bool_(False),
    "complex": 1 + 2j,
    "text": "10",
    "malformed_text": "ten",
    "datetime": dt.datetime(2026, 1, 1),
    "timedelta": dt.timedelta(days=1),
    "nat": pd.NaT,
}


def _calc():
    return NorwayNPVCalculator(NorwegianFinancialParameters(capex_schedule=[500]))


def _profile(column, bad):
    other = [c for c in COLUMNS if c != column][0]
    return pd.DataFrame(
        {column: pd.Series([10.0, bad, 5.0], dtype=object), other: [1.0, 2.0, 3.0]}
    )


@pytest.mark.parametrize("column", COLUMNS)
@pytest.mark.parametrize("bad", list(BAD_VALUES.values()), ids=list(BAD_VALUES))
@pytest.mark.parametrize("method", ["calculate_revenue", "calculate_opex"])
def test_bad_production_value_is_refused(method, bad, column):
    with pytest.raises(ValueError, match="finite|nonnegative"):
        getattr(_calc(), method)(_profile(column, bad))


@pytest.mark.parametrize("column", COLUMNS)
def test_nan_production_refused_by_npv(column):
    profile = pd.DataFrame({column: [0.0, 10.0, np.nan], "year": [0, 1, 2]})
    with pytest.raises(ValueError, match="finite"):
        _calc().calculate_npv(profile)


@pytest.mark.parametrize("method", ["calculate_revenue", "calculate_opex"])
def test_masked_entry_is_refused(method):
    masked = np.ma.masked_array([10.0, 8.0], mask=[False, True])
    profile = pd.DataFrame({"oil_production_mmbbl": masked})
    with pytest.raises(ValueError, match="finite"):
        getattr(_calc(), method)(profile)


@pytest.mark.parametrize("method", ["calculate_revenue", "calculate_opex"])
def test_nullable_integer_with_missing_is_refused(method):
    profile = pd.DataFrame({"gas_production_bcf": pd.array([50, None], dtype="Int64")})
    with pytest.raises(ValueError, match="finite"):
        getattr(_calc(), method)(profile)


@pytest.mark.parametrize("method", ["calculate_revenue", "calculate_opex"])
@pytest.mark.parametrize("profile", [None, {"oil_production_mmbbl": [1.0]}, [1.0]])
def test_non_frame_profile_is_refused(method, profile):
    with pytest.raises(ValueError, match="DataFrame"):
        getattr(_calc(), method)(profile)


@pytest.mark.parametrize("method", ["calculate_revenue", "calculate_opex"])
def test_duplicate_column_is_refused(method):
    profile = pd.DataFrame([[1.0, 2.0]], columns=["oil_production_mmbbl"] * 2)
    with pytest.raises(ValueError, match="unique"):
        getattr(_calc(), method)(profile)


def test_int32_and_zero_edge_are_accepted_with_hand_values():
    # Zero is the lower edge and is accepted. Hand values, default params:
    # oil 10 MMbbl * 80 USD/bbl * 1e6 = 8.0e8 USD;
    # gas 50 bcf / 35.3147 scf per Sm3 = 1.415841 bn Sm3 * 2.5 NOK * 1e9 / 10
    # = 353,960,248.85 USD; total 800,000,000 + 353,960,248.85.
    profile = pd.DataFrame(
        {
            "oil_production_mmbbl": np.array([0, 10], dtype=np.int32),
            "gas_production_bcf": np.array([0, 50], dtype=np.int32),
        },
        index=[7, 8],
    )
    revenue = _calc().calculate_revenue(profile)
    assert list(revenue.index) == [7, 8]
    assert revenue["oil_revenue"].tolist() == pytest.approx([0.0, 8.0e8])
    assert revenue["gas_revenue"].tolist() == pytest.approx([0.0, 353_960_248.85])
    assert revenue["total_revenue"].tolist() == pytest.approx([0.0, 1_153_960_248.85])


def test_decimal_built_volume_matches_hand_value():
    # A volume built from decimal steps (0.1 * 3) is finite and kept as is.
    profile = pd.DataFrame({"oil_production_mmbbl": [0.1 + 0.1 + 0.1]})
    revenue = _calc().calculate_revenue(profile)
    assert revenue["oil_revenue"].iloc[0] == pytest.approx(2.4e7, rel=1e-9)


def test_opex_hand_value_on_float32():
    # BOE = 10 + 60 / 6 = 20 MMboe; 20 * 15 USD/boe * 1e6 = 3.0e8 + 5.0e7 fixed.
    profile = pd.DataFrame(
        {
            "oil_production_mmbbl": np.array([10], dtype=np.float32),
            "gas_production_bcf": np.array([60], dtype=np.float32),
        }
    )
    opex = _calc().calculate_opex(profile)
    assert opex["total_opex"].iloc[0] == pytest.approx(3.5e8)


def test_empty_profile_still_accepted():
    profile = pd.DataFrame({"oil_production_mmbbl": pd.Series([], dtype=float)})
    assert _calc().calculate_revenue(profile).empty
