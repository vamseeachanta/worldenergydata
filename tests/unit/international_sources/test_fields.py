"""Offline contract checks for the international fields snapshot."""

import csv
from collections import Counter
from dataclasses import fields
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
import yaml

from worldenergydata.international_sources.fields import (
    DEFAULT_PATH,
    Field,
    check_freshness,
    load_fields,
)


def test_field_history_and_production_boundaries():
    india = {record.field: record for record in load_fields(country="india")}
    assert india["MJ"].discovery_year == 2013
    assert india["MJ"].first_production_year == 2023
    assert india["D1/D3"].status == "ceased"
    assert india["D1/D3"].block == "KG-DWN-98/3"
    assert india["Cluster 2"].block == "KG-DWN-98/2"
    assert india["Cluster 2"].first_production_year == 2020
    assert all(
        row.gas_value is None for row in india.values() if row.block == "KG-DWN-98/3"
    )
    assert india["Bassein"].gas_value is None
    assert india["Bassein"].first_production_year == 1988
    nashpa = load_fields(country="Pakistan", field="Nashpa")[0]
    assert (nashpa.oil_value, nashpa.oil_unit, nashpa.oil_period) == (
        10220,
        "bbl/d",
        "FY2025-26",
    )
    assert india["Mumbai High"].oil_period != india["Mumbai High"].gas_period
    assert load_fields(country="Pakistan", field="sui")[0].gas_unit == "MMscf/d"
    assert load_fields(field="Mya")[0].gas_value is None
    assert load_fields(country="Sri Lanka", field="Mya") == []


def test_bangladesh_published_field_values():
    data = load_fields(country="Bangladesh")
    producing = [row for row in data if row.status == "producing"]
    assert len(producing) == 20
    assert all(
        row.gas_unit == "Bcf" and row.gas_period == "FY2024-25" for row in producing
    )
    # Sum of published rows differs from the printed grand total of 696.10.
    assert sum(row.gas_value for row in producing) == pytest.approx(696.07)
    assert {row.field: row.gas_value for row in data}["Bibiyana"] == 347.47


def test_catalog_and_provenance():
    data = load_fields()
    assert Counter(row.verification for row in data) == {
        "primary_only": 40,
        "gem_only": 3,
        "cross_checked": 30,
    }
    assert len({row.gem_url for row in data if row.gem_url}) == 31
    root = Path(__file__).resolve().parents[3]
    folder = root / "data/catalog"
    catalog = yaml.safe_load((folder / "data-catalog.yml").read_text(encoding="utf-8"))
    registry = yaml.safe_load(
        (folder / "source-registry.yml").read_text(encoding="utf-8")
    )
    module = catalog["modules"]["fields_international"]
    source = registry["modules"]["fields_international"]
    (entry,) = module["datasets"]
    assert root / entry["path"] == DEFAULT_PATH
    assert entry["size_bytes"] == DEFAULT_PATH.stat().st_size
    assert entry["row_count"] == len(data)
    assert entry["columns"] == [item.name for item in fields(Field)]
    assert entry["source_url"] == source["datasets"][entry["name"]]["source_url"]
    assert entry["update_frequency"] == source["default_update_frequency"] == "annual"
    assert (root / module["documentation"]["data_dictionary"]).is_file()


def sample_file(tmp_path, **changes):
    with DEFAULT_PATH.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    sample = next(row for row in rows if row["field"] == "Titas")
    path = tmp_path / "fields.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=sample.keys())
        writer.writeheader()
        first = next(row for row in rows if row["field"] == "D1/D3")
        writer.writerow({**first, "accessed_on": "2026-12-16"})
        writer.writerow({**sample, **changes})
    return path


@pytest.mark.parametrize(
    "changes",
    [
        {"field": "d1/d3", "country": "India"},
        {"source_url": ""},
        {"source_url": "https://hcu.gov.bd:65536/"},
        {"supporting_urls": "https://hcu.gov.bd:bad/"},
        {
            "source_url": "https://gem.wiki/",
            "gem_url": "https://www.gem.wiki/Main_Page",
            "verification": "cross_checked",
            "production_source": "primary",
        },
        {"gem_url": "https://example.org/record"},
        {"verification": "gem_only"},
        {"discovery_year": "1980"},
        {"first_production_year": "0"},
        {"setting": "subsea"},
        {"gas_value": "NaN"},
        {"oil_value": "-1", "oil_unit": "million bbl", "oil_period": "2023"},
        {"gas_period": "FY2024-26"},
        {"gas_period": "1950"},
        {"gas_unit": ""},
        {"gas_unit": "bbl"},
        {"production_source": ""},
        {"accessed_on": "not a date"},
        {"accessed_on": "20261216"},
    ],
)
def test_invalid_row_fails_even_when_filtered_out(tmp_path, changes):
    with pytest.raises(ValueError, match="fields.csv:3"):
        load_fields(sample_file(tmp_path, **changes), country="Pakistan")


def test_access_age_is_independent_of_production_year(tmp_path):
    reviewed = date(2026, 12, 16)
    path = sample_file(tmp_path, accessed_on=reviewed.isoformat(), gas_period="2020")
    check_freshness(path, as_of=reviewed + timedelta(days=400))
    for day in (reviewed + timedelta(days=401), reviewed - timedelta(days=1)):
        with pytest.raises(ValueError, match="access date"):
            check_freshness(path, as_of=day)


def test_rejects_missing_header_and_empty_dataset(tmp_path):
    path = tmp_path / "empty.csv"
    path.write_text("country,field\n", encoding="utf-8")
    with pytest.raises(ValueError, match="header"):
        load_fields(path)
    path.write_text(
        DEFAULT_PATH.read_text(encoding="utf-8").splitlines()[0], encoding="utf-8"
    )
    with pytest.raises(ValueError, match="empty"):
        load_fields(path)


@pytest.mark.parametrize("as_of", [False, 0, ""])
def test_freshness_rejects_invalid_reference_dates(tmp_path, as_of):
    with pytest.raises(ValueError, match="as_of"):
        check_freshness(sample_file(tmp_path), as_of=as_of)


def test_freshness_uses_calendar_day_of_datetime(tmp_path):
    path = sample_file(tmp_path, accessed_on="2026-12-16")
    check_freshness(path, as_of=datetime(2026, 12, 26, 12))


def test_gem_alias_cannot_supply_primary_production(tmp_path):
    sources = dict(
        source_url="https://gem.wiki/Main_Page",
        gem_url="https://www.gem.wiki/Main_Page",
        verification="gem_only",
    )
    with pytest.raises(ValueError, match="production source"):
        load_fields(sample_file(tmp_path, **sources, production_source="primary"))
    records = load_fields(sample_file(tmp_path, **sources, production_source="gem"))
    assert records[-1].verification == "gem_only"
