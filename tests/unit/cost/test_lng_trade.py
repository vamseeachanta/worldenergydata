"""Tests for the cited LNG trade, price, shipping and fee tables."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from worldenergydata.cost import lng_trade as lt

ROOT = Path(__file__).resolve().parents[3]
CURATED = ROOT / "data" / "modules" / "cost" / "curated"


def test_every_observation_has_a_known_source_and_unit():
    rows = lt.load_observations(ROOT)
    sources = lt.load_sources(ROOT)
    assert len(rows) > 100
    assert {r["SOURCE_ID"] for r in rows} <= set(sources)
    assert set(sources) <= {
        r["SOURCE_ID"] for r in rows
    }, "every source should support a row"


def test_us_exports_in_bcfd_match_eia_statement():
    rows = lt.load_observations(ROOT)
    bcfd = lt.us_exports_bcfd(rows)
    # EIA Today in Energy: 15.1 Bcf/d in 2025, up 26%
    assert bcfd["2025"] == pytest.approx(15.1, abs=0.05)
    assert bcfd["2025"] / bcfd["2024"] - 1 == pytest.approx(0.26, abs=0.01)
    assert list(bcfd) == sorted(bcfd)


def test_us_mass_and_share_agree_with_world_trade():
    s = lt.summary(ROOT)
    us, world = s["exporters_mt"]["2025"]["United States"], s["world_trade_mt"]["2025"]
    assert us / world == pytest.approx(0.25, abs=0.015)
    assert s["us_share_of_world_pct"]["2025"] == pytest.approx(26)


def test_region_shares_sum_to_100():
    s = lt.summary(ROOT)
    for shares in s["region_share_pct"].values():
        assert sum(shares.values()) == pytest.approx(100, abs=0.5)
    assert s["region_share_pct"]["2025"]["Europe"] == pytest.approx(68, abs=1)


def test_build_times_from_the_project_table():
    times = {t["LNG_PROJECT_ID"]: t["MONTHS"] for t in lt.build_times(ROOT)}
    assert times["calcasieu_pass"] == 29
    assert times["golden_pass_lng"] == 85
    assert all(m > 0 for m in times.values())


def _copy(tmp_path: Path) -> Path:
    dest = tmp_path / "data" / "modules" / "cost" / "curated"
    dest.mkdir(parents=True)
    for name in (lt.OBSERVATIONS_CSV, lt.SOURCES_CSV):
        shutil.copy(CURATED / name, dest / name)
    return dest


def test_unknown_source_is_rejected(tmp_path):
    dest = _copy(tmp_path)
    with (dest / lt.OBSERVATIONS_CSV).open("a", encoding="utf-8") as f:
        f.write("price_ttf,Europe,1999,1,USD/MMBtu,sourced,nowhere,\n")
    with pytest.raises(ValueError, match="unknown source"):
        lt.load_observations(tmp_path)


def test_derived_row_needs_a_method(tmp_path):
    dest = _copy(tmp_path)
    with (dest / lt.OBSERVATIONS_CSV).open("a", encoding="utf-8") as f:
        f.write("price_ttf,Europe,1999,1,USD/MMBtu,derived,wb_pink_2026_01,\n")
    with pytest.raises(ValueError, match="derived"):
        lt.load_observations(tmp_path)


def test_export_writes_json(tmp_path):
    path = lt.export(tmp_path, ROOT)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["henry_hub"]["2025"] == pytest.approx(3.52)
    assert data["build_times"]


def test_sabine_pass_fee_range_is_keyed_by_end():
    rows = lt.load_observations(ROOT)
    assert lt.series(rows, "fixed_fee", "Sabine Pass lowest") == {"2014": 2.25}
    assert lt.series(rows, "fixed_fee", "Sabine Pass highest") == {"2014": 3.0}
