"""Transocean fleet page: the live rig table collects to typed records.

The fixture copies the table layout of https://www.deepwater.com/our-fleet/our-rigs
(read 25 Dec 2026). That table also lists the former Valaris fleet, because
valaris.com now redirects to deepwater.com.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from worldenergydata.vessel_fleet.collectors.fleet_page_collector import (
    FleetPageCollector,
)
from worldenergydata.vessel_fleet.collectors.scrape_parser import (
    parse_water_depth_string,
)
from worldenergydata.vessel_fleet.config.drilling import borr, transocean
from worldenergydata.vessel_fleet.storage.parquet import ParquetStore

_ROW = (
    "<tr><td>{name}</td><td>{kind}</td><td>{depth}</td>"
    '<td class="centered"><a class="icon-download" href="/x.pdf">'
    "<span>Download</span></a></td></tr>"
)


def _page(rows: list[tuple[str, str, str]]) -> str:
    body = "".join(_ROW.format(name=n, kind=k, depth=d) for n, k, d in rows)
    return (
        '<table class="data-table filter-table full-row-selection our-rigs">'
        "<thead><tr><th>Name</th><th>Type</th><th>Water Depth</th>"
        '<th class="centered">Spec Sheet</th></tr></thead>'
        f"<tbody>{body}</tbody></table>"
    )


_ROWS = [
    ("Deepwater Atlas", "Ultra-Deepwater", "12,000 ft."),
    ("Deepwater Achiever [Valaris DS-12]", "Ultra-Deepwater", "12,000 ft."),
    ("Transocean Norge", "Harsh Environment", "10,000 ft."),
    ("Valaris 72", "Shallow Water", "400 ft."),
    ("Unrated Rig", "Shallow Water", "TBA"),
]


@pytest.fixture
def records(monkeypatch):
    collector = FleetPageCollector(transocean.CONFIG)
    managed = [
        ("Platform A", "Managed Platform", "0 ft."),
        ("Platform B", "Managed Platform", "0 ft."),
    ]
    page = _page(_ROWS[:-1] + managed + _ROWS[-1:])
    monkeypatch.setattr(collector, "get_text", lambda url, **kw: page)
    return collector.collect()


def test_config_points_at_the_live_rig_table():
    assert transocean.CONFIG.fleet_url == "https://www.deepwater.com/our-fleet/our-rigs"


def test_borr_config_points_at_the_validated_fleet_page():
    assert borr.CONFIG.fleet_url == "https://www.borrdrilling.com/our-fleet"


def test_owned_rig_feed_excludes_managed_platforms(records):
    names = [r["VESSEL_NAME"] for r in records]
    assert names == [n for n, _, _ in _ROWS]
    assert names[0] == "Deepwater Atlas"
    assert names[-1] == "Unrated Rig"


def test_water_depth_is_a_number_in_feet(records):
    depths = [r.get("WATER_DEPTH_RATING_FT") for r in records]
    assert depths[:4] == [12000.0, 12000.0, 10000.0, 400.0]
    assert all(isinstance(d, float) for d in depths[:4])


def test_unparsed_depth_is_left_out_not_kept_as_text(records):
    assert "WATER_DEPTH_RATING_FT" not in records[-1]


def test_market_class_is_not_taken_as_rig_type(records):
    # "Ultra-Deepwater" or "Shallow Water" is a market class, not a hull type.
    assert len(records) == len(_ROWS)
    assert all("RIG_TYPE" not in r for r in records)


def test_records_save_with_known_vessels(records, tmp_path):
    rows = records + list(transocean.KNOWN_VESSELS)
    path = ParquetStore(tmp_path).save(rows, "transocean.parquet")
    loaded = ParquetStore(tmp_path).load(path.name)
    assert len(loaded) == len(rows)
    assert loaded[0]["WATER_DEPTH_RATING_FT"] == 12000.0
    assert math.isnan(loaded[len(records) - 1]["WATER_DEPTH_RATING_FT"])


@pytest.mark.parametrize(
    "text",
    ["nan ft.", "NaN", "inf ft.", "-10 ft.", "1,2a ft.", "400,0 ft.", "1,,200 ft."],
)
def test_depth_text_that_is_not_a_depth_is_left_out(monkeypatch, text):
    collector = FleetPageCollector(transocean.CONFIG)
    page = _page([("Odd Rig", "Shallow Water", text)])
    monkeypatch.setattr(collector, "get_text", lambda url, **kw: page)
    (record,) = collector.collect()
    assert "WATER_DEPTH_RATING_FT" not in record


@pytest.mark.parametrize(
    "value",
    [
        True,
        np.bool_(True),
        12000,
        np.int32(400),
        1.5,
        float("nan"),
        complex(1, 0),
        b"400 ft",
    ],
)
def test_depth_parser_refuses_values_that_are_not_text(value):
    with pytest.raises(TypeError):
        parse_water_depth_string(value)


def test_depth_parser_takes_numpy_text_and_zero():
    assert parse_water_depth_string(np.str_("12,000 ft.")) == 12000.0
    assert parse_water_depth_string("0 ft.") == 0.0
