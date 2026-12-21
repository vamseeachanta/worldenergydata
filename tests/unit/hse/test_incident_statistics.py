"""BSEE yearly incident statistics. Every page, workbook and count is synthetic."""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import io
import json
from datetime import date, datetime
from pathlib import Path

import httpx
import openpyxl
import pytest

from worldenergydata.hse import incident_statistics as stats
from worldenergydata.hse.monthly_refresh_fetch import CitizenFetcher

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data/modules/hse/incident_statistics"
HEADER = [
    "Date",
    "Operator Name",
    "Number of Fatalities",
    "Number Injuries >3 Days Lost Time",
    "Number Injuries > 3 Days Restricted Work/Job Transfer",
    "Number Injuries 1-3 Days Lost Time",
    "Number Injuries 1-3 Days Restricted Work/Job Transfer",
    "Number of Injuries No lost Time",
    "Crane",
    "Other Lifting Device",
    "Fire",
    "Explosion",
    "Muster",
    "Reportable H2S Release",
    "Shut Down Gas Release",
    "Major Collision (Property damage >$25k)",
    "Minor Collision (Property damage <=$25k)",
    "Loss of Well Control (Underground)",
    "Loss of Well Control (Surface)",
    "Loss of Well Control (Diverter)",
    "Loss of Well Control (Equipment failure/improper procedure)",
]
YEAR = stats.parse_period("2024 CY")


def _row(when, people=(0, 0, 0, 0, 0, 0), marks=""):
    flags = ["Y" if name in marks.split() else "N" for name in "abcdefghijklm"]
    return [when, "Synthetic Operator", *people, *flags]


ROWS = [
    _row(datetime(2024, 1, 1), (1, 2, 0, 0, 0, 1), "a b c"),
    _row("31-Dec-2024", (None, 0, 0, 3, 0, 0), "f g i m"),
]
EXPECTED = {
    "incidents": 2,
    "fatalities": 1,
    "injuries": 6,
    "lifting": 2,
    "fires": 1,
    "explosions": 0,
    "musters": 0,
    "gas_releases": 2,
    "collisions": 1,
    "loss_of_well_control": 1,
}
TOTALS = [None, None, 1, 2, 0, 3, 0, 1, 1, 1, 1, 0, 0, 1, 1, 0, 1, 0, 0, 0, 1]


def _workbook(rows, header=HEADER) -> bytes:
    book = openpyxl.Workbook()
    book.active.append(["Synthetic title"])
    for row in [header, *rows]:
        book.active.append(row)
    book.create_sheet("Metadata").append(["Date", "Not an incident"])
    stream = io.BytesIO()
    book.save(stream)
    return stream.getvalue()


def _page(periods: list[tuple[str, str | None, dict[str, str]]]) -> str:
    html = '<button class="usa-accordion__button">Menu</button><h4>Other</h4>'
    for label, link, changes in periods:
        html += f'<button class="usa-accordion__button bsee-tab">{label}</button>'
        if link:
            html += f'<p><a href="{link}">{label} Excel&nbsp;Spreadsheet</a></p>'
        for number, heading in enumerate(stats.CATEGORIES):
            html += f"<h4>{heading}</h4><p>{changes.get(heading, number)}</p>"
    return html + (
        "<p><sup>1&nbsp;</sup>Synthetic note one.<br>"
        "<sup>2&nbsp;</sup>Synthetic&nbsp;note <b>two</b>.</p><ul><li>Advice</li></ul>"
    )


def test_listing_reads_totals_notes_links_and_period_bounds():
    page = _page(
        [
            ("2024 CY", "/files/a.xlsx", {"Fatalities": "1,006<sup>2</sup>"}),
            ("2017 4<sup>th</sup> Qtr<sup>1</sup>", None, {}),
            ("2017 FY", None, {}),
        ]
    )
    year, quarter, fiscal = stats.parse_listing(page)
    assert year.counts["fatalities"] == 1006
    assert year.notes["fatalities"] == "Synthetic note two ."
    assert year.notes["injuries"] == ""
    assert year.workbook_url == "https://www.bsee.gov/files/a.xlsx"
    assert (quarter.period.start, quarter.period.kind) == (
        date(2017, 10, 1),
        "fourth_quarter",
    )
    assert quarter.workbook_url is None
    assert (fiscal.period.start, fiscal.period.end) == (
        date(2016, 10, 1),
        date(2017, 9, 30),
    )


@pytest.mark.parametrize(
    "page,message",
    [
        ("<p>Nothing here</p>", "no incident totals"),
        (_page([("2024 CY", None, {"Fires": "n/a"})]), "unreadable total"),
        (_page([("2024 CY", None, {"Fires": "3<sup>9</sup>"})]), "missing footnote"),
        (_page([("2024 Q1", None, {})]), "unknown reporting period"),
        (_page([("2024 CY", None, {})]).replace("Musters", "New"), "unknown incident"),
        (
            _page([("2024 CY", None, {})]).replace("<h4>Musters</h4><p>5</p>", ""),
            "incomplete totals",
        ),
    ],
)
def test_listing_refuses_what_it_cannot_read(page, message):
    with pytest.raises(ValueError, match=message):
        stats.parse_listing(page)


def test_workbook_recount_skips_notes_blanks_and_the_totals_row():
    note = ["Synthetic note that is long enough to be read as a sentence."]
    rows = [note, ROWS[0], [], ROWS[1], [], TOTALS]
    assert stats.count_workbook(_workbook(rows), YEAR) == EXPECTED


def test_web_page_served_in_place_of_a_workbook_is_refused():
    with pytest.raises(ValueError, match="archive"):
        stats.count_workbook(b"<!DOCTYPE html><html><body></body></html>", YEAR)


@pytest.mark.parametrize(
    "rows,message",
    [
        ([*ROWS, [None, None, 2, *TOTALS[3:]]], "totals row differs"),
        ([*ROWS, _row(None)], "without a readable date"),
        ([_row(datetime(2023, 12, 31))], "outside the reporting period"),
        ([_row(datetime(2024, 1, 1), ("two", 0, 0, 0, 0, 0))], "unreadable number"),
        ([_row(datetime(2024, 1, 1))[:-1] + ["Maybe"]], "unreadable mark"),
        ([], "no incidents"),
    ],
)
def test_workbook_recount_refuses_what_it_cannot_read(rows, message):
    with pytest.raises(ValueError, match=message):
        stats.count_workbook(_workbook(rows), YEAR)


def test_workbook_with_a_missing_column_is_refused():
    with pytest.raises(ValueError, match="unexpected fires columns"):
        header = ["Smoke" if name == "Fire" else name for name in HEADER]
        stats.count_workbook(_workbook(ROWS, header), YEAR)


@pytest.fixture
def script():
    path = ROOT / "scripts/hse/refresh_incident_statistics.py"
    spec = importlib.util.spec_from_file_location("refresh_incident_statistics", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fetcher(files: dict[str, bytes]) -> CitizenFetcher:
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /")
        return httpx.Response(200, content=files[request.url.path])

    client = httpx.Client(transport=httpx.MockTransport(respond))
    return CitizenFetcher(client, "synthetic-test/1", sleep=lambda _: None)


def test_refresh_keeps_both_counts_and_records_an_unavailable_workbook(
    tmp_path, script
):
    page = _page([("2024 CY", "/files/a.xlsx", {}), ("2023 CY", "/b-sheet", {})])
    files = {
        "/stats-facts/offshore-incident-statistics": page.encode(),
        "/files/a.xlsx": _workbook(ROWS),
        "/b-sheet": b"<!DOCTYPE html><html><body></body></html>",
    }
    output = tmp_path / "out"
    manifest = script.refresh(tmp_path / "raw", output, _fetcher(files))
    content = (output / "annual_counts.csv").read_bytes()
    rows = list(csv.DictReader(io.StringIO(content.decode())))
    found = {(r["year"], r["category"]): r for r in rows}
    assert len(rows) == 20 and b"\r" not in content
    assert b"Synthetic Operator" not in content
    assert found["2024", "injuries"]["published_count"] == "1"
    assert found["2024", "injuries"]["recounted_count"] == "6"
    assert found["2024", "spills_1_bbl_or_more"]["recounted_count"] == ""
    assert found["2023", "injuries"]["recounted_count"] == ""
    assert all(r["source_url"] and r["retrieved_at_utc"] for r in rows)
    assert [f["status"] for f in manifest["files"]] == ["read", "read", "unavailable"]
    assert manifest["output"]["sha256"] == hashlib.sha256(content).hexdigest()
    assert [p.name for p in sorted((tmp_path / "raw").iterdir())] == [
        "a.xlsx",
        "page.html",
    ]


def test_refresh_writes_nothing_when_a_workbook_cannot_be_read(tmp_path, script):
    files = {
        "/stats-facts/offshore-incident-statistics": _page(
            [("2024 CY", "/files/a.xlsx", {})]
        ).encode(),
        "/files/a.xlsx": _workbook([]),
    }
    with pytest.raises(ValueError, match="no incidents"):
        script.refresh(tmp_path / "raw", tmp_path / "out", _fetcher(files))
    assert not (tmp_path / "out").exists()


def test_committed_table_matches_its_manifest():
    content = (DATA / "annual_counts.csv").read_bytes()
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    rows = list(csv.DictReader(io.StringIO(content.decode("utf-8"))))
    assert manifest["output"]["sha256"] == hashlib.sha256(content).hexdigest()
    assert manifest["output"]["rows"] == len(rows) == 200
    keys = {(r["year"], r["period_type"], r["category"]) for r in rows}
    assert len(keys) == 200
    assert sum(r["recounted_count"] != "" for r in rows) == 108
    unavailable = [f["url"] for f in manifest["files"] if f["status"] == "unavailable"]
    assert unavailable == ["https://www.bsee.gov/cy-2019-excel-spreadsheet"]
