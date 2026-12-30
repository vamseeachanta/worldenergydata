"""Spain CORES adapter: joining separate oil and gas frames (#1164).

``SpainCoresAdapter._merge_product_frames`` joins a loader's oil and gas
frames on field name, year and month. A missing field name must not join
another missing name (two unknown fields read as one), and a repeated key
must not copy the other product's volume onto each repeat.
"""

import datetime

import numpy as np
import pandas as pd
import pytest

from worldenergydata.production.unified.adapters.spain_cores_adapter import (
    SpainCoresAdapter,
)
from worldenergydata.production.unified.query import ProductionQuery


class _ProductLoader:
    def __init__(self, oil, gas):
        self._oil = pd.DataFrame(oil)
        self._gas = pd.DataFrame(gas)

    def load_oil_production(self):
        return self._oil.copy()

    def load_gas_production(self):
        return self._gas.copy()


def _fetch(oil, gas):
    adapter = SpainCoresAdapter(loader=_ProductLoader(oil, gas))
    return adapter.fetch(ProductionQuery(regions=["spain"]))


@pytest.mark.parametrize("missing", [None, np.nan, pd.NA, "", "  "])
def test_missing_field_names_do_not_join_each_other(missing):
    oil = [{"field_name": missing, "year": 2024, "month": 1, "oil_bbl": 100.0}]
    gas = [{"field_name": missing, "year": 2024, "month": 1, "gas_mcf": 500.0}]
    out = _fetch(oil, gas)
    # Two rows of unknown origin: nothing shows the oil and the gas come
    # from one field, so neither row may claim both volumes.
    assert len(out) == 2
    assert out["field_name"].isna().all()
    assert out["oil_bbl"].sum() == 100.0
    assert out["gas_mcf"].sum() == 500.0
    oil_row = out[out["oil_bbl"].notna()]
    assert oil_row["gas_mcf"].isna().all()


def test_named_field_still_joins_oil_and_gas_with_numpy_int_keys():
    oil = pd.DataFrame(
        {
            "field_name": ["Ayoluengo", None],
            "year": np.array([2024, 2024], dtype=np.int32),
            "month": np.array([1, 1], dtype=np.int32),
            "oil_bbl": [73.3, 10.0],
        }
    )
    gas = pd.DataFrame(
        {
            "field_name": ["Ayoluengo"],
            "year": np.array([2024], dtype=np.int64),
            "month": np.array([1], dtype=np.int64),
            "gas_mcf": [3290.0],
        }
    )
    out = _fetch(oil, gas)
    assert len(out) == 2
    named = out[out["field_name"] == "Ayoluengo"]
    assert len(named) == 1
    assert named["oil_bbl"].iloc[0] == 73.3
    assert named["gas_mcf"].iloc[0] == 3290.0
    assert out["oil_bbl"].sum() == pytest.approx(83.3)
    assert out["gas_mcf"].sum() == 3290.0


def test_repeated_key_is_refused_not_multiplied():
    # Two oil rows for one field-month; main copied the one gas volume onto
    # both, so the gas total doubled (6,580 Mcf against 3,290).
    oil = [
        {"field_name": "Ayoluengo", "year": 2024, "month": 1, "oil_bbl": 73.3},
        {"field_name": "Ayoluengo", "year": 2024, "month": 1, "oil_bbl": 10.0},
    ]
    gas = [{"field_name": "Ayoluengo", "year": 2024, "month": 1, "gas_mcf": 3290.0}]
    with pytest.raises(ValueError, match="more than one row"):
        _fetch(oil, gas)


def test_repeated_calendar_month_is_refused():
    oil = [
        {"field_name": "Ayoluengo", "year": 2024, "month": "01", "oil_bbl": 100.0},
        {"field_name": "Ayoluengo", "year": 2024, "month": "1", "oil_bbl": 100.0},
    ]
    gas = [{"field_name": "Ayoluengo", "year": 2024, "month": "1", "gas_mcf": 500.0}]
    with pytest.raises(ValueError, match="more than one row"):
        _fetch(oil, gas)


def test_text_period_joins_integer_period():
    oil = [{"field_name": "Ayoluengo", "year": "2024", "month": "01", "oil_bbl": 100.0}]
    gas = [{"field_name": "Ayoluengo", "year": 2024, "month": 1, "gas_mcf": 500.0}]
    out = _fetch(oil, gas)
    assert len(out) == 1
    assert out["oil_bbl"].iloc[0] == 100.0
    assert out["gas_mcf"].iloc[0] == 500.0


@pytest.mark.parametrize("month", ["00", "13"])
def test_unbounded_fetch_rejects_invalid_text_month_with_integer_gas_month(month):
    oil = [{"field_name": "A", "year": 2024, "month": month, "oil_bbl": 100.0}]
    gas = [{"field_name": "A", "year": 2024, "month": 1, "gas_mcf": 500.0}]
    with pytest.raises(ValueError, match="month"):
        _fetch(oil, gas)


@pytest.mark.parametrize("month", [1.5, 12.5, np.nextafter(1.0, 2.0)])
def test_fractional_month_cannot_join_a_text_month(month):
    oil = [{"field_name": "A", "year": 2024, "month": month, "oil_bbl": 100.0}]
    gas = [
        {"field_name": "A", "year": 2024, "month": str(int(month)), "gas_mcf": 500.0}
    ]
    with pytest.raises(ValueError, match="month"):
        _fetch(oil, gas)


@pytest.mark.parametrize("bounds", [{}, {"start": "2024-01", "end": "2024-12"}])
def test_timestamp_year_is_refused_before_date_filtering(bounds):
    year = pd.Timestamp("2024-01-01")
    oil = [{"field_name": "A", "year": year, "month": 1, "oil_bbl": 100.0}]
    gas = [{"field_name": "A", "year": 2024, "month": 1, "gas_mcf": 500.0}]
    adapter = SpainCoresAdapter(loader=_ProductLoader(oil, gas))
    with pytest.raises(ValueError, match="year"):
        adapter.fetch(ProductionQuery(regions=["spain"], **bounds))


@pytest.mark.parametrize("column", ["year", "month"])
@pytest.mark.parametrize(
    "invalid",
    [
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        None,
        pd.NA,
        pd.NaT,
        np.inf,
        np.uint64(2**63),
        2024.5,
        1 + 0j,
        np.datetime64("2024-01-01"),
        np.timedelta64(1, "ns"),
        datetime.timedelta(days=1),
        datetime.date(2024, 1, 1),
        datetime.time(1),
        "1_0",
        "1.0",
        "1e0",
        "",
    ],
)
def test_invalid_period_is_refused_even_without_a_field_name(column, invalid):
    gas = pd.DataFrame([{"field_name": None, "year": 2024, "month": 1, "gas_mcf": 5.0}])
    gas[column] = pd.Series([invalid], dtype=object)
    with pytest.raises(ValueError, match=column):
        _fetch([], gas)


def test_missing_name_column_values_with_all_nan_volume_column():
    oil = [{"field_name": None, "year": 2024, "month": 2, "oil_bbl": np.nan}]
    gas = [{"field_name": "Ayoluengo", "year": 2024, "month": 2, "gas_mcf": 1.0}]
    out = _fetch(oil, gas)
    assert len(out) == 2
    assert out["gas_mcf"].sum() == 1.0
    assert out["oil_bbl"].isna().all()


@pytest.mark.parametrize("pad", ["Ayoluengo ", " Ayoluengo", "Ayoluengo\t"])
def test_repeated_key_with_padded_name_is_refused(pad):
    # The second oil row differs only by whitespace. The output strips names,
    # so it would show two Ayoluengo rows for January 2024 (73.3 bbl with
    # 3,290 Mcf, and 10 bbl with no gas) while the totals still balance.
    oil = [
        {"field_name": "Ayoluengo", "year": 2024, "month": 1, "oil_bbl": 73.3},
        {"field_name": pad, "year": 2024, "month": 1, "oil_bbl": 10.0},
    ]
    gas = [{"field_name": "Ayoluengo", "year": 2024, "month": 1, "gas_mcf": 3290.0}]
    with pytest.raises(ValueError, match="more than one row"):
        _fetch(oil, gas)


def test_padded_oil_name_joins_unpadded_gas_name():
    # One field-month, written "Ayoluengo " in the oil frame and "Ayoluengo"
    # in the gas frame: one row with 73.3 bbl and 3,290 Mcf, not two.
    oil = pd.DataFrame(
        {
            "field_name": ["Ayoluengo "],
            "year": np.array([2024], dtype=np.int32),
            "month": np.array([1], dtype=np.int32),
            "oil_bbl": [73.3],
        }
    )
    gas = pd.DataFrame(
        {
            "field_name": ["Ayoluengo"],
            "year": np.array([2024], dtype=np.int64),
            "month": np.array([1], dtype=np.int64),
            "gas_mcf": [3290.0],
        }
    )
    out = _fetch(oil, gas)
    assert len(out) == 1
    assert out["field_name"].iloc[0] == "Ayoluengo"
    assert out["oil_bbl"].iloc[0] == 73.3
    assert out["gas_mcf"].iloc[0] == 3290.0


def test_padded_names_with_no_gas_column_values():
    # A gas frame whose only row is unnamed and has no reading: the padded
    # oil row keeps its name and volume, the gas row stays apart.
    oil = [{"field_name": " Ayoluengo ", "year": 2024, "month": 3, "oil_bbl": 5.0}]
    gas = [{"field_name": np.nan, "year": 2024, "month": 3, "gas_mcf": np.nan}]
    out = _fetch(oil, gas)
    assert len(out) == 2
    assert out["field_name"].tolist() == ["Ayoluengo", None]
    assert out["oil_bbl"].sum() == 5.0
    assert out["gas_mcf"].isna().all()
