"""Check the source review against the original list and independent readings."""

import csv
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from worldenergydata.lng_terminals.config import DATA_DIR

CURATED = DATA_DIR / "curated"
UNKNOWN = "not established"


def rows(filename):
    with (CURATED / filename).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


@pytest.fixture(scope="module")
def review():
    return {row["terminal_id"]: row for row in rows("terminal_review.csv")}


def test_review_covers_seed_and_original_cutoff(review):
    seed = rows("terminals_seed.csv")
    assert len(rows("terminal_review.csv")) == len(review) == len(seed) == 227
    assert set(review) == {r["terminal_id"] for r in seed}
    # Both Prelude and Coral North were at the 3.6 MTPA cutoff.
    large = [
        r
        for r in review.values()
        if r["old_capacity_mtpa"] != UNKNOWN
        and Decimal(r["old_capacity_mtpa"]) >= Decimal("3.6")
    ]
    assert len(large) == 101
    for r in large:
        assert r["access"] == "page"
        assert UNKNOWN not in (
            r["source_capacity"],
            r["source_unit"],
            r["source_status"],
        )
        assert r["source_url"].startswith("https://"), r["terminal_id"]
        assert date.fromisoformat(r["date_read"]) == date(2026, 12, 20)
        assert r["source_locator"] not in ("", UNKNOWN)
        assert r["source_name"] not in ("", UNKNOWN)


def test_india_ministry_nameplate_and_correction(review):
    # Ministry of Petroleum and Natural Gas, LNG Terminals Capacity, rows 1-3.
    dahej = review["dahej_lng_ind"]
    assert dahej["old_capacity_mtpa"] == "17.5"
    assert dahej["source_capacity"] == "22.5"
    assert dahej["capacity_agreement"] == "disagrees"
    assert dahej["change_mtpa"] == "5"
    assert review["kochi_lng_ind"]["capacity_agreement"] == "agrees"
    assert review["hazira_lng_terminal_india"]["source_capacity"] == "6"


def test_flow_is_not_annual_mass(review):
    # CRE decision 2025-07, first page. The similar magnitudes use different units.
    row = review["montoir_de_bretagne_lng_fra"]
    assert Decimal(row["old_capacity_mtpa"]) == Decimal(10)
    assert row["source_capacity"] == "123"
    assert row["source_unit"] == "TWh/year"
    assert row["capacity_agreement"] == UNKNOWN
    seed = next(
        r for r in rows("terminals_seed.csv") if r["terminal_id"] == row["terminal_id"]
    )
    assert "capacity_mtpa" not in seed["verified_fields"].split(";")


def test_only_directly_supported_values_change(review):
    for seed in rows("terminals_seed.csv"):
        entry = review[seed["terminal_id"]]
        assert seed["terminal_name"] == entry["old_name"]
        if seed["status"] != entry["old_status"]:
            assert seed["status"] == entry["source_status"]
        old = entry["old_capacity_mtpa"]
        current = seed["capacity_mtpa"] or UNKNOWN
        if current != old:
            assert entry["source_unit"] == "MTPA"
            assert Decimal(current) == Decimal(entry["source_capacity"])
            if old != UNKNOWN:
                assert Decimal(current) - Decimal(old) == Decimal(entry["change_mtpa"])
        if entry["source_url"] == UNKNOWN:
            assert entry["date_read"] == UNKNOWN
            assert entry["capacity_agreement"] == UNKNOWN


def test_cost_comparison_preserves_scopes_and_signs():
    from worldenergydata.lng_terminals.cost_comparison import compare

    cost = Path(__file__).resolve().parents[3] / "data/modules/cost/curated"
    report = rows("terminal_cost_comparison.csv")
    assert report == list(compare(cost))
    entries = {(r["terminal_id"], r["cost_table"], r["cost_id"]): r for r in report}
    # The original Freeport inventory shows 15.3 and the project shows 15.
    freeport = entries["freeport_lng", "projects", "freeport_lng_t1_3"]
    assert freeport["seed_minus_cost_mtpa"] == "0.3"
    assert freeport["capacity_agreement"] == "disagrees"
    # A single Nigeria train does not represent the six existing trains.
    train = entries["nigeria_lng_bonny_island", "projects", "nigeria_lng_t7"]
    assert train["capacity_agreement"] == UNKNOWN
    assert train["seed_minus_cost_mtpa"] == UNKNOWN
    canada = entries["lng_canada_phase_1_2025", "projects", "lng_canada_p1"]
    assert canada["old_status"] == "under_construction"
    assert canada["status_agreement"] == "agrees"
    assert (
        entries[
            "ras_laffan_lng_qat", "plants", "qatar_lng_ras_laffan_ex_qatargas_and_ras"
        ]["seed_minus_cost_mtpa"]
        == "-0.1"
    )
    assert len(report) == len(entries)
    for table, file, field in [
        ("plants", "lng_operating_plants.csv", "PLANT_ID"),
        ("projects", "megaprojects_lng_export_terminals.csv", "LNG_PROJECT_ID"),
    ]:
        with (cost / file).open(encoding="utf-8", newline="") as handle:
            assert {r[field] for r in csv.DictReader(handle)} == {
                r["cost_id"] for r in report if r["cost_table"] == table
            }


def test_review_matches_live_seed_including_unchanged_values(review):
    for row in rows("terminals_seed.csv"):
        observed = review[row["terminal_id"]]
        assert observed["new_status"] == row["status"]
        assert observed["new_capacity_mtpa"] == (row["capacity_mtpa"] or UNKNOWN)
        if observed["access"] != "page":
            assert observed["old_capacity_mtpa"] == observed["new_capacity_mtpa"]
            assert observed["old_status"] == observed["new_status"]
        if observed["source_unit"] != "MTPA":
            assert observed["capacity_agreement"] == UNKNOWN


def test_operator_expansions_and_dapeng_scale(review):
    # South Hook processing capacity and CPC Taiwan's fifth expansion.
    assert review["south_hook_lng_gbr"]["source_capacity"] == "19.5"
    assert review["yung_an_lng_twn"]["source_capacity"] == "12"
    # CNOOC lists 680 units of 10,000 t/year against a 7 MTPA seed.
    assert review["dapeng_lng_chn"]["change_mtpa"] == "-0.2"


def test_additional_terminal_ratings_and_scope(review):
    # TEDA reports annual unloading of 1,080 ten-thousand tonnes.
    tianjin = review["tianjin_lng_sinopec_china"]
    assert Decimal(tianjin["new_capacity_mtpa"]) == Decimal("10.8")
    assert tianjin["change_mtpa"] == UNKNOWN
    # Indian Petroleum and Natural Gas Statistics 2024-25, III.9, rows 10-11.
    for name, rating in [("jaigarh", "4"), ("jafrabad", "5")]:
        row = review[f"{name}_fsru_india"]
        assert row["new_capacity_mtpa"] == rating
        assert row["source_status"] != "operational"
    # JERA and Toho Gas list separate facilities in the Yokkaichi district.
    for site in ("yokkaichi_works_lng_japan", "yokkaichi_lng_center_japan"):
        row = review[site]
        assert row["source_status"] == "operational"
        assert row["new_capacity_mtpa"] == UNKNOWN


def test_source_scope_for_jaigarh_yokkaichi_and_nangang(review):
    seed = {r["terminal_id"]: r for r in rows("terminals_seed.csv")}

    # Ministry table III.9 lists Jaigarh as planned or under construction.
    # H-Energy describes a commissioned phase I unit. Service is unresolved.
    jaigarh = review["jaigarh_fsru_india"]
    assert jaigarh["source_status"] == "planned or under construction"
    assert jaigarh["status_agreement"] == UNKNOWN
    assert "status" not in seed["jaigarh_fsru_india"]["verified_fields"].split(";")

    # Toho Gas, Yokkaichi terms I.1(1), lists its works separately from JERA.
    works = seed["yokkaichi_works_lng_japan"]
    assert works["operator"] == "Toho Gas"
    assert "operator" in works["verified_fields"].split(";")
    assert seed["yokkaichi_lng_center_japan"]["operator"] == "JERA"

    # TEDA reports 500 x 10,000 tonnes/year for Beijing Gas, not CNOOC.
    nangang = review["tianjin_nangang_lng_china"]
    assert nangang["source_capacity"] == "5"
    assert nangang["source_unit"] == "MTPA"
    assert nangang["name_agreement"] == UNKNOWN
    assert nangang["new_capacity_mtpa"] == UNKNOWN
    assert not seed["tianjin_nangang_lng_china"]["capacity_mtpa"]


def test_unresolved_rows_are_explicit_and_claim_no_fields(review):
    for row in rows("terminals_seed.csv"):
        if row["verification_status"] == "unverified":
            assert UNKNOWN in row["source_note"].lower(), row["terminal_id"]
            assert not row["verified_fields"]
            assert review[row["terminal_id"]]["capacity_agreement"] == UNKNOWN


def test_changes_in_service(review):
    # Saibu Gas plant closure, ANP withdrawal and PNGRB section 4.2.
    for tid, status in [
        ("fukuoka_lng_japan", "decommissioned"),
        ("pecem_fsru_brazil", "decommissioned"),
        ("jafrabad_fsru_india", "under_construction"),
    ]:
        row = review[tid]
        assert row["old_status"] == "operational"
        assert row["new_status"] == status
        assert row["status_agreement"] == "disagrees"
        assert row["date_read"] == "2026-12-20"
