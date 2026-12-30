"""The public 2014 world field list: counts, keys, units, columns and default loading."""

import csv
import json
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from scripts.field_development import build_world_fields_2014 as builder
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
    assert sum(bool(r["WATER_DEPTH_M"]) for r in fields) == 1735
    assert len({r["COUNTRY_CODE"] for r in fields if r["COUNTRY_CODE"]}) == 83
    assert len(facilities) == 836
    assert len(check) == 241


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
        "confirmed": 280,
        "later_phase_only": 7,
        "doubtful": 137,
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
    assert sum(r["WITHIN_5_PCT"] == "Y" for r in check) == 203
    assert {r["REGULATOR"] for r in check} == {"Sodir", "BOEM"}


def test_default_loader_needs_no_setting(no_private_setting):
    loaded = subseaiq.load_subseaiq_fields()
    assert len(loaded) == 2149
    assert {f.data_source for f in loaded} == {subseaiq.PUBLIC_SOURCE}
    assert sum(f.water_depth_m is not None for f in loaded) == 1735
    enriched = subseaiq.load_subseaiq_fields(enrich_facilities=True)
    assert sum(f.concept_type is not None for f in enriched) > 900
    assert sum(f.operator is not None for f in enriched) > 900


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


def test_gulf_crosswalk_uses_block_geography(no_private_setting):
    gulf = {r.field_name for r in subseaiq.build_bsee_crosswalk([])}
    assert {"Diamond", "Bonito", "Phobos", "Blueberry Hill", "Bluto"} <= gulf
    assert gulf.isdisjoint(
        {
            "Northstar",
            "Liberty",
            "Burger",
            "Crackerjack",
            "Beta",
            "Hondo",
            "Pescado",
            "Huna",
        }
    )
    assert len(subseaiq.build_bsee_crosswalk([], gom_only=False)) == 2149


def test_default_depth_corrections(no_private_setting):
    depths = {f.name: f.water_depth_m for f in subseaiq.load_subseaiq_fields()}
    assert depths["Dahoma"] == 1564
    assert depths["Oki East"] == pytest.approx(6800 * 0.3048)
    assert depths["Alvheim"] is None


@pytest.fixture
def source_fields(fields):
    return pd.DataFrame(fields).rename(
        columns={
            "SOURCE_PROJECT_ID": "FIELD_ID",
            "HOST_TYPE": "PROJECT_HOST_TYPES",
            "STATUS": "CURRENT_STATUS",
        }
    )


LINK_COLUMNS = ["FIELD_KEY", "PUBLIC_LIST", "PUBLIC_ID", "STATUS"]


def test_reject_homonyms(source_fields, fields, check):
    links = pd.DataFrame(
        [
            ["OGF-0574", "boem_field", "MC445", "matched"],
            ["OGF-2031", "sodir_field", "42002481", "matched"],
            ["OGF-2031", "sodir_discovery", "28975188", "matched"],
            ["OGF-2031", "world_project", "later", "matched"],
        ],
        columns=LINK_COLUMNS,
    )
    keys = set(links.FIELD_KEY)
    rebuilt = builder.build_fields(
        source_fields[source_fields.FIELD_KEY.isin(keys)], links
    )
    for table in (rebuilt, pd.DataFrame(fields)):
        rejected = table[table.FIELD_KEY.isin(keys)]
        assert rejected.CONFIRMATION.tolist() == ["doubtful", "doubtful"]
        assert (rejected.loc[:, "CONFIRMED_BY":"BOEM_FIELD_CODE"] == "").all().all()
    assert keys.isdisjoint(r["FIELD_KEY"] for r in check)


def test_reviewed_records_rebuild(source_fields, facilities, fields):
    raw = source_fields.set_index("FIELD_KEY")
    raw.loc[["OGF-0531", "OGF-1485", "OGF-0058"], "WATER_DEPTH_M"] = [
        "4390",
        "3840",
        "410",
    ]
    raw.loc["OGF-0022", ["COUNTRY", "COUNTRY_CODE"]] = ["Niger", "NE"]
    raw.loc["OGF-0943", ["COUNTRY", "COUNTRY_CODE"]] = ["US", "US"]
    raw.loc["OGF-0502", "DISCOVERY_YEAR"] = "2007"
    links = pd.DataFrame(
        [["OGF-0058", "sodir_field", "2845712", "matched"]], columns=LINK_COLUMNS
    )
    rebuilt = builder.build_fields(raw.reset_index(), links)
    for table in (rebuilt, pd.DataFrame(fields)):
        by_key = table.set_index("FIELD_KEY")
        assert by_key.loc["OGF-0022", ["COUNTRY", "COUNTRY_CODE"]].tolist() == [
            "Nigeria",
            "NG",
        ]
        assert by_key.loc["OGF-0943", ["COUNTRY", "COUNTRY_CODE"]].tolist() == [
            "Brazil",
            "BR",
        ]
        assert by_key.at["OGF-0502", "DISCOVERY_YEAR"] == "1975"
        assert by_key.at["OGF-0058", "WATER_DEPTH_M"] == ""
        assert by_key.at["OGF-0531", "WATER_DEPTH_M"] == "1564"
        assert by_key.at["OGF-1485", "WATER_DEPTH_M"] == "2072.64"
    facility = next(r for r in facilities if r["FACILITY_KEY"] == "OGP-0006")
    raw_facility = pd.DataFrame(
        [
            dict(
                facility,
                COUNTRY="Niger",
                COUNTRY_CODE="NE",
                FACILITY_ID="708",
                SERVED_PROJECT_ID="708",
                LOCATION="OML 113",
                CURRENT_STATUS="Prospect",
            )
        ]
    )
    for row in (builder.build_facilities(raw_facility).iloc[0], facility):
        assert (row["COUNTRY"], row["COUNTRY_CODE"]) == ("Nigeria", "NG")


@pytest.mark.parametrize("other", [[], [["other", "sodir_field", "1", "matched"]]])
def test_no_candidates_keeps_all_columns(source_fields, other):
    table = builder.build_fields(
        source_fields.head(1), pd.DataFrame(other, columns=LINK_COLUMNS)
    )
    assert list(table) == builder.FIELD_COLUMNS
    assert table.CONFIRMATION.tolist() == ["not_confirmed"]
    assert table.loc[0, "CONFIRMED_BY":"BOEM_FIELD_CODE"].tolist() == [""] * 4


def test_missing_depth_column(source_fields):
    raw = source_fields.head(1).drop(columns="WATER_DEPTH_M")
    links = pd.DataFrame(
        [[raw.FIELD_KEY.iloc[0], "sodir_field", "1", "matched"]], columns=LINK_COLUMNS
    )
    table = builder.build_fields(raw, links)
    assert table.WATER_DEPTH_M.tolist() == [""]
    assert builder.depth_check(table, ({"1": 100}, {}, {}), SNAPSHOT).empty


def test_invalid_depths_never_count(source_fields):
    invalid = [
        "NaN",
        "1,,2",
        "1_2",
        "bad",
        "inf",
        -1,
        0,
        True,
        np.bool_(True),
        np.ma.masked,
        np.nan,
        None,
        np.timedelta64(1, "D"),
        timedelta(days=1),
        np.datetime64("2014"),
        datetime(2014, 8, 7),
        1 + 2j,
        np.complex64(2),
    ]
    raw = source_fields.head(len(invalid)).copy()
    raw["WATER_DEPTH_M"] = pd.Series(invalid, dtype=object)
    links = pd.DataFrame(
        [[key, "sodir_field", "1", "matched"] for key in raw.FIELD_KEY],
        columns=LINK_COLUMNS,
    )
    table = builder.build_fields(raw, links)
    assert (table.WATER_DEPTH_M == "").all()
    assert all(subseaiq._float(v) is None for v in invalid)
    table["WATER_DEPTH_M"] = raw.WATER_DEPTH_M
    assert builder.depth_check(table, ({"1": 100}, {}, {}), SNAPSHOT).empty
    table["WATER_DEPTH_M"] = np.int32(100)
    for value in invalid:
        assert builder.depth_check(
            table.head(1), ({"1": value}, {}, {}), SNAPSHOT
        ).empty
    result = builder.depth_check(
        table.head(1), ({"1": np.int32(100)}, {}, {}), SNAPSHOT
    )
    assert result.WITHIN_5_PCT.tolist() == ["Y"]


def test_regulator_inputs_skip_invalid_depths():
    bad = [
        "NaN",
        "inf",
        True,
        np.timedelta64(1, "D"),
        np.ma.masked,
        1 + 2j,
        np.int32(100),
    ]
    values = pd.Series(bad, dtype=object)
    fixed = pd.DataFrame(
        dict(fclWaterDepth=values, fclBelongsToKind="FIELD", fclBelongsToS="1")
    )
    wells = pd.DataFrame(
        dict(wlbWaterDepth=values, wlbDiscoveryWellbore="YES", dscNpdidDiscovery="2")
    )
    sand = pd.DataFrame(dict(WDEP=values, BOEM_FIELD="MC1"))
    assert builder.regulator_depths(fixed, wells, sand) == (
        {"1": 100},
        {"2": 100},
        {"MC1": 30.48},
    )


def test_reject_invalid_retrieval_dates():
    for date in (
        None,
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        np.timedelta64(1),
        np.datetime64("2014"),
        datetime.now(),
        2j,
        "2014-02-29",
        "12:30",
    ):
        with pytest.raises(ValueError, match="retrieved"):
            builder.depth_check(
                pd.DataFrame(columns=builder.FIELD_COLUMNS), ({}, {}, {}), date
            )
