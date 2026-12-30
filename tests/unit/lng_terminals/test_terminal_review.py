"""Check the source review against the original list and independent readings."""

import csv
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from worldenergydata.lng_terminals.config import DATA_DIR

CURATED = DATA_DIR / "curated"
UNKNOWN = "not established"

# Readings from the second follow-up, independently transcribed from the sources.
FOLLOW_UP = {
    # Ace FEED announcement, EIA p. 2 note C, Philippine DOE Annex A and NFE start-up.
    "ace_gas_flng_nga": "3.0",
    "venture_global_calcasieu_pass_train_2_usa": "0.56",
    "filipinas_lng_gateway_fsru_philippines": "4.4",
    "terminal_gas_sul_fsru_brazil": "6",
    # EIA Kuwait, Kansai joint base and Pelindo's phased works give no annual mass.
    "mina_al_ahmadi_lng_kwt": None,
    "himeji_joint_lng_japan": None,
    "benoa_fsru_indonesia": None,
}
UNRESOLVED = {
    "fast_lng_altamira_train_2_mex",
    "argentina_lng_phase_2_arg",
    "altamira_lng_fsru_mex",
    "binhai_lng_china",
    "bw_singapore_fsru_sgp",
    "dongguan_hongmei_lng_china",
    "gta_phase_2_flng_mrt",
    "shenzhen_yingde_lng_china",
}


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
    assert Counter(r["capacity_agreement"] for r in large) == {
        "agrees": 33,
        "disagrees": 15,
        UNKNOWN: 53,
    }
    for r in large:
        assert r["access"] == "page"
        assert UNKNOWN not in (
            r["source_capacity"],
            r["source_unit"],
            r["source_status"],
        )
        assert r["source_url"].startswith("https://"), r["terminal_id"]
        expected_date = (
            date(2026, 12, 21) if r["terminal_id"] in FOLLOW_UP else date(2026, 12, 20)
        )
        assert date.fromisoformat(r["date_read"]) == expected_date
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


def test_all_capacity_edits_against_published_ratings(review):
    # Independent of both CSVs. Chinese sources report 10,000 tonnes/year.
    ten_thousand_tonnes = {
        "dapeng_lng_chn": 680,
        "tianjin_lng_cnooc_china": 1200,
        "hainan_yangpu_lng_china": 300,
        "zhangzhou_lng_china": 300,
        "tangshan_caofeidian_lng_china": 650,
        "qingdao_lng_china": 1100,
        "beihai_guangxi_lng_china": 300,
        "tianjin_lng_sinopec_china": 1080,
        "wenzhou_lng_china": 300,
        "chaozhou_huaying_lng_china": 600,
        "longkou_nanshan_lng_china": 500,
        "yantai_lng_china": 590,
        "ningbo_lng_phase_iii_china": 600,
        # TEDA, 16 January 2025: Beijing Gas Nangang unloads 500 per year.
        "tianjin_nangang_lng_china": 500,
    }
    mtpa = {
        "south_hook_lng_gbr": "19.5",
        "isle_of_grain_lng_gbr": "25",
        "yung_an_lng_twn": "12",
        "venture_global_calcasieu_pass_train_2_usa": "0.56",
        "boryeong_lng_south_korea": "3.5",
        # Ministry nameplate table, then statistics III.9 rows 10 and 11.
        "dahej_lng_ind": "22.5",
        "hazira_lng_terminal_india": "6",
        "ennore_lng_terminal_india": "5",
        "mundra_lng_terminal_india": "5",
        "dhamra_lng_terminal_india": "5",
        "chhara_lng_terminal_india": "5",
        "jaigarh_fsru_india": "4",
        "jafrabad_fsru_india": "5",
        "thi_vai_lng_terminal_vietnam": "1",
        "cai_mep_lng_terminal_vietnam": "3",
        "fgen_batangas_fsru_philippines": "5.26",
        "filipinas_lng_gateway_fsru_philippines": "4.4",
        "nusantara_regas_satu_fsru_indonesia": "3",
        "lampung_fsru_indonesia": "3",
        "arun_lng_regasification_indonesia": "3",
        "terminal_gas_sul_fsru_brazil": "6",
    }
    expected = {tid: Decimal(value) for tid, value in mtpa.items()}
    expected.update(
        {tid: Decimal(value) / 100 for tid, value in ten_thousand_tonnes.items()}
    )
    assert {
        tid: Decimal(row["new_capacity_mtpa"])
        for tid, row in review.items()
        if row["old_capacity_mtpa"] != row["new_capacity_mtpa"]
    } == expected


def test_only_directly_supported_values_change(review):
    for seed in rows("terminals_seed.csv"):
        entry = review[seed["terminal_id"]]
        assert seed["terminal_name"] == entry["old_name"]
        if seed["status"] == "unknown":
            assert seed["terminal_id"] in {
                "jaigarh_fsru_india",
                "terminal_gas_sul_fsru_brazil",
            }
            assert entry["status_agreement"] == UNKNOWN
            assert "status" not in seed["verified_fields"].split(";")
        elif seed["status"] != entry["old_status"]:
            assert seed["status"] == entry["source_status"]
        old = entry["old_capacity_mtpa"]
        current = seed["capacity_mtpa"] or UNKNOWN
        if current != old:
            assert "capacity_mtpa" in seed["verified_fields"].split(";")
            assert entry["source_locator"] not in ("", UNKNOWN)
            assert entry["source_unit"] == "MTPA"
            assert Decimal(current) == Decimal(entry["source_capacity"])
            if old != UNKNOWN:
                assert Decimal(current) - Decimal(old) == Decimal(entry["change_mtpa"])
            else:
                assert entry["change_mtpa"] == entry["capacity_agreement"] == UNKNOWN
        if entry["source_url"] == UNKNOWN:
            assert entry["date_read"] == UNKNOWN
            assert entry["capacity_agreement"] == UNKNOWN


@pytest.mark.parametrize(
    "project, scope",
    [
        ("yamal_lng", "different scope"),
        ("eca_lng_p1", "different scope"),
        ("argentina_lng", UNKNOWN),
    ],
)
def test_unmatched_project_scope_is_unscored(project, scope):
    projects = {
        row["cost_id"]: row
        for row in rows("terminal_cost_comparison.csv")
        if row["cost_table"] == "projects"
    }
    row = projects[project]
    assert row["scope"] == scope
    assert row["seed_minus_cost_mtpa"] == UNKNOWN
    assert row["capacity_agreement"] == row["status_agreement"] == UNKNOWN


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

    # TEDA, 16 January 2025, names the Beijing Gas Tianjin Nangang project as
    # fully operational with 500 x 10,000 tonnes/year. CNOOC is not at Nangang.
    nangang = review["tianjin_nangang_lng_china"]
    assert nangang["source_capacity"] == "5"
    assert nangang["source_unit"] == "MTPA"
    assert nangang["name_agreement"] == "agrees"
    assert nangang["status_agreement"] == "disagrees"
    assert (nangang["old_status"], nangang["new_status"]) == (
        "under_construction",
        "operational",
    )
    assert nangang["new_capacity_mtpa"] == "5"
    assert nangang["change_mtpa"] == UNKNOWN
    row = seed["tianjin_nangang_lng_china"]
    assert row["verification_status"] == "verified"
    assert row["operator"] == "Beijing Gas"
    assert row["capacity_mtpa"] == "5"
    assert set(row["verified_fields"].split(";")) == {
        "terminal_name",
        "capacity_mtpa",
        "status",
        "operator",
    }
    # Sinopec's separate Nangang terminal keeps its own 10.8 MTPA rating.
    sinopec = seed["tianjin_lng_sinopec_china"]
    assert sinopec["operator"] == "Sinopec"
    assert sinopec["capacity_mtpa"] == "10.8"
    assert "capacity_mtpa" in sinopec["verified_fields"].split(";")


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


def test_final_source_coverage_and_search_notes(review):
    seed = {r["terminal_id"]: r for r in rows("terminals_seed.csv")}
    assert sum(r["verification_status"] == "verified" for r in seed.values()) == 219
    assert {
        k for k, r in seed.items() if r["verification_status"] == "unverified"
    } == UNRESOLVED
    assert Counter(r["access"] for r in review.values()) == {
        "page": 222,
        "indexed excerpt": 4,
        UNKNOWN: 1,
    }
    for tid in UNRESOLVED:
        evidence = review[tid]
        assert UNKNOWN in evidence["note"]
        assert "Searched" in evidence["note"]
        assert evidence["note"] in seed[tid]["source_note"]
        assert evidence["new_capacity_mtpa"] == evidence["old_capacity_mtpa"]
        assert evidence["new_status"] == evidence["old_status"]


def test_unresolved_source_scopes(review):
    # Vopak and BW report gas volume. Kosmos gives a range for a fixed structure.
    for tid, value, unit in [
        ("fast_lng_altamira_train_2_mex", "1.4", "MTPA"),
        ("argentina_lng_phase_2_arg", "12", "MTPA"),
        ("altamira_lng_fsru_mex", "5.7", "bcm/year"),
        ("bw_singapore_fsru_sgp", "5", "bcm/year"),
        ("gta_phase_2_flng_mrt", "2.5–3.0", "MTPA range"),
        ("binhai_lng_china", UNKNOWN, UNKNOWN),
        ("dongguan_hongmei_lng_china", UNKNOWN, UNKNOWN),
        ("shenzhen_yingde_lng_china", UNKNOWN, UNKNOWN),
    ]:
        row = review[tid]
        assert (row["source_capacity"], row["source_unit"]) == (value, unit)
        assert row["name_agreement"] == UNKNOWN

    # The 2.5-3.0 MTPA range comes from 2023 releases. The note dates it to
    # them and records that the 2026-12-22 recheck found no floating rating.
    seed = {r["terminal_id"]: r for r in rows("terminals_seed.csv")}
    gta = seed["gta_phase_2_flng_mrt"]
    assert gta["verification_status"] == "unverified"
    for note in (gta["source_note"], review["gta_phase_2_flng_mrt"]["note"]):
        assert "2023 sources do not establish" in note
        assert "Q3 2026 Form 10-Q" in note
        assert "No confirming floating rating" in note
        assert "still a fixed" not in note


def test_follow_up_direct_readings(review):
    seed = {r["terminal_id"]: r for r in rows("terminals_seed.csv")}
    for tid, capacity in FOLLOW_UP.items():
        evidence = review[tid]
        assert evidence["date_read"] == "2026-12-21"
        assert evidence["source_locator"] not in ("", UNKNOWN)
        fields = seed[tid]["verified_fields"].split(";")
        if capacity is None:
            assert "capacity_mtpa" not in fields
            assert "status" in fields
        else:
            assert "capacity_mtpa" in fields
            assert Decimal(evidence["source_capacity"]) == Decimal(capacity)
    train = review["venture_global_calcasieu_pass_train_2_usa"]
    # EIA p. 2, note C gives both the individual and whole-project ratings.
    assert "note C" in train["source_locator"]
    assert Decimal(train["old_capacity_mtpa"]) == Decimal("10")
    assert Decimal(train["change_mtpa"]) == Decimal("0.56") - Decimal("10")
    assert train["new_status"] == "operational"
    mina = seed["mina_al_ahmadi_lng_kwt"]
    # Excelerate GasPort lists baseload throughput, not annual mass.
    flow = review["mina_al_ahmadi_lng_kwt"]
    assert (flow["source_capacity"], flow["source_unit"]) == ("500", "MMcf/day")
    assert mina["status"] == "decommissioned"
    assert mina["terminal_type"] == "fsru"
    assert "terminal_type" in mina["verified_fields"].split(";")
    gateway = seed["filipinas_lng_gateway_fsru_philippines"]
    assert gateway["operator"] == "Luzon LNG Terminal Inc."
    assert review["benoa_fsru_indonesia"]["new_status"] == "planned"
    assert review["himeji_joint_lng_japan"]["new_status"] == "operational"
    assert "status" not in seed["terminal_gas_sul_fsru_brazil"]["verified_fields"]
