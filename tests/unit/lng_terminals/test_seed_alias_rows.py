"""The seed lists Ras Laffan, Kribi and Singapore twice; load each plant once (#2345)."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from worldenergydata.lng_terminals.analysis.capacity_analysis import CapacityAnalysis
from worldenergydata.lng_terminals.analysis.timeline_analysis import TimelineAnalysis
from worldenergydata.lng_terminals.config import DATA_DIR
from worldenergydata.lng_terminals.cost_comparison import PLANT_ALIASES
from worldenergydata.lng_terminals.loaders.terminal_loader import TerminalLoader

SEED = DATA_DIR / "curated" / "terminals_seed.csv"


def _write(tmp_path, ids):
    rows = [
        {
            "terminal_id": tid,
            "terminal_name": f"Plant {tid}",
            "country": "QAT",
            "terminal_type": "onshore_export",
            "function": "export",
            "status": "operational",
            "capacity_mtpa": 77.0,
        }
        for tid in ids
    ]
    path = tmp_path / "seed.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


def test_alias_row_is_dropped_when_its_target_is_present(tmp_path, caplog):
    alias, target = "ras_laffan_lng_qat", PLANT_ALIASES["ras_laffan_lng_qat"]
    path = _write(tmp_path, [target, alias])
    with caplog.at_level(logging.WARNING):
        terminals = TerminalLoader(path).load()
    assert [t.terminal_id for t in terminals] == [target]
    assert alias in caplog.text


def test_alias_row_is_kept_when_its_target_is_absent(tmp_path):
    path = _write(tmp_path, ["ras_laffan_lng_qat"])
    assert [t.terminal_id for t in TerminalLoader(path).load()] == [
        "ras_laffan_lng_qat"
    ]


def test_every_alias_pair_is_in_the_seed():
    ids = set(pd.read_csv(SEED)["terminal_id"])
    for alias, target in PLANT_ALIASES.items():
        assert alias in ids and target in ids, alias


def test_seed_capacity_counts_each_aliased_plant_once():
    terminals = TerminalLoader(SEED).load()
    ids = [t.terminal_id for t in terminals]
    assert not set(PLANT_ALIASES) & set(ids)
    assert set(PLANT_ALIASES.values()) <= set(ids)
    by_country = CapacityAnalysis(terminals).by_country()
    # Before the fix: QAT 186.1 (Ras Laffan 77.1 + 77.0 + NFE 32), CMR 4.8.
    assert by_country["QAT"]["capacity_mtpa"] == 109.1
    assert by_country["CMR"]["capacity_mtpa"] == 2.4
    # SLNG reports one Jurong Island terminal with 11 MTPA peak capacity.
    assert by_country["SGP"] == {"count": 1, "capacity_mtpa": 11.0}


RAS_LAFFAN = ("ras_laffan_lng_qat", PLANT_ALIASES["ras_laffan_lng_qat"])
SINGAPORE = ("singapore_lng_slng_sgp", "singapore_lng_sgp")


def _seed_rows(tmp_path, ids, **changes):
    """Write the seed rows for *ids*, in that order, with per-ID edits."""
    seed = pd.read_csv(SEED)
    rows = seed.set_index("terminal_id").loc[list(ids)].reset_index()
    for tid, update in changes.items():
        for column, value in update.items():
            rows.loc[rows["terminal_id"] == tid, column] = value
    path = tmp_path / "pair.csv"
    rows.to_csv(path, index=False)
    return path


@pytest.mark.parametrize("order", [RAS_LAFFAN, RAS_LAFFAN[::-1]])
def test_invalid_target_does_not_remove_its_valid_alias(tmp_path, order):
    alias, target = RAS_LAFFAN
    path = _seed_rows(tmp_path, order, **{target: {"status": "invalid"}})
    terminals = TerminalLoader(path).load()
    assert [(t.terminal_id, t.capacity_mtpa) for t in terminals] == [(alias, 77.0)]


@pytest.mark.parametrize("order", [RAS_LAFFAN, RAS_LAFFAN[::-1]])
def test_whitespace_alias_id_is_still_dropped(tmp_path, order):
    alias, target = RAS_LAFFAN
    path = _seed_rows(tmp_path, order, **{alias: {"terminal_id": f" {alias} "}})
    terminals = TerminalLoader(path).load()
    assert [t.terminal_id for t in terminals] == [target]
    # 77.1 once, not 77.1 + 77.0 = 154.1.
    assert CapacityAnalysis(terminals).by_country()["QAT"]["capacity_mtpa"] == 77.1


@pytest.mark.parametrize("order", [RAS_LAFFAN, RAS_LAFFAN[::-1]])
@pytest.mark.parametrize(
    "verified", ["latitude;longitude", "capacity_mtpa;latitude;longitude"]
)
def test_missing_capacity_keeps_alias_value_and_citation(tmp_path, order, verified):
    _, target = RAS_LAFFAN
    path = _seed_rows(
        tmp_path,
        order,
        **{target: {"capacity_mtpa": None, "verified_fields": verified}},
    )
    terminals = TerminalLoader(path).load()
    assert CapacityAnalysis(terminals).by_country()["QAT"]["capacity_mtpa"] == 77.0
    (plant,) = terminals
    assert plant.terminal_id == target
    (source,) = [s for s in plant.sources if "capacity_mtpa" in s.fields_sourced]
    assert str(source.source_url) == (
        "https://www.qatarenergylng.qa/english/About-Us/Pages/HISTORY"
    )
    assert "terminal_name" not in source.fields_sourced


@pytest.mark.parametrize("order", [SINGAPORE, SINGAPORE[::-1]])
def test_singapore_inherits_only_the_missing_capacity_and_its_citation(tmp_path, order):
    alias, target = SINGAPORE
    (slng,) = TerminalLoader(_seed_rows(tmp_path, [alias])).load()
    path = _seed_rows(
        tmp_path,
        order,
        **{target: {"capacity_mtpa": None, "verified_fields": "terminal_name;status"}},
    )
    terminals = TerminalLoader(path).load()
    assert CapacityAnalysis(terminals).by_country()["SGP"] == {
        "count": 1,
        "capacity_mtpa": 11.0,
    }
    (plant,) = terminals
    assert plant.terminal_id == target
    primary, inherited = plant.sources
    assert primary.fields_sourced == ["terminal_name", "status"]
    assert inherited == slng.sources[0].model_copy(
        update={"fields_sourced": ["capacity_mtpa"]}
    )


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("capacity", [77.0, None])
def test_repeated_target_id_reports_conflict(tmp_path, reverse, capacity):
    alias, target = RAS_LAFFAN
    path = _seed_rows(tmp_path, [target, alias, target])
    rows = pd.read_csv(path)
    rows.loc[2, "terminal_id"] = f" {target} "
    rows.loc[2, "capacity_mtpa"] = capacity
    (rows.iloc[::-1] if reverse else rows).to_csv(path, index=False)

    with pytest.raises(ValueError, match=f"Duplicate terminal_id: {target}"):
        TerminalLoader(path).load()


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("capacity", [None, 70.0])
def test_repeated_alias_id_reports_conflict(tmp_path, reverse, capacity):
    alias, target = RAS_LAFFAN
    path = _seed_rows(
        tmp_path, [alias, target, alias], **{target: {"capacity_mtpa": None}}
    )
    rows = pd.read_csv(path)
    rows.loc[2, "terminal_id"] = f" {alias} "
    rows.loc[2, "capacity_mtpa"] = capacity
    (rows.iloc[::-1] if reverse else rows).to_csv(path, index=False)

    with pytest.raises(ValueError, match=f"Duplicate terminal_id: {alias}"):
        TerminalLoader(path).load()


@pytest.mark.parametrize(
    "invalid",
    [
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        None,
        np.int32(1),
        timedelta(days=1),
        np.timedelta64(1, "D"),
        datetime(2024, 2, 29),
        np.datetime64("2024-02-29"),
        1 + 2j,
        "invalid",
    ],
)
def test_alias_resolution_requires_parsed_terminals(invalid):
    loader = TerminalLoader(SEED)
    with pytest.raises(ValueError):
        loader._drop_alias_rows(invalid)
    with pytest.raises(ValueError):
        loader._drop_alias_rows([invalid])


def test_kribi_keeps_its_verified_decommissioned_status():
    by_id = {t.terminal_id: t for t in TerminalLoader(SEED).load()}
    kribi = by_id[PLANT_ALIASES["kribi_flng_cmr"]]
    assert kribi.capacity_mtpa == 2.4
    assert kribi.status.value == "decommissioned"
    status_sources = [s for s in kribi.sources if "status" in s.fields_sourced]
    assert [str(s.source_url) for s in status_sources] == [
        "https://www.sec.gov/Archives/edgar/data/1207179/000117184326007544/exh_991.htm"
    ]
    cmr = [t for t in by_id.values() if t.country == "CMR"]
    by_status = CapacityAnalysis(cmr).by_status()
    assert "operational" not in by_status
    assert by_status["decommissioned"] == {"count": 1, "capacity_mtpa": 2.4}


def test_calcasieu_train_counts_only_without_plant():
    terminals = [
        t for t in TerminalLoader(SEED).load() if t.operator == "Venture Global LNG"
    ]
    train = next(
        t
        for t in terminals
        if t.terminal_id == "venture_global_calcasieu_pass_train_2_usa"
    )
    assert CapacityAnalysis([train]).by_status()["operational"]["capacity_mtpa"] == 0.56
    assert (
        CapacityAnalysis(terminals).by_status()["operational"]["capacity_mtpa"] == 11.34
    )


def test_jaigarh_design_does_not_establish_operating_capacity():
    terminals = [t for t in TerminalLoader(SEED).load() if t.country == "IND"]
    by_status = CapacityAnalysis(terminals).by_status()
    assert by_status["operational"]["capacity_mtpa"] == 58.5
    assert by_status["unknown"]["capacity_mtpa"] == 4


def test_gas_sul_startup_does_not_establish_planned_capacity():
    terminals = [t for t in TerminalLoader(SEED).load() if t.country == "BRA"]
    assert TimelineAnalysis(terminals).planned_capacity()["total_capacity_mtpa"] == 0
    assert CapacityAnalysis(terminals).by_status()["unknown"]["capacity_mtpa"] == 6
