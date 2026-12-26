"""Borr Drilling fleet page: the server-rendered rig table collects to records.

The fixture copies the table layout of https://www.borrdrilling.com/our-fleet
(read 25 Dec 2026): one MUI table with upper-case headers RIG NAME, DESIGN,
BUILDER, YEAR BUILT, WATER DEPTH and DOWNLOAD, 33 rows from Arabia I to Var.
"""

from __future__ import annotations

import pytest

from worldenergydata.vessel_fleet.collectors.fleet_page_collector import (
    FleetPageCollector,
)
from worldenergydata.vessel_fleet.config.drilling import borr, transocean
from worldenergydata.vessel_fleet.storage.parquet import ParquetStore

_CELL = '<td class="MuiTableCell-root" data-label="{label}">{value}</td>'
_HEADERS = ["RIG NAME", "DESIGN", "BUILDER", "YEAR BUILT", "WATER DEPTH", "DOWNLOAD"]


def _page(rows: list[tuple[str, str, str, str, str]]) -> str:
    body = ""
    for row in rows:
        cells = "".join(
            _CELL.format(label=h, value=v) for h, v in zip(_HEADERS, (*row, "PDF"))
        )
        body += f'<tr class="MuiTableRow-root" id="{row[0]}">{cells}</tr>'
    head = "".join(
        f'<th class="MuiTableCell-head" scope="col">{h}</th>' for h in _HEADERS
    )
    return (
        '<table class="MuiTable-root technichal_table__kqghH css-1owb465">'
        f'<thead class="MuiTableHead-root"><tr>{head}</tr></thead>'
        f"<tbody>{body}</tbody></table>"
    )


# First, last and odd rows of the live table, as read on 25 Dec 2026.
_ROWS = [
    ("Arabia I", "KFELS B Class", "Keppel FELS", "2020", "400 ft"),
    ("Bestla", "Gusto MSC CJ50", "Keppel FELS", "2008", "350 ft"),
    ("Prospector 1", "Friede & Goldman JU 2000E", "DSIC, Dalian", "2013", "400 ft"),
    ("Thor", "KFELS Super B Bigfoot Class", "Keppel FELS", "2019", "400ft"),
    ("Var", "KFELS Super B Bigfoot Class", "Keppel FELS", "2024", "400 ft"),
]


def _collect(monkeypatch, rows):
    collector = FleetPageCollector(borr.CONFIG)
    page = _page(rows)
    monkeypatch.setattr(collector, "get_text", lambda url, **kw: page)
    return collector.collect()


@pytest.fixture
def records(monkeypatch):
    return _collect(monkeypatch, _ROWS)


def test_every_row_is_collected_first_and_last(records):
    names = [r["VESSEL_NAME"] for r in records]
    assert names == [row[0] for row in _ROWS]


def test_design_and_depth_are_mapped(records):
    first, *_, thor, last = records
    assert first["RIG_DESIGN"] == "KFELS B Class"
    assert first["WATER_DEPTH_RATING_FT"] == 400.0
    assert thor["WATER_DEPTH_RATING_FT"] == 400.0  # "400ft", no space
    assert records[1]["WATER_DEPTH_RATING_FT"] == 350.0
    assert last["RIG_DESIGN"] == "KFELS Super B Bigfoot Class"


def test_year_built_is_a_whole_number(records):
    years = [r["YEAR_BUILT"] for r in records]
    assert years == [2020, 2008, 2013, 2019, 2024]
    assert all(type(y) is int for y in years)


def test_records_save_with_other_contractors_known_vessels(records, tmp_path):
    # collect_drilling_fleet.py saves every contractor into one parquet file;
    # a text year next to an int year made pyarrow refuse the whole file.
    rows = records + list(transocean.KNOWN_VESSELS)
    path = ParquetStore(tmp_path).save(rows, "drilling_contractors.parquet")
    loaded = ParquetStore(tmp_path).load(path.name)
    assert len(loaded) == len(rows)
    assert loaded[0]["YEAR_BUILT"] == 2020


@pytest.mark.parametrize("year", ["1900", "2035"])
def test_year_on_the_schema_limits_is_kept(monkeypatch, year):
    (record,) = _collect(monkeypatch, [("Edge Rig", "", "", year, "400 ft")])
    assert record["YEAR_BUILT"] == int(year)


@pytest.mark.parametrize(
    "year",
    ["1899", "2036", "TBA", "2019.5", "nan", "inf", "-2019", "２０１９", "2,019"],
)
def test_year_that_is_not_a_build_year_is_left_out(monkeypatch, year):
    (record,) = _collect(monkeypatch, [("Odd Rig", "", "", year, "400 ft")])
    assert "YEAR_BUILT" not in record
    assert record["WATER_DEPTH_RATING_FT"] == 400.0
