"""Unit labels and estimate provenance for the EIA US loaders (#1605).

All loader records here are synthetic. The built-in country estimates are
checked for provenance fields only; their values are pinned so that a
provenance change cannot alter a number.
"""

import pytest

from worldenergydata.eia_us.international.country_production import (
    MOCK_COUNTRY_PRODUCTION,
    VALUE_STATUSES,
    CountryProductionLoader,
)
from worldenergydata.eia_us.production.alaska_production import (
    AlaskaFieldRecord,
    AlaskaProductionLoader,
)
from worldenergydata.eia_us.production.basin_production import (
    BasinProductionLoader,
    BasinRecord,
)
from worldenergydata.eia_us.production.drilling_productivity import (
    DrillingProductivityReport,
)

ALASKA = {"period": "2024-02", "field": "F", "crude_bopd": 10.0, "ngl_bopd": 1.0}
BASIN = {
    "period": "2024-02",
    "basin": "B",
    "rig_count": 3,
    "new_well_ip_bopd": 5.0,
    "legacy_decline_bopd": -2.0,
    "total_production_bopd": 100.0,
}
COUNTRY = {"country": "C", "year": 2023, "production_kbd": 7.0}

BASIN_UNITS = {
    "rig_count": "rigs",
    "new_well_ip_bopd": "bbl/d",
    "legacy_decline_bopd": "bbl/d",
    "total_production_bopd": "bbl/d",
}
ALASKA_UNITS = {"crude_bopd": "bbl/d", "ngl_bopd": "bbl/d"}
ALASKA_ANNUAL_UNITS = {"months": "months", "crude_bbl": "bbl", "ngl_bbl": "bbl"}
COUNTRY_UNITS = {"production_kbd": "thousand bbl/d"}

LOADS = [
    pytest.param(BasinProductionLoader, BASIN, BASIN_UNITS, id="basin"),
    pytest.param(AlaskaProductionLoader, ALASKA, ALASKA_UNITS, id="alaska"),
    pytest.param(CountryProductionLoader, COUNTRY, COUNTRY_UNITS, id="country"),
]


@pytest.mark.parametrize(("loader", "record", "units"), LOADS)
def test_loaded_frame_states_its_units(loader, record, units):
    frame = loader().load([record])
    assert frame.attrs["units"] == units


@pytest.mark.parametrize(("loader", "record", "units"), LOADS)
def test_empty_frame_states_its_units(loader, record, units):
    assert loader().load([]).attrs["units"] == units


@pytest.mark.parametrize(("loader", "record", "units"), LOADS)
def test_every_quantity_column_has_a_unit(loader, record, units):
    frame = loader().load([record])
    labels = {"period", "basin", "field", "country", "year"}
    assert set(frame.columns) - labels == set(frame.attrs["units"])


@pytest.mark.parametrize(("loader", "record", "units"), LOADS)
def test_loader_units_are_the_class_definition(loader, record, units):
    assert loader.UNITS == units


def test_alaska_annual_total_states_volume_units():
    loader = AlaskaProductionLoader()
    annual = loader.annual_total(loader.load([ALASKA]))
    assert annual.attrs["units"] == ALASKA_ANNUAL_UNITS
    empty = loader.annual_total(loader.load([]))
    assert empty.attrs["units"] == ALASKA_ANNUAL_UNITS


def test_records_state_their_units():
    assert BasinRecord.UNITS == BASIN_UNITS
    assert AlaskaFieldRecord.UNITS == ALASKA_UNITS


def test_drilling_productivity_frame_keeps_basin_units():
    frame = DrillingProductivityReport().load_all_basins([BASIN])
    assert frame.attrs["units"] == BASIN_UNITS


# The values shipped before provenance was added. They must not change.
PINNED_ESTIMATES = [
    ("United States", 12900),
    ("Saudi Arabia", 11900),
    ("Russia", 10800),
    ("Canada", 5600),
    ("Iraq", 4400),
    ("China", 4200),
    ("UAE", 4000),
    ("Brazil", 3700),
    ("Iran", 3400),
    ("Kuwait", 2700),
    ("Norway", 1900),
    ("Mexico", 1900),
    ("Kazakhstan", 1900),
    ("Libya", 1200),
    ("Nigeria", 1200),
    ("Venezuela", 800),
    ("Algeria", 1000),
    ("Angola", 1100),
    ("Oman", 1000),
    ("UK", 700),
    ("Ecuador", 480),
    ("Malaysia", 560),
    ("Argentina", 640),
    ("Colombia", 750),
    ("Azerbaijan", 680),
]

PROVENANCE = ("source", "source_revision", "retrieved", "value_status", "unit")


def test_builtin_estimate_values_are_unchanged():
    assert [
        (r["country"], r["production_kbd"]) for r in MOCK_COUNTRY_PRODUCTION
    ] == PINNED_ESTIMATES
    assert {r["year"] for r in MOCK_COUNTRY_PRODUCTION} == {2023}


@pytest.mark.parametrize(
    "estimate", MOCK_COUNTRY_PRODUCTION, ids=lambda r: r["country"]
)
def test_builtin_estimate_carries_provenance(estimate):
    for name in PROVENANCE:
        assert isinstance(estimate.get(name), str) and estimate[name].strip(), name
    assert estimate["value_status"] in VALUE_STATUSES
    assert estimate["unit"] == COUNTRY_UNITS["production_kbd"]


@pytest.mark.parametrize(
    "estimate", MOCK_COUNTRY_PRODUCTION, ids=lambda r: r["country"]
)
def test_builtin_estimate_is_published_only_with_a_known_source(estimate):
    known = all(
        estimate[name] != "unknown"
        for name in ("source", "source_revision", "retrieved")
    )
    if estimate["value_status"] == "published":
        assert known
    else:
        assert estimate.get("note"), "an unconfirmed value needs its footnote"


def test_no_builtin_estimate_is_presented_as_published_today():
    """The repository records no revision or retrieval date for these numbers."""
    assert {r["value_status"] for r in MOCK_COUNTRY_PRODUCTION} == {"unknown"}
    assert {r["source_revision"] for r in MOCK_COUNTRY_PRODUCTION} == {"unknown"}
    assert {r["retrieved"] for r in MOCK_COUNTRY_PRODUCTION} == {"unknown"}


def test_loading_builtin_estimates_keeps_their_status():
    frame = CountryProductionLoader().load(MOCK_COUNTRY_PRODUCTION)
    assert list(frame.columns) == ["country", "year", "production_kbd"]
    assert frame.attrs["value_status"] == ["unknown"]


def test_loading_records_without_status_states_none():
    assert CountryProductionLoader().load([COUNTRY]).attrs["value_status"] == []
