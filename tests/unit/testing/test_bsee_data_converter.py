"""Regression checks for synthetic BSEE records."""

import random
from datetime import datetime, timedelta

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
        assert api.startswith("60811")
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


def test_saved_wells_match_lease_bounds(tmp_path):
    files = BSEEDataConverter(seed=42).save_test_data(tmp_path)
    wells = pd.read_csv(files["wells"], dtype={"API_WELL_NUMBER": str})
    leases = pd.read_csv(files["leases"])
    rows = wells.merge(
        leases,
        left_on="SURFACE_LEASE_NUMBER",
        right_on="LEASE_NUMBER",
        validate="many_to_one",
    )
    assert len(rows) == len(wells) == 5
    assert rows.WATER_DEPTH.between(rows.WATER_DEPTH_MIN, rows.WATER_DEPTH_MAX).all()
    assert rows.SURFACE_AREA_CODE.equals(rows.LEASE_AREA_CODE)
    assert rows.SURFACE_BLOCK_NUMBER.equals(rows.LEASE_BLOCK_NUMBER)
    assert (rows.LEASE_EFF_DATE <= rows.WELL_SPUD_DATE).all()
    assert (rows.WELL_SPUD_DATE < rows.WELL_COMPLETION_DATE).all()
    assert (rows.WELL_COMPLETION_DATE <= rows.LEASE_EXPIR_DATE).all()


def test_lease_area_determines_api():
    converter = BSEEDataConverter(seed=42)
    leases = converter.generate_lease_data(4)
    leases["LEASE_AREA_CODE"] = ["GC", "MC", "WR", "AT"]
    wells = converter.generate_well_data(4, leases=leases.to_dict("records"))
    assert wells.API_WELL_NUMBER.str[:5].tolist() == [
        "60811",
        "60817",
        "60812",
        "60818",
    ]


INVALID = (
    True,
    np.bool_(False),
    np.ma.masked,
    None,
    np.nan,
    np.int32(1),
    np.timedelta64(1, "D"),
    np.datetime64("2026-01-01"),
    timedelta(days=1),
    datetime(2026, 1, 1),
    1j,
    " ",
)


def test_converter_input_domains(tmp_path):
    converter = BSEEDataConverter(seed=42)
    for bad in INVALID:
        with pytest.raises((TypeError, ValueError)):
            converter.generate_well_data(num_wells=bad)
        for bounds in (bad, (bad, 7000), (0, bad)):
            with pytest.raises((TypeError, ValueError)):
                converter.generate_well_data(water_depth_range=bounds)
        with pytest.raises((TypeError, ValueError)):
            converter.generate_well_data(leases=bad)
        for field in ("state_code", "county_code"):
            with pytest.raises(ValueError):
                converter.generate_api_number(**{field: bad})
        with pytest.raises(ValueError):
            converter.save_test_data(tmp_path, bad)
        with pytest.raises(ValueError):
            converter.save_test_data(bad)
    for bounds in ((2, 1), (1,), (-1, 1000)):
        with pytest.raises(ValueError):
            converter.generate_well_data(water_depth_range=bounds)
    with pytest.raises(ValueError):
        converter.save_test_data(tmp_path, "../outside")


def test_invalid_lease_records():
    converter = BSEEDataConverter(seed=42)
    lease = converter.generate_lease_data(1).to_dict("records")[0]
    for field in (
        "LEASE_NUMBER",
        "LEASE_AREA_CODE",
        "LEASE_BLOCK_NUMBER",
        "WATER_DEPTH_MIN",
        "WATER_DEPTH_MAX",
        "LEASE_EFF_DATE",
        "LEASE_EXPIR_DATE",
    ):
        for bad in (*INVALID, "bad"):
            with pytest.raises((TypeError, ValueError)):
                converter.generate_well_data(leases=[{**lease, field: bad}])
    with pytest.raises(KeyError):
        converter.generate_well_data(leases=[{}])
    with pytest.raises(ValueError):
        converter.generate_well_data(leases=[lease], water_depth_range=(1, 2))
