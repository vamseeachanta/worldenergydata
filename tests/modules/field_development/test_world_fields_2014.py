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
    require_available_source,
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
def check():
    return rows(CHECK)


@pytest.fixture
def no_private_setting(monkeypatch):
    for name in subseaiq.PRIVATE_SETTINGS:
        monkeypatch.delenv(name, raising=False)


def test_row_counts(fields, check):
    assert len(fields) == 2149
    assert sum(bool(r["WATER_DEPTH_M"]) for r in fields) == 1715
    assert len({r["COUNTRY_CODE"] for r in fields if r["COUNTRY_CODE"]}) == 82
    assert len(check) == 238


def test_unique_keys(fields):
    assert len({r["FIELD_KEY"] for r in fields}) == len(fields)
    assert all(r["FIELD_KEY"].startswith("OGF-") for r in fields)


def test_depth_is_metres_in_range(fields):
    depths = [float(r["WATER_DEPTH_M"]) for r in fields if r["WATER_DEPTH_M"]]
    assert depths and min(depths) >= 1 and max(depths) <= 4500
    schema = yaml.safe_load((MODULE / "schema.yaml").read_text(encoding="utf-8"))
    spec = next(d for d in schema["datasets"] if d["name"] == FIELDS.name)
    [column] = [c for c in spec["columns"] if c["name"] == "WATER_DEPTH_M"]
    assert column["unit"] == "m"


@pytest.mark.parametrize("path", [FIELDS, CHECK])
def test_columns_match_schema_and_hold_no_private_column(path):
    with path.open(encoding="utf-8", newline="") as stream:
        header = next(csv.reader(stream))
    schema = yaml.safe_load((MODULE / "schema.yaml").read_text(encoding="utf-8"))
    spec = next(d for d in schema["datasets"] if d["name"] == path.name)
    assert header == [c["name"] for c in spec["columns"]]
    assert not PRIVATE_COLUMNS & set(header)


def test_every_row_is_dated_2014_and_cites_its_page(fields):
    for row in fields:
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
        "confirmed": 276,
        "later_phase_only": 10,
        "doubtful": 143,
        "not_confirmed": 1720,
    }


def test_links_revised_on_30_december(fields, check):
    by_key = {r["FIELD_KEY"]: r for r in fields}
    expected = {
        "OGF-0964": "doubtful",  # Ipswich: Sodir 1/3-11 dates from 2008
        "OGF-0977": "doubtful",  # Ivory: Sodir well in block 6707/10
        "OGF-1593": "confirmed",  # Pil: 6406/12-3 S, now Fenja
        "OGF-0384": "later_phase_only",  # Captain EOR Stage 2
        "OGF-1090": "later_phase_only",  # Kipper Stage 1B
        "OGF-1751": "later_phase_only",  # Shah Deniz Stage 2
        "OGF-0794": "doubtful",  # Geryon: shared Gorgon Stage 3 backfill
        "OGF-0859": "doubtful",  # Gyda Sor, disputed
        "OGF-2031": "doubtful",  # Verdande, disputed
    }
    assert {k: by_key[k]["CONFIRMATION"] for k in expected} == expected
    assert by_key["OGF-1593"]["SODIR_DISCOVERY_ID"] == "24617697"
    assert not by_key["OGF-0964"]["SODIR_DISCOVERY_ID"]
    checked = {r["FIELD_KEY"]: r for r in check}
    assert "OGF-0964" not in checked
    assert checked["OGF-1593"]["REGULATOR_DEPTH_M"] == "324.0"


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
    assert sum(r["WITHIN_5_PCT"] == "Y" for r in check) == 201
    assert {r["REGULATOR"] for r in check} == {"Sodir", "BOEM"}


def test_default_loader_needs_no_setting(no_private_setting):
    loaded = subseaiq.load_subseaiq_fields()
    assert len(loaded) == 2149
    assert {f.data_source for f in loaded} == {subseaiq.PUBLIC_SOURCE}
    assert sum(f.water_depth_m is not None for f in loaded) == 1715
    enriched = subseaiq.load_subseaiq_fields(enrich_facilities=True)
    assert all(f.operator is None and f.concept_type is None for f in enriched)
    assert next(f for f in enriched if f.name == "Phobos").region == "Gulf of Mexico"
    crosswalk = subseaiq.build_bsee_crosswalk([])
    assert len(crosswalk) == 318
    names = {row.field_name for row in crosswalk}
    assert {"Bonito", "Bluto", "Blueberry Hill", "Phobos", "Diamond"} <= names
    # Qualified labels that main's strict block parser leaves unparsed still
    # belong to the Gulf by their area name.
    assert {
        "Devils Island",
        "His Dudeness",
        "Jason",
        "Mondo NW",
        "Parmer",
        "Santa Cruz (Galapagos)",
        "Santiago (Galapagos)",
        "Tonga",
    } <= names
    assert not names.intersection(
        {
            "Beta",
            "Hondo",
            "Pescado",
            "Sacate",
            "Burger",
            "Cosmopolitan",
            "Crackerjack",
            "Liberty",
            "Northstar",
            "Oooguruk",
            "Sivulliq",
            "SW Shoebill",
            "Torpedo",
            "Southern Cross",
            "Huna",
        }
    )
    assert len(subseaiq.build_bsee_crosswalk([], gom_only=False)) == len(loaded)


def test_legacy_inputs_stay_withheld():
    assert not FACILITIES.exists()
    assert "fields.csv" in WITHHELD_DATASETS
    assert "production_facilities.csv" in WITHHELD_DATASETS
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
    assert {FIELDS.name, CHECK.name} <= names
    assert FACILITIES.name not in names
    schema = yaml.safe_load((MODULE / "schema.yaml").read_text(encoding="utf-8"))
    assert FACILITIES.name not in {d["name"] for d in schema["datasets"]}
    withheld = {row["name"] for row in metadata["withheld_datasets"]}
    assert withheld == set(WITHHELD_DATASETS)


def test_matches_require_the_same_field(fields, check):
    by_key = {r["FIELD_KEY"]: r for r in fields}
    depths = {r["FIELD_KEY"]: r for r in check}
    for key in ("OGF-0254", "OGF-0574", "OGF-0859", "OGF-0894", "OGF-2031"):
        row = by_key[key]
        assert row["CONFIRMATION"] == "doubtful"
        assert not any(
            row[c]
            for c in (
                "CONFIRMED_BY",
                "BOEM_FIELD_CODE",
                "SODIR_FIELD_ID",
                "SODIR_DISCOVERY_ID",
            )
        )
        assert key not in depths
    assert by_key["OGF-0472"]["BOEM_FIELD_CODE"] == "GB171"
    assert by_key["OGF-0326"]["SODIR_FIELD_ID"] == ""
    assert depths["OGF-0326"]["REGULATOR_IDS"] == "18212532"
    assert depths["OGF-0326"]["REGULATOR_DEPTH_M"] == "108.0"
    for regulator, n, within in (("BOEM", 100, 87), ("Sodir", 138, 114)):
        group = [r for r in check if r["REGULATOR"] == regulator]
        assert len(group) == n
        assert sum(r["WITHIN_5_PCT"] == "Y" for r in group) == within


def test_quarantine_reaches_loader_and_comparison(fields, check, no_private_setting):
    excluded = {
        "Aje",
        "Alvheim",
        "Benjarong",
        "Blackbird",
        "Causeway",
        "Ceiba",
        "Cladhan",
        "Columbus",
        "Corallina",
        "Fyne",
        "Lupalupa (SNE-1)",
        "Maari",
        "St. Malo",
        "Dahoma",
        "Kaliakra",
        "Kina",
        "Oki East",
        "Papa",
        "San Marcos",
        "Shwe Phyu",
        "Yosemite",
    }
    loaded = subseaiq.load_subseaiq_fields(enrich_facilities=True)
    assert {
        f.name for f in loaded if f.name in excluded and f.water_depth_m is None
    } == excluded
    assert not any(r["FIELD_NAME"] in excluded for r in check)
    assert {
        r["FIELD_NAME"] for r in fields if float(r["WATER_DEPTH_M"] or 0) >= 3000
    } == {"Altair", "Diamond"}


def test_kerkouane_permit_is_tunisian(fields, no_private_setting):
    names = {"Dougga", "Dougga West", "Lambouka"}
    permit = [r for r in fields if r["BLOCK"] == "Kerkouane Permit"]
    assert {r["FIELD_NAME"] for r in permit} == names
    assert {(r["COUNTRY"], r["COUNTRY_CODE"]) for r in permit} == {("Tunisia", "TN")}
    loaded = subseaiq.load_subseaiq_fields()
    assert {f.name for f in loaded if f.region == "Tunisia"} >= names


def test_countries_and_chronology(fields):
    by_key = {r["FIELD_KEY"]: r for r in fields}
    assert by_key["OGF-0022"]["COUNTRY_CODE"] == "NG"
    assert by_key["OGF-0022"]["COUNTRY"] == "Nigeria"
    for key in ("OGF-0158", "OGF-1995", "OGF-2041"):
        assert (by_key[key]["COUNTRY"], by_key[key]["COUNTRY_CODE"]) == ("Congo", "CG")
    assert all(r["COUNTRY_CODE"] != "CD" for r in fields)
    huna = by_key["OGF-0943"]
    assert (huna["COUNTRY"], huna["COUNTRY_CODE"]) == ("Brazil", "BR")
    for key in ("OGF-1305", "OGF-1453", "OGF-2095"):  # East Irish Sea, UKCS
        assert (by_key[key]["COUNTRY"], by_key[key]["COUNTRY_CODE"]) == ("UK", "GB")
    nemo, brynhild = by_key["OGF-0327"], by_key["OGF-0326"]
    assert (nemo["COUNTRY"], nemo["COUNTRY_CODE"]) == ("Norway", "NO")
    assert nemo["CONFIRMATION"] == "not_confirmed"
    assert brynhild["SODIR_DISCOVERY_ID"] == "18212532"
    zapffe = by_key["OGF-2134"]
    assert (zapffe["COUNTRY"], zapffe["COUNTRY_CODE"]) == ("Norway", "NO")
    assert by_key["OGF-1032"]["WATER_DEPTH_M"] == ""


def test_fluid_and_years_are_withheld(fields, no_private_setting):
    # The catalogue year often dates a phase or restart: Heather 2013 vs 1978.
    # Wenlock's discovery year 2007 is its first production; Alma is oil, not gas.
    for column in ("FIRST_PRODUCTION_YEAR", "DISCOVERY_YEAR", "FLUID"):
        assert column not in fields[0]
    loaded = subseaiq.load_subseaiq_fields()
    assert all(f.year_first_oil is None for f in loaded)
    assert all(f.fluid_type is None for f in loaded)
    assert next(f for f in loaded if f.name == "Zapffe").region == "Norway"


def test_gulf_requires_known_area_or_explicit_flag():
    for block in ("", "XX42", "POCS 300", "Beechey Point 470", None, True):
        assert not subseaiq._is_gom({"COUNTRY_CODE": "US", "BLOCK": block})
    assert not subseaiq._is_gom({"COUNTRY_CODE": "BR", "BLOCK": "GC254"})
    assert not subseaiq._is_gom(
        {"COUNTRY_CODE": "US", "BLOCK": "GC254", "US_GOM_FLAG": ""}
    )
    assert subseaiq._is_gom({"US_GOM_FLAG": "Y"})
    assert subseaiq._is_gom({"COUNTRY_CODE": "US", "BLOCK": "GC254"})


def test_custom_fields_do_not_inherit_public_operator(tmp_path, no_private_setting):
    path = tmp_path / "custom.csv"
    path.write_text("FIELD_NAME,FIELD_ID\nOther project,708\n")
    [row] = subseaiq.load_subseaiq_fields(path, enrich_facilities=True)
    assert row.operator is None and row.concept_type is None


def test_qualified_gulf_blocks_do_not_create_matches(fields, no_private_setting):
    keys = {"0570", "0923", "0995", "1365", "1550", "1708", "1710", "1952"}
    names = {r["FIELD_NAME"] for r in fields if r["FIELD_KEY"][4:] in keys}
    rows = subseaiq.build_bsee_crosswalk(["GB344", "GC727", "MC519", "LL1"])
    qualified = [r for r in rows if r.field_name in names]
    assert len(qualified) == len(keys)
    assert all(r.bsee_block_key is None and not r.matched for r in qualified)
    assert sum(r.match_type == "unparsed" for r in rows) == 11
    for block in ("Garden Banks 344 junk", "Green Canyon 727/", "GC727/728x"):
        assert not subseaiq._is_gom({"COUNTRY_CODE": "US", "BLOCK": block})


def test_no_bundled_facility_fallback(no_private_setting):
    assert subseaiq._load_facility_picks() == {}
    with pytest.raises(DatasetUnavailableError):
        subseaiq._load_facility_picks(FACILITIES)


def test_reject_malformed_source_paths():
    for value in ("", "  ", "a\x00b", True, None, float("nan")):
        with pytest.raises(ValueError):
            require_available_source(value)


def test_field_notes_cite_no_lapsed_domain():
    # deepgulfenergy.com lapsed and was offered for sale (second reader).
    notes = (CURATED / "WORLD_FIELDS_2014.md").read_text(encoding="utf-8")
    assert "deepgulfenergy.com" not in notes
    assert "offshore-mag.com/drilling-completion/article/16784279" in notes


def test_public_tables_without_checkout_or_distribution(tmp_path, monkeypatch):
    def missing(name):
        raise subseaiq.PackageNotFoundError(name)

    monkeypatch.setattr(subseaiq, "files", missing)
    assert subseaiq._public_curated(tmp_path) == tmp_path
