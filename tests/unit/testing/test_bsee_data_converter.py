"""Regression checks for synthetic BSEE records."""

import random
from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from worldenergydata.testing.data.bsee_data_converter import BSEEDataConverter


@pytest.fixture(autouse=True)
def restore_seeds():
    state = random.getstate()
    numpy_state = np.random.get_state()
    yield
    random.setstate(state)
    np.random.set_state(numpy_state)


def test_api_number_fields():
    converter = BSEEDataConverter(seed=42)
    for _ in range(100):
        api = converter.generate_api_number()
        assert len(api) == 12 and api.isascii() and api.isdigit()
        assert api.startswith("17104")
        assert 1 <= int(api[5:10]) <= 60000


@pytest.mark.parametrize(
    "state,county", [("177", "104"), ("17", "12"), ("1a", "104"), ("17", "10x")]
)
def test_api_rejects_invalid_codes(state, county):
    with pytest.raises(ValueError):
        BSEEDataConverter().generate_api_number(state, county)


def test_production_uses_calendar_months():
    data = BSEEDataConverter(seed=42).generate_production_data(1, 3)
    assert data.PRODUCTION_DATE.tolist() == ["202001", "202002", "202003"]


@pytest.mark.parametrize("year,days", [(2021, 28), (2020, 29)])
def test_february_limits_days_and_volumes(year, days):
    row = (
        BSEEDataConverter(seed=14)
        .generate_production_data(1, 1, datetime(year, 2, 1))
        .iloc[0]
    )
    assert row.DAYS_ON_PROD == days
    for fluid, rate in [("O", "OIL"), ("G", "GAS"), ("W", "WTR")]:
        # Rates are rounded to tenths and volumes to whole units.
        assert row[f"MON_{fluid}_PROD_VOL"] == pytest.approx(
            days * row[f"AVG_{rate}_RATE"], abs=days * 0.05 + 0.5
        )


def test_perforation_vertical_displacement_fits_measured_interval():
    perf = BSEEDataConverter(seed=42).generate_completion_data(["177104123400"]).iloc[0]
    assert (
        0
        <= perf.PERF_BOTTOM_TVD - perf.PERF_TOP_TVD
        <= perf.PERF_BOTTOM_MD - perf.PERF_TOP_MD
    )


def test_saved_production_joins_wells_and_leases(tmp_path):
    files = BSEEDataConverter(seed=42).save_test_data(tmp_path)
    production = pd.read_csv(files["production"])
    wells = pd.read_csv(files["wells"])
    leases = pd.read_csv(files["leases"])
    completions = pd.read_csv(files["completions"])
    assert len(production) == 120
    assert (
        len(production.merge(leases, on="LEASE_NUMBER", validate="many_to_one")) == 120
    )
    joined = production.merge(
        wells, on=["API_WELL_NUMBER", "WELL_NAME"], validate="many_to_one"
    )
    assert joined.groupby("API_WELL_NUMBER").size().tolist() == [24] * 5
    assert joined.LEASE_NUMBER.equals(joined.SURFACE_LEASE_NUMBER)
    assert (
        len(completions.merge(wells, on="API_WELL_NUMBER", validate="one_to_one")) == 5
    )
