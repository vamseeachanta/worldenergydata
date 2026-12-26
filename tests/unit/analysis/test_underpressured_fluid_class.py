"""Gas-well / oil-well character for the pressure screen (epic #708)."""

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from worldenergydata.analysis.underpressured_screen.observations import (
    normalize_observations,
)
from worldenergydata.analysis.underpressured_screen.screen import (
    FLUID_GAS,
    FLUID_NOT_EVALUATED,
    FLUID_OIL,
    classify_fluid,
    rank_fields,
)


def _classes(gas, oil, **extra):
    frame = pd.DataFrame(
        {"gas_mcf_per_day": pd.Series(gas, dtype=object), **extra},
    )
    frame["oil_bbl_per_day"] = pd.Series(oil, dtype=object)
    return list(classify_fluid(frame)["fluid_class"])


def test_boundary_follows_100000_scf_per_bbl():
    # 1 bbl with 100,000 scf (100 Mcf) is an oil well; 100.001 Mcf is a gas well.
    assert _classes([100.0, 100.001, 250.0, 0.0], [1.0, 1.0, 0.0, 5.0]) == [
        FLUID_OIL,
        FLUID_GAS,
        FLUID_GAS,
        FLUID_OIL,
    ]


def test_decimal_rates_exactly_on_the_limit_are_oil_wells():
    # 16 TAC 3.79(18): one barrel or more per 100,000 scf is an oil well.
    # 2.3 bbl * 100 = 230 Mcf; 0.009 * 100 = 0.9; 0.29 * 100 = 29 -> all on
    # the limit, so oil. In binary, 100000 * 2.3 = 229999.99999999997.
    assert _classes([230.0, 0.9, 29.0], [2.3, 0.009, 0.29]) == [FLUID_OIL] * 3
    # One decimal step above: 230.1 > 230, 0.901 > 0.9, 29.01 > 29 -> gas.
    assert _classes([230.1, 0.901, 29.01], [2.3, 0.009, 0.29]) == [FLUID_GAS] * 3


@pytest.mark.parametrize("scale", [10, 100, 1000])
def test_every_exact_ratio_pair_is_an_oil_well(scale):
    # Oil k/scale bbl with gas k*100/scale Mcf, k = 1..9999: always the limit.
    k = np.arange(1, 10_000)
    frame = pd.DataFrame(
        {"gas_mcf_per_day": k * 100 / scale, "oil_bbl_per_day": k / scale}
    )
    classes = classify_fluid(frame)["fluid_class"]
    assert classes.eq(FLUID_OIL).all(), frame[classes.ne(FLUID_OIL)].head()


def test_float32_and_masked_columns_use_their_own_decimal_form():
    frame = pd.DataFrame(
        {
            "gas_mcf_per_day": np.array([230.0, 230.1], dtype=np.float32),
            "oil_bbl_per_day": np.array([2.3, 2.3], dtype=np.float32),
        }
    )
    assert list(classify_fluid(frame)["fluid_class"]) == [FLUID_OIL, FLUID_GAS]
    masked = pd.DataFrame(
        {
            "gas_mcf_per_day": pd.array([230, None, 231], dtype="Int64"),
            "oil_bbl_per_day": pd.array([2.3, 2.3, 2.3], dtype="Float64"),
        }
    )
    assert list(classify_fluid(masked)["fluid_class"]) == [
        FLUID_OIL,
        FLUID_NOT_EVALUATED,
        FLUID_GAS,
    ]


def test_large_python_integer_rates_compare_exactly():
    # 10**300 Mcf with 10**298 bbl is exactly 100 Mcf/bbl -> oil; +1 -> gas.
    assert _classes([10**300, 10**300 + 1], [10**298, 10**298]) == [
        FLUID_OIL,
        FLUID_GAS,
    ]


def test_numpy_integer_rates_are_accepted():
    frame = pd.DataFrame(
        {
            "gas_mcf_per_day": np.array([500, 50], dtype=np.int32),
            "oil_bbl_per_day": np.array([2, 2], dtype=np.int64),
        }
    )
    # 500,000 / 2 = 250,000 scf/bbl -> gas; 50,000 / 2 = 25,000 -> oil.
    assert list(classify_fluid(frame)["fluid_class"]) == [FLUID_GAS, FLUID_OIL]


@pytest.mark.parametrize(
    "bad",
    [
        np.nan,
        None,
        pd.NA,
        np.inf,
        -np.inf,
        -1.0,
        True,
        np.bool_(True),
        1 + 2j,
        "500",
        "abc",
        dt.datetime(2020, 1, 1),
        dt.timedelta(days=1),
        pd.Timedelta(days=1),
        np.timedelta64(5, "ns"),
        np.timedelta64(5),
        np.timedelta64(1, "D"),
        np.timedelta64(5, "s"),
        np.datetime64("2020-01-01"),
        np.complex128(1 + 0j),
        np.ma.masked,
        pytest.param(10**400, id="int-10**400"),
        np.float64(np.nan),
    ],
)
def test_non_rate_values_are_not_evaluated(bad):
    assert _classes([bad, 500.0], [1.0, bad]) == [
        FLUID_NOT_EVALUATED,
        FLUID_NOT_EVALUATED,
    ]


def test_bool_dtype_and_masked_columns_are_not_evaluated():
    frame = pd.DataFrame(
        {
            "gas_mcf_per_day": pd.array([500.0, None], dtype="Float64"),
            "oil_bbl_per_day": [True, False],
        }
    )
    assert list(classify_fluid(frame)["fluid_class"]) == [FLUID_NOT_EVALUATED] * 2


def test_zero_test_and_missing_columns_are_not_evaluated():
    assert _classes([0.0], [0.0]) == [FLUID_NOT_EVALUATED]
    missing = classify_fluid(pd.DataFrame({"well_key": ["a"]}))
    assert list(missing["fluid_class"]) == [FLUID_NOT_EVALUATED]


def test_source_fluid_class_takes_precedence():
    frame = pd.DataFrame(
        {
            "source_fluid_class": [FLUID_GAS, None],
            "gas_mcf_per_day": [1.0, 1.0],
            "oil_bbl_per_day": [5.0, 5.0],
        }
    )
    assert list(classify_fluid(frame)["fluid_class"]) == [FLUID_GAS, FLUID_OIL]


def _observation_row():
    return pd.DataFrame(
        {
            "well_key": ["w1"],
            "state": ["KS"],
            "field": ["F"],
            "test_year": [2000],
            "pressure_kind": ["WHP_shut_in"],
            "pressure_psia": [100.0],
            "reference_depth_ft": [2800.0],
        }
    )


def test_config_fluid_class_is_carried_and_checked():
    entry = {"name": "ks", "era": "depleted", "fluid_class": FLUID_GAS}
    normalized = normalize_observations(_observation_row(), entry)
    assert list(normalized["source_fluid_class"]) == [FLUID_GAS]
    for bad in ("condensate", True, 1, None):
        with pytest.raises(ValueError, match="fluid_class"):
            normalize_observations(_observation_row(), {**entry, "fluid_class": bad})


def test_rank_fields_reports_gas_well_share():
    wells = pd.DataFrame(
        {
            "field": ["A", "A", "A", "B"],
            "well_key": ["a1", "a2", "a3", "b1"],
            "bhp_gradient_psi_ft": [0.1, 0.1, 0.1, 0.2],
            "near_vacuum": [False] * 4,
            "test_year": [2000] * 4,
            "state": ["OK"] * 4,
            "era": ["x"] * 4,
            "fluid_class": [FLUID_GAS, FLUID_OIL, FLUID_NOT_EVALUATED, None],
        }
    )
    ranking = rank_fields(wells, {"min_wells_per_field": 1}).set_index("field")
    assert ranking.loc["A", "fluid_evaluated_wells"] == 2
    assert ranking.loc["A", "gas_well_share"] == pytest.approx(0.5)
    assert ranking.loc["B", "fluid_evaluated_wells"] == 0
    assert pd.isna(ranking.loc["B", "gas_well_share"])


def test_summary_counts_fluid_classes_when_present():
    from worldenergydata.analysis.underpressured_screen.screen import (
        build_screen_summary,
    )

    wells = pd.DataFrame(
        {
            "well_key": ["a", "b", "c"],
            "state": ["OK"] * 3,
            "source_name": ["s"] * 3,
            "era": ["x"] * 3,
            "pressure_tier": ["normal"] * 3,
            "near_vacuum": [False] * 3,
            "bhp_gradient_psi_ft": [0.5] * 3,
            "fluid_class": [FLUID_GAS, FLUID_GAS, FLUID_NOT_EVALUATED],
        }
    )
    summary = build_screen_summary(
        wells, pd.DataFrame(), {"passed": True}, {"passed": True}, {}
    )
    assert summary["fluid_class_counts"] == {FLUID_GAS: 2, FLUID_NOT_EVALUATED: 1}


def test_fully_missing_and_nan_rate_columns_are_not_evaluated():
    frame = pd.DataFrame(
        {"gas_mcf_per_day": [np.nan, np.nan], "oil_bbl_per_day": [np.nan, 1.0]}
    )
    assert list(classify_fluid(frame)["fluid_class"]) == [FLUID_NOT_EVALUATED] * 2
    only_gas = classify_fluid(pd.DataFrame({"gas_mcf_per_day": [230.0]}))
    assert list(only_gas["fluid_class"]) == [FLUID_NOT_EVALUATED]
    empty = classify_fluid(pd.DataFrame({"gas_mcf_per_day": [], "oil_bbl_per_day": []}))
    assert list(empty["fluid_class"]) == []


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(False),
        1,
        np.int64(1),
        1.5,
        1 + 2j,
        np.ma.masked,
        np.timedelta64(1, "D"),
        np.datetime64("2020-01-01"),
        dt.timedelta(days=1),
        dt.datetime(2020, 1, 1),
        "GAS_WELL",
        "gas_well ",
        "",
        "NOT_EVALUATED",
    ],
)
def test_invalid_source_fluid_class_is_refused(bad):
    frame = pd.DataFrame(
        {
            "source_fluid_class": pd.Series([bad, None], dtype=object),
            "gas_mcf_per_day": [1.0, 1.0],
            "oil_bbl_per_day": [5.0, 5.0],
        }
    )
    with pytest.raises(ValueError, match="source_fluid_class"):
        classify_fluid(frame)


def test_null_source_fluid_class_lets_rates_decide():
    frame = pd.DataFrame(
        {
            "source_fluid_class": pd.Series([np.nan, pd.NA, None], dtype=object),
            "gas_mcf_per_day": [230.0, 230.1, 1.0],
            "oil_bbl_per_day": [2.3, 2.3, 5.0],
        }
    )
    assert list(classify_fluid(frame)["fluid_class"]) == [
        FLUID_OIL,
        FLUID_GAS,
        FLUID_OIL,
    ]
