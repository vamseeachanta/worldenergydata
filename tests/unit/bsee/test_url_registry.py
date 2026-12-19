"""Unit tests for the BSEE dataset URL registry."""

import json
import re
from pathlib import Path

import pytest

from worldenergydata.bsee.data.refresh.url_registry import (
    BOEM_BASE_URL,
    BSEE_BASE_URL,
    OGOR_A_FIRST_YEAR,
    OGOR_A_LAST_FINALIZED_YEAR,
    get_all_specs,
    get_ogor_a_specs,
    get_regular_specs,
    get_specs_for_dir,
)

EXPECTED_DIRS = {
    "apichanges",
    "apiraw",
    "approvals",
    "assignments",
    "borehole",
    "companydetails",
    "decomcost",
    "deepqual",
    "dsptsdelimit",
    "fieldreserves_master",
    "fieldreserves_history",
    "fieldreserves_production_master",
    "fieldreserves_tables",
    "fmp",
    "historical_production_yearly",
    "incinv",
    "incs",
    "lab",
    "leaseowner",
    "mcpflow",
    "nonrequired",
    "ocsprod",
    "offshorestats",
    "osfr",
    "permstruc",
    "pipeloc",
    "platstruc",
    "production_plan_area",
    "production_raw",
    "rowdesc",
    "royaltyref",
    "scanneddocs",
    "serialreg",
    "war",
    "Well_APD_Default",
}


def test_all_specs_cover_all_stub_directories():
    actual_dirs = {spec.bin_dir for spec in get_all_specs()}
    assert actual_dirs == EXPECTED_DIRS


def test_total_expected_bins_is_140():
    total = sum(len(spec.expected_bins) for spec in get_all_specs())
    assert total == 140


def test_war_spec_requires_both_consumer_tables():
    specs = get_specs_for_dir("war")
    assert len(specs) == 1
    assert specs[0].zip_url == f"{BSEE_BASE_URL}/Well/Files/eWellWARRawData.zip"
    assert specs[0].expected_bins == ["mv_war_main.bin", "mv_war_main_prop.bin"]
    assert specs[0] in get_regular_specs()


def test_fmp_spec_names_the_tables_the_infrastructure_reader_uses():
    """BSEE's archive holds the ``_all`` tables; the shorter names are gone."""
    (spec,) = get_specs_for_dir("fmp")
    assert spec.expected_bins == ["mv_fmplist_all.bin", "mv_fmp_meas_locations_all.bin"]


def test_fieldreserves_family_supported_specs():
    history = get_specs_for_dir("fieldreserves_history")
    production = get_specs_for_dir("fieldreserves_production_master")
    assert len(history) == len(production) == 1
    assert history[0].zip_url.endswith("2024%20Hist.zip")
    assert history[0].expected_bins == [
        "2024_reserve_history_for_fields_goa_ocs_region_december_31_2024"
        "__2024_offldhist.bin"
    ]
    assert production[0].zip_url.endswith("mastproddelimit.zip")
    assert production[0].expected_bins == ["mastproddelimit.bin"]


def test_all_urls_use_official_federal_bases():
    # BSEE for the classic raw-data mirror; BOEM for the FieldReserves
    # program artifacts (#847). Any other host is a registry defect.
    allowed = (BSEE_BASE_URL, BOEM_BASE_URL)
    for spec in get_all_specs():
        assert spec.zip_url.startswith(
            allowed
        ), f"{spec.bin_dir}: url {spec.zip_url!r} not under {allowed}"


def test_fieldreserves_specs_registered():
    tables = get_specs_for_dir("fieldreserves_tables")
    assert len(tables) == 1
    assert tables[0].zip_url.startswith(BOEM_BASE_URL)
    assert "%20" in tables[0].zip_url  # spaces in the upstream filename
    assert set(tables[0].expected_bins) == {
        "2024_tables_xlsx_public__2024_table_4_all.bin",
        "2024_tables_xlsx_public__2024_table_5_top_50_remaing.bin",
        "2024_tables_xlsx_public__hist_2024.bin",
    }
    master = get_specs_for_dir("fieldreserves_master")
    assert len(master) == 1
    assert master[0].zip_url.startswith(BOEM_BASE_URL)
    assert master[0].expected_bins == ["mastdatadelimit.bin"]


def test_ogor_a_specs_count():
    ogor_a = get_ogor_a_specs()
    assert (
        len(ogor_a) == 31
    ), f"Expected 31 OGOR-A specs (1996-2025 + current), got {len(ogor_a)}"


def test_regular_specs_have_no_ogor_a():
    for spec in get_regular_specs():
        assert (
            spec.is_ogor_a is False
        ), f"Regular spec {spec.bin_dir!r} has is_ogor_a=True"


def test_get_specs_for_dir():
    platstruc = get_specs_for_dir("platstruc")
    assert len(platstruc) == 1

    yearly = get_specs_for_dir("historical_production_yearly")
    assert len(yearly) == 31


def test_no_duplicate_expected_bins():
    seen: dict[str, str] = {}
    for spec in get_all_specs():
        for bin_name in spec.expected_bins:
            if bin_name in seen and seen[bin_name] != spec.bin_dir:
                pytest.fail(
                    f"Bin {bin_name!r} appears in both {seen[bin_name]!r} and {spec.bin_dir!r}"
                )
            seen[bin_name] = spec.bin_dir


_REPO_ROOT = Path(__file__).resolve().parents[3]
_SOURCE_PINS = _REPO_ROOT / "examples/bsee/production_by_depth/source_pins.json"
_OGOR_A_ZIP = re.compile(r"^ogora(\d{4})?delimit\.zip$")


def test_ogor_a_years_are_contiguous_and_end_with_current():
    names = [spec.expected_bins[0] for spec in get_ogor_a_specs()]
    finalized = [f"ogora{y}delimit.bin" for y in range(
        OGOR_A_FIRST_YEAR, OGOR_A_LAST_FINALIZED_YEAR + 1)]
    assert names == [*finalized, "ogoradelimit.bin"]


def test_registry_covers_every_pinned_ogor_a_archive():
    """Every OGOR-A ZIP retrieved from BSEE and pinned is in the registry.

    The comparator is the retrieval record (BSEE response headers and
    SHA-256 digests), not the registry itself: a finalized year that BSEE
    has published and the repository has downloaded must be refreshable.
    """
    pins = json.loads(_SOURCE_PINS.read_text(encoding="utf-8"))
    pinned = {
        entry["url"]
        for entry in pins["sources"]
        if _OGOR_A_ZIP.match(entry["name"])
    }
    assert pinned, "no OGOR-A archive found in the source pins"
    registered = {spec.zip_url for spec in get_ogor_a_specs()}
    assert pinned <= registered, sorted(pinned - registered)


def test_last_finalized_year_has_no_registered_successor():
    urls = {spec.zip_url for spec in get_ogor_a_specs()}
    nxt = OGOR_A_LAST_FINALIZED_YEAR + 1
    assert not any(f"ogora{nxt}delimit.zip" in u for u in urls)
