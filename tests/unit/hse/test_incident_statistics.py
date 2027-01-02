"""Synthetic workbook tests and consistency checks on the recorded BSEE snapshot."""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import io
import json
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
import numpy as np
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


def test_distinct_negative_event_keys_allow_workbook_recount():
    rows = [[-25897, *ROWS[0]], [-25878, *ROWS[1]]]
    review = stats.inspect_workbook(_workbook(rows, ["SN_EV_MASTERS", *HEADER]), YEAR)
    assert review.counts == EXPECTED
    assert review.defects == []


def test_opposite_event_key_signs_are_distinct():
    rows = [["SN_EV_MASTERS", *HEADER], [np.int32(-85), *ROWS[0]], [85, *ROWS[1]]]
    assert stats._count_rows(rows, YEAR).counts == EXPECTED


@pytest.mark.parametrize(
    "key,alias", [(-85, "-85.0"), (-85.0, " -0085.00 "), (0, "-000.0")]
)
def test_signed_event_key_aliases_block_recount(key, alias):
    rows = [["SN_EV_MASTERS", *HEADER], [key, *ROWS[0]], [alias, *ROWS[1]]]
    review = stats._count_rows(rows, YEAR)
    assert review.counts is None
    assert [(d["defect"], d["count"]) for d in review.defects] == [("duplicate_key", 2)]


@pytest.mark.parametrize("other", [85, "85.0", " 0085.00 "])
def test_equivalent_numeric_event_keys_block_recount(other):
    rows = [[85, *ROWS[0]], [other, *(ROWS[1] if other == 85 else ROWS[0])]]
    original = _workbook(rows, ["SN_EV_MASTERS", *HEADER])
    # openpyxl writes integral floats as integers. Preserve both spellings.
    output = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(original)) as src,
        zipfile.ZipFile(output, "w") as dst,
    ):
        for name in src.namelist():
            data = src.read(name)
            if name == "xl/worksheets/sheet1.xml":
                assert data.count(b"<v>85</v>") == (2 if other == 85 else 1)
                data = data.replace(b"<v>85</v>", b"<v>85.0</v>", 1)
            dst.writestr(name, data)

    review = stats.inspect_workbook(output.getvalue(), YEAR)
    assert review.counts is None
    assert [(d["defect"], d["count"]) for d in review.defects] == [("duplicate_key", 2)]


@pytest.mark.parametrize(
    "key",
    [
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        None,
        timedelta(days=1),
        np.timedelta64(85, "D"),
        datetime(2024, 1, 1),
        np.datetime64("2024"),
        85 + 0j,
        "85.1",
        "85..0",
        "NaN",
    ],
)
def test_unusable_event_key_withholds_recount(key):
    rows = [["SN_EV_MASTERS", *HEADER], [key, *ROWS[0]], [np.int32(86), *ROWS[1]]]
    review = stats._count_rows(rows, YEAR)
    assert review.counts is None
    assert [(d["defect"], d["count"]) for d in review.defects] == [("missing_key", 1)]


def test_stale_totals_block_recount():
    late = _row("20-Dec-2024", (1, 0, 0, 0, 0, 0), "c")
    with pytest.raises(ValueError, match="totals row differs"):
        stats.count_workbook(_workbook([*ROWS, TOTALS, late]), YEAR)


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


def _refresh_workbook(script, tmp_path, rows, header=HEADER):
    page = _page(
        [("2024 CY", "/2024.xlsx", {"Fires": "7", "Injuries": "1", "Fatalities": "2"})]
    )
    files = {
        "/stats-facts/offshore-incident-statistics": page.encode(),
        "/2024.xlsx": _workbook(rows, header),
    }
    return script.refresh(tmp_path / "raw", tmp_path / "out", _fetcher(files))


def _read_pair(directory, name, key="values"):
    payload = json.loads((directory / f"{name}.json").read_text("utf-8"))
    with (directory / f"{name}.csv").open(encoding="utf-8", newline="") as stream:
        csv_rows = list(csv.DictReader(stream))
    assert csv_rows == [
        {k: str(v).lower() if isinstance(v, bool) else str(v) for k, v in row.items()}
        for row in payload[key]
    ]
    return payload


def test_charts_use_published_counts_even_when_the_recount_differs(script, tmp_path):
    # Page says 7 fires, 1 injury and 2 deaths. Workbook says 1, 6 and 1.
    manifest = _refresh_workbook(script, tmp_path, ROWS)
    for name, category, unit, count, size in [
        ("incidents-by-type", "fires", "incidents", 7, 8),
        ("injuries", "injuries", "people", 1, 1),
        ("fatalities", "fatalities", "people", 2, 1),
    ]:
        chart = _read_pair(tmp_path / "out", name)
        assert chart["exposure_denominator"] == "not established"
        assert len(chart["values"]) == size
        point = next(r for r in chart["values"] if r["category"] == category)
        assert point["published_count"] == count and point["unit"] == unit
        assert point["source_url"] == stats.LISTING_URL
        assert point["retrieved_at_utc"] == manifest["retrieved_at_utc"]
        assert point["partial_year"] is False


def test_partial_years_keep_calendar_and_fiscal_bounds_separate(script):
    page = _page(
        [
            ("2017 FY", None, {}),
            ("2017 4th Qtr", None, {}),
            ("2018 CY", None, {"Injuries": "0<sup>1</sup>"}),
        ]
    )
    rows = script.build_rows(stats.parse_listing(page), {}, "2018-06-01T00:00:00+00:00")
    values = script.chart_values(rows)["injuries"]
    assert [
        (r["period_start"], r["period_end"], r["partial_year"]) for r in values
    ] == [
        ("2016-10-01", "2017-09-30", False),
        ("2017-10-01", "2017-12-31", True),
        ("2018-01-01", "2018-12-31", True),
    ]
    assert values[-1]["published_count"] == 0
    assert values[-1]["note"] == "Synthetic note one."


def test_duplicate_period_blocks_charts():
    with pytest.raises(ValueError, match="duplicate reporting period"):
        stats.parse_listing(_page([("2024 CY", None, {}), ("2024 CY", None, {})]))


def test_incident_quality_reports_all_faults_and_stops_before_export(script, tmp_path):
    # Worksheet rows 3 and 4 share a key. Row 5 has no key and two bad marks.
    rows = [
        [85, *ROWS[0]],
        [85, *_row("31-Dec-2023")],
        [None, *_row("bad")[:-2], "?", "?"],
        [86, *_row("01-Jan-2024", (-1, 0, 0, 0, 0, 0))],
    ]
    with pytest.raises(ValueError):
        _refresh_workbook(script, tmp_path, rows, ["SN_EV_MASTERS", *HEADER])
    output = tmp_path / "out"
    table = _read_pair(output, "incident-quality", "defects")
    assert table["status"] == "failed"
    assert {
        r["defect"]: (r["count"], r["example_source_row_id"], r["rule"])
        for r in table["defects"]
    } == {
        "duplicate_key": (2, "3", "flagged"),
        "missing_key": (1, "5", "flagged"),
        "invalid_date": (1, "5", "flagged"),
        "out_of_window_date": (1, "4", "flagged"),
        "unknown_code": (1, "5", "flagged"),
        "invalid_count": (1, "6", "flagged"),
    }
    for r in table["defects"]:
        assert r["source_url"] == "https://www.bsee.gov/2024.xlsx"
        assert r["retrieved_at_utc"]
    assert set(p.name for p in output.iterdir()) == {
        "incident-quality.csv",
        "incident-quality.json",
    }
    assert "Synthetic Operator" not in json.dumps(table)


def test_older_workbook_exact_repeats_are_retained_and_disclosed(script, tmp_path):
    # Without an event key, two identical rows cannot prove a duplicate incident.
    manifest = _refresh_workbook(script, tmp_path, [ROWS[0], ROWS[0], ROWS[1]])
    table = _read_pair(tmp_path / "out", "incident-quality", "defects")
    assert table["status"] == "pass"
    assert manifest["files"][1]["incidents"] == 3
    (defect,) = table["defects"]
    assert (defect["defect"], defect["count"], defect["rule"]) == (
        "duplicate_key",
        2,
        "kept",
    )
    assert defect["key_basis"] == "exact_row"


@pytest.mark.parametrize(
    "defect,row",
    [
        ("unknown_code", [*ROWS[0][:-1], "?"]),
        ("invalid_count", _row("01-Jan-2024", (-1, 0, 0, 0, 0, 0))),
    ],
)
def test_missing_defect_rule_blocks_export(script, tmp_path, monkeypatch, defect, row):
    monkeypatch.delitem(stats.QUALITY_RULES, defect)
    with pytest.raises(ValueError, match=f"rule.*{defect}"):
        _refresh_workbook(script, tmp_path, [row])
    assert not (tmp_path / "out").exists()


def test_failed_totals_preserve_previous_snapshot(script, tmp_path):
    output = tmp_path / "out"
    _refresh_workbook(script, tmp_path, ROWS)
    before = {p: p.read_bytes() for p in output.iterdir()}
    (tmp_path / "raw").rename(tmp_path / "previous")
    wrong = [None, None, 2, *TOTALS[3:]]
    with pytest.raises(ValueError, match="totals row differs"):
        _refresh_workbook(script, tmp_path, [*ROWS, wrong])
    assert all(p.read_bytes() == content for p, content in before.items())
    table = _read_pair(output / "failed", "incident-quality", "defects")
    (fault,) = table["defects"]
    assert fault["defect"] == "totals_mismatch"
    assert fault["example_source_row_id"] == "5"
    assert fault["count"] == 1 and fault["rule"] == "flagged"


def test_no_workbooks_does_not_mean_clean_inputs(script, tmp_path):
    page = "<html>" + _page([("2017 FY", None, {})]) + "</html>"
    files = {"/stats-facts/offshore-incident-statistics": page.encode()}
    output = tmp_path / "out"
    script.refresh(tmp_path / "raw", output, _fetcher(files))
    table = _read_pair(output, "incident-quality", "defects")
    assert table["status"] == "not established"
    assert table["workbooks"] == table["defects"] == []
    assert len(_read_pair(output, "injuries")["values"]) == 1


def test_snapshot_exports_preserve_the_published_table_and_workbook_provenance():
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    exports = manifest["exports"]
    assert {f["path"] for f in exports} == {
        f"{name}.{extension}"
        for name in ("incidents-by-type", "injuries", "fatalities", "incident-quality")
        for extension in ("csv", "json")
    }
    for entry in exports:
        content = (DATA / entry["path"]).read_bytes()
        assert len(content) == entry["bytes"]
        assert hashlib.sha256(content).hexdigest() == entry["sha256"]

    # Annual table predates these exports. Compare every value, note and period.
    with (DATA / "annual_counts.csv").open(encoding="utf-8", newline="") as stream:
        expected = {
            (r["period_start"], r["category"]): r for r in csv.DictReader(stream)
        }
    for name in ("incidents-by-type", "injuries", "fatalities"):
        points = _read_pair(DATA, name)["values"]
        assert len(points) == (160 if name == "incidents-by-type" else 20)
        for point in points:
            row = expected.pop((point["period_start"], point["category"]))
            assert point["published_count"] == int(row["published_count"])
            assert point["partial_year"] == (row["period_type"] == "fourth_quarter")
            assert point["unit"] == (
                "incidents" if name == "incidents-by-type" else "people"
            )
            for field in (
                "year",
                "period_type",
                "period_end",
                "note",
                "source_url",
                "retrieved_at_utc",
            ):
                assert str(point[field]) == row[field]
    assert not expected

    quality = _read_pair(DATA, "incident-quality", "defects")
    assert quality["status"] == "pass"
    assert {
        (r["source_url"], r["sha256"], r["row_count"]) for r in quality["workbooks"]
    } == {
        (f["url"], f["sha256"], f["incidents"])
        for f in manifest["files"]
        if "incidents" in f
    }


@pytest.mark.parametrize("malformed", ["1,,2", "1,23", "4,", "1234,567"])
def test_malformed_published_counts_block_the_charts(malformed):
    html = _page([("2024 CY", None, {"Injuries": malformed})])
    with pytest.raises(ValueError, match="unreadable total for injuries"):
        stats.parse_listing(html)


@pytest.mark.parametrize("published", ["1234567", "1,234,567"])
def test_published_counts_accept_plain_or_grouped_thousands(published):
    html = _page([("2024 CY", None, {"Injuries": published})])
    [period] = stats.parse_listing(html)
    assert period.counts["injuries"] == 1234567
