"""Seed rows with no checkable source are left out of the loaded list (#2345).

The issue asks for each import row to cite a page and a date, or be dropped.
Eight rows stay ``unverified`` after the source review; the CSV keeps them with
their search notes, and TerminalLoader skips them unless asked.
"""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd
import pytest

from worldenergydata.lng_terminals.analysis.capacity_analysis import CapacityAnalysis
from worldenergydata.lng_terminals.config import DATA_DIR
from worldenergydata.lng_terminals.loaders.terminal_loader import TerminalLoader

SEED = DATA_DIR / "curated" / "terminals_seed.csv"

UNVERIFIED = {
    "fast_lng_altamira_train_2_mex",
    "argentina_lng_phase_2_arg",
    "gta_phase_2_flng_mrt",
    "altamira_lng_fsru_mex",
    "bw_singapore_fsru_sgp",
    "binhai_lng_china",
    "dongguan_hongmei_lng_china",
    "shenzhen_yingde_lng_china",
}


def _write(tmp_path, statuses):
    rows = [
        {
            "terminal_id": f"t{i}",
            "terminal_name": f"Terminal {i}",
            "country": "USA",
            "terminal_type": "onshore_import",
            "function": "import",
            "status": "operational",
            "capacity_mtpa": 1.0,
            "verification_status": status,
        }
        for i, status in enumerate(statuses)
    ]
    path = tmp_path / "seed.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


def test_seed_loads_only_cited_rows_by_default(caplog):
    with caplog.at_level(logging.WARNING):
        ids = {t.terminal_id for t in TerminalLoader(SEED).load()}
    assert not ids & UNVERIFIED
    # 227 rows - 8 unverified - 3 alias rows that repeat a plant.
    assert len(ids) == 216
    for tid in UNVERIFIED:
        assert tid in caplog.text


def test_unverified_rows_load_when_asked():
    terminals = TerminalLoader(SEED, include_unverified=True).load()
    by_id = {t.terminal_id: t for t in terminals}
    assert len(by_id) == 224
    for tid in UNVERIFIED:
        assert by_id[tid].sources[0].fields_sourced == []


def test_unverified_capacity_is_not_counted():
    by_country = CapacityAnalysis(TerminalLoader(SEED).load()).by_country()
    everything = CapacityAnalysis(
        TerminalLoader(SEED, include_unverified=True).load()
    ).by_country()
    # Mexico includes both the import FSRU and the proposed second export unit.
    excluded = {"MEX": 5.0 + 1.4, "ARG": 12.0, "SGP": 3.0, "MRT": 2.5}
    for code, expected in excluded.items():
        cited = by_country.get(code, {}).get("capacity_mtpa", 0.0)
        assert everything[code]["capacity_mtpa"] - cited == pytest.approx(expected)


def test_status_text_is_read_without_case_or_spaces(tmp_path):
    path = _write(tmp_path, ["verified", " Verified ", "UNVERIFIED", "unverified "])
    assert [t.terminal_id for t in TerminalLoader(path).load()] == ["t0", "t1"]


@pytest.mark.parametrize("bad", ["", "pending", "yes", "1"])
def test_unknown_status_row_is_refused_either_way(tmp_path, caplog, bad):
    path = _write(tmp_path, ["verified", bad])
    for include in (False, True):
        with caplog.at_level(logging.WARNING):
            loaded = TerminalLoader(path, include_unverified=include).load()
        assert [t.terminal_id for t in loaded] == ["t0"]
    assert "verification_status" in caplog.text


def test_missing_status_cell_is_refused(tmp_path):
    path = _write(tmp_path, ["verified", None])
    assert [t.terminal_id for t in TerminalLoader(path).load()] == ["t0"]


def test_file_without_status_column_loads_every_row(tmp_path):
    path = _write(tmp_path, ["verified", "unverified"])
    pd.read_csv(path).drop(columns="verification_status").to_csv(path, index=False)
    assert len(TerminalLoader(path).load()) == 2


@pytest.mark.parametrize(
    "flag",
    [1, 0, np.bool_(True), np.int32(1), None, float("nan"), "true", 1 + 0j],
)
def test_include_unverified_must_be_a_python_bool(flag):
    with pytest.raises(TypeError, match="include_unverified must be True or False"):
        TerminalLoader(SEED, include_unverified=flag)
