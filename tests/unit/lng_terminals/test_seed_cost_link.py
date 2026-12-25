"""The LNG terminal seed list and the cost-module LNG tables share ids (#2345).

Cost-linked rows carry a shared plant or project ID. Other verified fields
must match a direct public reading in terminal_review.csv.
"""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from worldenergydata.lng_terminals.config import DATA_DIR

ROOT = Path(__file__).resolve().parents[3]
COST = ROOT / "data" / "modules" / "cost" / "curated"
SEED = DATA_DIR / "curated" / "terminals_seed.csv"


def _rows(path: Path) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


@pytest.fixture(scope="module")
def seed() -> list[dict[str, str]]:
    return _rows(SEED)


@pytest.fixture(scope="module")
def plants() -> dict[str, dict[str, str]]:
    return {r["PLANT_ID"]: r for r in _rows(COST / "lng_operating_plants.csv")}


@pytest.fixture(scope="module")
def projects() -> dict[str, dict[str, str]]:
    path = COST / "megaprojects_lng_export_terminals.csv"
    return {r["LNG_PROJECT_ID"]: r for r in _rows(path)}


def test_terminal_ids_are_present_and_unique(seed):
    ids = [r["terminal_id"] for r in seed]
    assert all(ids)
    assert len(ids) == len(set(ids))


def test_every_row_is_verified_or_marked_unverified(seed):
    assert {r["verification_status"] for r in seed} <= {"verified", "unverified"}


def test_verified_rows_cite_a_page_and_access_date(seed):
    for row in (r for r in seed if r["verification_status"] == "verified"):
        assert row["source_url"].startswith("https://"), row["terminal_id"]
        assert len(row["source_accessed_date"]) == 10, row["terminal_id"]
        assert row["verified_fields"], row["terminal_id"]


def test_verified_rows_link_to_cost_or_direct_evidence(seed, plants, projects):
    reviewed = {
        r["terminal_id"]: r for r in _rows(SEED.with_name("terminal_review.csv"))
    }
    for row in (r for r in seed if r["verification_status"] == "verified"):
        tid = row["terminal_id"]
        if "cost/curated/" in row["source"]:
            assert tid in plants or tid in projects
            continue
        evidence = reviewed[tid]
        assert evidence["access"] == "page"
        assert evidence["source_url"] == row["source_url"]
        assert evidence["date_read"] == row["source_accessed_date"]
        assert evidence["name_agreement"] == "agrees"
        fields = row["verified_fields"].split(";")
        assert "terminal_name" in fields
        assert "capacity_mtpa" in fields or "status" in fields
        if "capacity_mtpa" in fields:
            assert evidence["source_unit"] == "MTPA"
            assert float(evidence["source_capacity"]) == float(row["capacity_mtpa"])
        if "status" in fields:
            assert evidence["source_status"] == row["status"]


def test_project_links_exist_in_megaprojects(seed, projects):
    for row in seed:
        for pid in filter(None, row["cost_project_ids"].split(";")):
            assert pid in projects, (row["terminal_id"], pid)


def test_plant_ids_match_the_cost_table(seed, plants):
    linked = [r for r in seed if r["terminal_id"] in plants]
    assert linked, "no seed row is linked to lng_operating_plants.csv"
    for row in linked:
        plant = plants[row["terminal_id"]]
        assert float(row["capacity_mtpa"]) == pytest.approx(
            float(plant["OPERATING_MTPA"])
        )
        assert float(row["latitude"]) == pytest.approx(float(plant["LAT"]))
        assert float(row["longitude"]) == pytest.approx(float(plant["LON"]))
        assert row["source_url"] == plant["CAP_SOURCE_URL"]
        assert row["source_accessed_date"] == plant["ACCESSED_DATE"]


def test_project_only_rows_match_megaproject_capacity(seed, plants, projects):
    for row in seed:
        tid = row["terminal_id"]
        if tid in projects and tid not in plants:
            assert row["cost_project_ids"].split(";")[0] == tid
            if row["verification_status"] == "verified":
                assert float(row["capacity_mtpa"]) == pytest.approx(
                    float(projects[tid]["CAPACITY_MTPA"])
                )


def test_loader_keeps_shared_id_and_field_level_sources():
    from worldenergydata.lng_terminals.cost_comparison import PLANT_ALIASES
    from worldenergydata.lng_terminals.loaders.terminal_loader import TerminalLoader

    loader = TerminalLoader(SEED, include_unverified=True)
    terminals = {t.terminal_id: t for t in loader.load()}
    # Alias rows repeat another row's plant, so the loader drops them.
    expected = {row["terminal_id"] for row in _rows(SEED)} - set(PLANT_ALIASES)
    assert set(terminals) == expected
    assert terminals["inkoo_fsru_finland"].country == "FIN"
    assert terminals["chhara_lng_terminal_india"].capacity_mtpa == 5
    sabine = terminals["sabine_pass_lng"]
    citation = sabine.sources[0]
    assert citation.fields_sourced == ["capacity_mtpa", "latitude", "longitude"]
    assert citation.access_date.isoformat() == "2026-12-17"
    dahej = terminals["dahej_lng_ind"].sources[0]
    assert dahej.fields_sourced == ["terminal_name", "capacity_mtpa", "status"]
    assert dahej.access_date.isoformat() == "2026-12-20"
    train = terminals["venture_global_calcasieu_pass_train_2_usa"]
    # EIA p. 2 lists 5.00 MTPA for trains 1–9. Note C rounds each to hundredths.
    assert train.capacity_mtpa == round(5.00 / 9, 2)
    assert train.sources[0].fields_sourced == [
        "terminal_name",
        "capacity_mtpa",
        "status",
    ]
    unverified = terminals["altamira_lng_fsru_mex"].sources[0]
    assert unverified.fields_sourced == []
