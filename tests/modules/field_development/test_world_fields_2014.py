"""The public 2014 world field list: counts, keys, units, columns and default loading."""

import csv
import json
from pathlib import Path

import pytest
import yaml

from worldenergydata.field_development import subseaiq
from worldenergydata.field_development.data_availability import (
    WITHHELD_DATASETS,
    DatasetUnavailableError,
    load_withheld_dataset,
)

ROOT = Path(__file__).resolve().parents[3]
MODULE = ROOT / "data/modules/offshore_assets"
CURATED = MODULE / "curated"
FIELDS = CURATED / "world_fields_2014.csv"
FACILITIES = CURATED / "world_facilities_2014.csv"
CHECK = CURATED / "world_fields_2014_depth_check.csv"
SNAPSHOT = "2014-08-07"
#: Columns of the compiled source that must never reach the public tables.
PRIVATE_COLUMNS = {
    "FIELD_ID",
    "FACILITY_ID",
    "PROJECT",
    "BASE_NAME",
    "NAME_QUALIFIER",
    "RESERVE_TYPE",
    "DISCOVERY_DATE",
    "PRODUCTION_START",
    "WATER_DEPTH_FT",
    "DEV_COST_USD",
    "DUTY",
    "REGION",
    "LOCATION",
    "SERVED_PROJECT",
    "SERVED_PROJECT_ID",
    "DESCRIPTION",
    "NOTES",
    "CAPACITY",
    "PICTURE",
    "IMAGE",
    "CONTACT",
}


def rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, strict=True))


@pytest.fixture(scope="module")
def fields():
    return rows(FIELDS)


@pytest.fixture(scope="module")
def facilities():
    return rows(FACILITIES)


@pytest.fixture(scope="module")
def check():
    return rows(CHECK)


@pytest.fixture
def no_private_setting(monkeypatch):
    for name in subseaiq.PRIVATE_SETTINGS:
        monkeypatch.delenv(name, raising=False)


def test_row_counts(fields, facilities, check):
    assert len(fields) == 2149
    assert sum(bool(r["WATER_DEPTH_M"]) for r in fields) == 1736
    assert len({r["COUNTRY_CODE"] for r in fields if r["COUNTRY_CODE"]}) == 84
    assert len(facilities) == 836
    assert len(check) == 244


def test_unique_keys(fields, facilities):
    assert len({r["FIELD_KEY"] for r in fields}) == len(fields)
    assert len({r["FACILITY_KEY"] for r in facilities}) == len(facilities)
    assert all(r["FIELD_KEY"].startswith("OGF-") for r in fields)
    assert all(r["FACILITY_KEY"].startswith("OGP-") for r in facilities)


@pytest.mark.parametrize("path", [FIELDS, FACILITIES])
def test_depth_is_metres_in_range(path):
    depths = [float(r["WATER_DEPTH_M"]) for r in rows(path) if r["WATER_DEPTH_M"]]
    assert depths and min(depths) >= 1 and max(depths) <= 4500
    schema = yaml.safe_load((MODULE / "schema.yaml").read_text(encoding="utf-8"))
    spec = next(d for d in schema["datasets"] if d["name"] == path.name)
    [column] = [c for c in spec["columns"] if c["name"] == "WATER_DEPTH_M"]
    assert column["unit"] == "m"


@pytest.mark.parametrize("path", [FIELDS, FACILITIES, CHECK])
def test_columns_match_schema_and_hold_no_private_column(path):
    with path.open(encoding="utf-8", newline="") as stream:
        header = next(csv.reader(stream))
    schema = yaml.safe_load((MODULE / "schema.yaml").read_text(encoding="utf-8"))
    spec = next(d for d in schema["datasets"] if d["name"] == path.name)
    assert header == [c["name"] for c in spec["columns"]]
    assert not PRIVATE_COLUMNS & set(header)


@pytest.mark.parametrize("path", [FIELDS, FACILITIES])
def test_every_row_is_dated_2014_and_cites_its_page(path):
    for row in rows(path):
        assert row["SNAPSHOT_DATE"] == SNAPSHOT
        assert row["SOURCE_URL"] == (
            "http://www.subseaiq.com/data/Project.aspx?project_id="
            + row["SOURCE_PROJECT_ID"]
        )
        assert not row["STATUS_AS_OF"] or row["STATUS_AS_OF"] <= SNAPSHOT


def test_confirmation_counts(fields):
    counts = {}
    for row in fields:
        counts[row["CONFIRMATION"]] = counts.get(row["CONFIRMATION"], 0) + 1
        if row["CONFIRMATION"] != "confirmed":
            assert not row["CONFIRMED_BY"]
    assert counts == {
        "confirmed": 282,
        "later_phase_only": 7,
        "doubtful": 135,
        "not_confirmed": 1725,
    }


def test_depth_check_is_consistent(fields, check):
    by_key = {r["FIELD_KEY"]: r for r in fields}
    for row in check:
        field = by_key[row["FIELD_KEY"]]
        assert field["CONFIRMATION"] == "confirmed"
        assert float(row["CATALOGUE_DEPTH_M"]) == float(field["WATER_DEPTH_M"])
        regulator = float(row["REGULATOR_DEPTH_M"])
        difference = float(row["CATALOGUE_DEPTH_M"]) - regulator
        assert float(row["DIFFERENCE_M"]) == pytest.approx(difference, abs=0.06)
        within = abs(difference) <= 0.05 * regulator
        assert row["WITHIN_5_PCT"] == ("Y" if within else "N")
    assert sum(r["WITHIN_5_PCT"] == "Y" for r in check) == 204
    assert {r["REGULATOR"] for r in check} == {"Sodir", "BOEM"}


def test_default_loader_needs_no_setting(no_private_setting):
    loaded = subseaiq.load_subseaiq_fields()
    assert len(loaded) == 2149
    assert {f.data_source for f in loaded} == {subseaiq.PUBLIC_SOURCE}
    assert sum(f.water_depth_m is not None for f in loaded) == 1736
    enriched = subseaiq.load_subseaiq_fields(enrich_facilities=True)
    assert sum(f.concept_type is not None for f in enriched) > 900
    assert sum(f.operator is not None for f in enriched) > 900
    crosswalk = subseaiq.build_bsee_crosswalk([])
    assert len(crosswalk) == 333


def test_only_published_tables_leave_the_withheld_list():
    assert "fields.csv" not in WITHHELD_DATASETS
    assert "production_facilities.csv" not in WITHHELD_DATASETS
    for name in (
        "subseaiq_hosts.csv",
        "drilling_rigs.csv",
        "jackups.csv",
        "country_centroids.csv",
        "subseaiq_bsee_block_crosswalk.csv",
        "bsee_field_crosswalk.csv",
    ):
        with pytest.raises(DatasetUnavailableError):
            load_withheld_dataset(name)


def test_metadata_lists_the_public_tables():
    metadata = json.loads((MODULE / "_metadata.json").read_text(encoding="utf-8"))
    names = {row["name"] for row in metadata["files"]}
    assert {FIELDS.name, FACILITIES.name, CHECK.name} <= names
    withheld = {row["name"] for row in metadata["withheld_datasets"]}
    assert withheld == set(WITHHELD_DATASETS)
