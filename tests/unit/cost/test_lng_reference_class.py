"""Tests for the LNG reference class and map layers built from the cited public tables."""

from __future__ import annotations

import csv
import shutil
from pathlib import Path

import pytest

from worldenergydata.cost import lng_reference_class as rc
from worldenergydata.cost import megaprojects as mp

ROOT = Path(__file__).resolve().parents[3]
CURATED = ROOT / "data" / "modules" / "cost" / "curated"


def test_every_table_project_has_a_sourced_site():
    sites = rc.load_sites(ROOT)
    table = mp.load_lng_export_terminals(ROOT)
    assert {r["LNG_PROJECT_ID"] for r in table} == set(sites)
    for site in sites.values():
        assert site["LICENCE"].strip()
        assert site["SOURCE_URL"].startswith("http")


def test_operating_and_pre_fid_lists_validate():
    plants = rc.load_operating_plants(ROOT)
    pre = rc.load_pre_fid_projects(ROOT)
    assert len(plants) > 30
    assert len(pre) > 10
    total = sum(
        float(p["OPERATING_MTPA"]) for p in plants if p["STATUS"] == "operating"
    )
    # IGU reports roughly 500 mtpa of operating capacity worldwide in 2024 to 2025
    assert 400 < total < 600


def test_reference_class_uses_usd_only_and_escalates_fid_costs():
    rows = rc.reference_class(ROOT)
    table = {r["LNG_PROJECT_ID"]: r for r in mp.load_lng_export_terminals(ROOT)}
    assert rows
    for row in rows:
        source = table[row["LNG_PROJECT_ID"]]
        assert row["REGION"] == rc.region_of(row["COUNTRY"])
        if row["FID_COST_USD_MM"]:
            assert source["ANNOUNCED_COST_CURRENCY"] == "USD"
            assert float(row["ESCALATION_TO_2026"]) > 0
            assert row["ESCALATION_INDEX"]
        elif row["LATEST_COST_USD_MM"]:
            assert source["LATEST_COST_CURRENCY"] == "USD"
        else:
            assert row["COST_GROWTH_PCT"]
    ids = {r["LNG_PROJECT_ID"] for r in rows}
    for pid, source in table.items():
        if (
            source["ANNOUNCED_COST_CURRENCY"] not in ("", "USD")
            and not source["LATEST_COST_MM"]
            and not source["COST_GROWTH_PCT"]
        ):
            assert pid not in ids


def test_map_layers_split_by_status_without_double_counting_pre_fid():
    layers = rc.map_layers(ROOT)
    assert {r["LAYER"] for r in layers} == {"operating", "post_fid", "pre_fid"}
    table = {r["LNG_PROJECT_ID"]: r for r in mp.load_lng_export_terminals(ROOT)}
    for row in layers:
        assert float(row["CAPACITY_MTPA"]) > 0
        if row["ID"] in table and row["LAYER"] != "operating":
            status = table[row["ID"]]["STATUS"]
            assert (row["LAYER"] == "pre_fid") == (status == "pre_fid")
            assert status != "operating"
    ids = [r["ID"] for r in layers if r["LAYER"] != "operating"]
    assert len(ids) == len(set(ids))


def test_region_of():
    assert rc.region_of("United States") == "north_america"
    assert rc.region_of("Australia") == "australia"
    assert rc.region_of("Qatar") == "other"


def test_export_writes_both_files(tmp_path):
    counts = rc.export(tmp_path, ROOT)
    with (tmp_path / "lng_cost_reference_class.csv").open(newline="") as handle:
        reader = csv.DictReader(handle)
        assert tuple(reader.fieldnames) == rc.REFERENCE_COLUMNS
        assert len(list(reader)) == counts["reference_class"]
    with (tmp_path / "lng_map_layers.csv").open(newline="") as handle:
        assert tuple(csv.DictReader(handle).fieldnames) == rc.MAP_COLUMNS


@pytest.fixture
def scratch(tmp_path):
    target = tmp_path / "data" / "modules" / "cost" / "curated"
    shutil.copytree(CURATED, target)
    return tmp_path


def _rewrite(path: Path, mutate):
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        columns, rows = reader.fieldnames, list(reader)
    mutate(rows)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


@pytest.mark.parametrize(
    "name,mutate,message",
    [
        (rc.SITES_CSV, lambda rows: rows[0].update(LAT="95"), "out of range"),
        (rc.SITES_CSV, lambda rows: rows[0].update(LICENCE=""), "licence"),
        (rc.SITES_CSV, lambda rows: rows.append(dict(rows[0])), "duplicate"),
        (rc.OPERATING_CSV, lambda rows: rows[0].update(STATUS="planned"), "bad status"),
        (rc.OPERATING_CSV, lambda rows: rows[0].update(VERIFIED="maybe"), "VERIFIED"),
        (rc.PRE_FID_CSV, lambda rows: rows[0].update(CONCEPT="barge"), "bad concept"),
        (rc.PRE_FID_CSV, lambda rows: rows[0].update(NOTE="a \u2014 b"), "dash"),
    ],
)
def test_validation_rejects_bad_rows(scratch, name, mutate, message):
    _rewrite(scratch / "data" / "modules" / "cost" / "curated" / name, mutate)
    loader = {
        rc.SITES_CSV: rc.load_sites,
        rc.OPERATING_CSV: rc.load_operating_plants,
        rc.PRE_FID_CSV: rc.load_pre_fid_projects,
    }[name]
    with pytest.raises(ValueError, match=message):
        loader(scratch)
