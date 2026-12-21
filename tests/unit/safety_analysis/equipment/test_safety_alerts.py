"""BSEE safety alert index: parsing, tags, withheld names, report list (issue 1934)."""

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

from worldenergydata.safety_analysis.equipment import safety_alerts as sa
from worldenergydata.safety_analysis.equipment.report_section import (
    build_section,
    render_markdown,
)

ROOT = Path(__file__).resolve().parents[4]
COMMITTED = ROOT / "data/modules/hse/safety_alerts"
READ = "2026-12-19T13:00:00+00:00"


def _row(number, title, posted="", category="", href=None):
    href = href or f"/safety-alerts/{number}-{abs(hash(title))}"
    cells = (
        str(number),
        f'<a href="{href}" hreflang="en">{title}</a>',
        f'<time datetime="x">{posted}</time>' if posted else "",
        category,
    )
    tds = "".join(f'<td headers="{k}">{c} </td>' for k, c in zip(sa._CELLS, cells))
    return f"<tr>{tds}</tr>"


def _page(rows, last, columns=tuple(sa._CELLS)):
    head = "".join(f'<th id="{c}" scope="col">x</th>' for c in columns)
    pager = f'<a href="?page={last}">Last</a>' if last else ""
    return f"<table><thead><tr>{head}</tr></thead>{''.join(rows)}</table>{pager}"


PAGES = [
    _page(
        [
            _row(12, "Marine Riser Failure", "12/07/2026", "Subsea, Other"),
            _row(11, "Crane Boom &amp; Riser Joint", href="/crane-boom"),
        ],
        last=1,
    ),
    _page([_row(2, "Safety Bulletin 002 - Heat Advisory", "03/03/2017")], last=1),
]


def test_index_reads_every_page_in_order():
    alerts = sa.build_index(PAGES, READ)
    assert [a.number for a in alerts] == [12, 11, 2]
    first, second, third = alerts
    assert (first.date_posted, first.bsee_category) == ("2026-12-07", "Subsea, Other")
    assert (second.date_posted, second.year) == ("", "not given")
    assert second.title == "Crane Boom & Riser Joint"
    assert second.url == "https://www.bsee.gov/crane-boom"
    assert second.equipment_classes == "riser;lifting_rigging"
    assert second.tag_rules == "riser/riser=riser;lifting_rigging/crane=crane"
    assert third.series == "safety_bulletin"


def test_counts_by_class_and_year():
    result = sa.counts(sa.build_index(PAGES, READ))
    assert result["alerts"] == 3
    assert result["by_equipment_class"]["riser"] == 2
    assert result["without_equipment_class"] == 1
    assert result["by_year_posted"] == {"2017": 1, "2026": 1, "not given": 1}


def _moved_column():
    names = list(sa._CELLS)
    return [_page([_row(1, "A")], 0, (names[1], names[0], *names[2:]))]


@pytest.mark.parametrize(
    "pages,message",
    [
        ([], "No listing pages"),
        (PAGES[:1], "1 pages stored; the listing has 2"),
        (_moved_column(), "listing columns are"),
        ([_page([], 0)], "0 rows"),
        (
            [
                _page([_row(5, "A"), _row(4, "B")], 2),
                _page([_row(3, "C")], 2),
                _page([_row(2, "D")], 2),
            ],
            "Page 1: 1 rows, expected 2",
        ),
        (
            [_page([_row(1, "A", href="/a"), _row(2, "B", href="/a")], 0)],
            "Links listed twice",
        ),
        ([_page([_row("", "A")], 0)], "without a number"),
        ([_page([_row(1, "A", "2026-12-07")], 0)], "does not match format"),
    ],
)
def test_a_changed_listing_is_refused(pages, message):
    with pytest.raises(ValueError, match=message):
        sa.build_index(pages, READ)


def test_the_same_alert_on_two_pages_is_marked_and_counted_once():
    page = _page([_row(9, "Diving", href="/a"), _row(9, "diving", href="/b")], 0)
    alerts = sa.build_index([page], READ)
    assert sorted(bool(a.repeat_of) for a in alerts) == [False, True]
    assert sa.counts(alerts)["alerts"] == 1


@pytest.mark.parametrize(
    "title,classes",
    [
        ("Subsea Jumper Failure Leads to Leak", "riser"),
        ("Dynamic Positioning System Failures", "mooring_line"),
        ("Pig Trap Ruptures", "pipeline"),
        ("Jacking Up Lift Boat During Crane Operations", "jack_up;lifting_rigging"),
        ("Snake Grip Failure on Drill Line", "lifting_rigging"),
        ("TemporaryCraneSupportFailure, Fatality", "lifting_rigging"),
        ("Diverter Flow Event", "wellhead_conductor"),
        ("Compressor Fires", "fpso_topsides"),
        # Words that look like equipment and are not.
        ("Body Mechanics Lifting Techniques and Repetitive Motion", ""),
        ("Stem Blowout of Ball Valves", ""),
        ("Air Compressor Flaws Lead to Engine Fire", ""),
        ("Lifeboat Failures and Damage Occur During Maintenance", ""),
        ("Crane Shock-Loading from Casing Jack's Hose", "lifting_rigging"),
    ],
)
def test_title_rules(title, classes):
    assert sa.tag_title(title)[0] == classes


@pytest.mark.parametrize(
    "title,withheld",
    [
        ("Example Energy, Inc. Platform Alpha", True),
        ("Fire West Delta Block 32 Platform E", True),
        ("Platform Fire", False),
        ("Vulnerabilities May Impact Energy Company Control Systems", False),
    ],
)
def test_titles_with_names_are_withheld_but_keep_the_link(title, withheld):
    (alert,) = sa.build_index([_page([_row(1, title, href="/x")], 0)], READ)
    assert (alert.title == "") is withheld
    assert alert.url == "https://www.bsee.gov/x"
    assert ("title withheld" in alert.reference()) is withheld


def test_csv_round_trip(tmp_path):
    alerts = sa.build_index(PAGES, READ)
    sa.write_index(alerts, tmp_path / "i.csv")
    assert sa.read_index(tmp_path / "i.csv") == alerts
    (tmp_path / "bad.csv").write_text("a,b\n1,2\n")
    with pytest.raises(ValueError, match="not a safety alert index"):
        sa.read_index(tmp_path / "bad.csv")


def test_report_lists_the_alerts_for_its_equipment():
    alerts = sa.build_index(PAGES, READ)
    section = build_section("riser", [], [], [], alerts=alerts)
    text = render_markdown(section)
    assert "title names this equipment: 2." in text
    assert (
        "- BSEE Safety Alert 12. Marine Riser Failure. Posted 2026-12-07. https" in text
    )
    assert "Heat Advisory" not in text
    without = render_markdown(build_section("riser", [], [], []))
    assert "BSEE safety alerts" not in without


# --- Builder script ----------------------------------------------------------


@pytest.fixture(scope="module")
def script():
    path = ROOT / "scripts/hse/build_safety_alert_index.py"
    spec = importlib.util.spec_from_file_location("build_safety_alert_index", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Fetcher:
    def __init__(self, pages):
        self.pages, self.urls = pages, []

    def fetch(self, url):
        self.urls.append(url)
        page = self.pages[len(self.urls) - 1].encode("utf-8")
        return type("Response", (), {"content": page})


def test_builder_fetches_each_page_once_and_checks_stored_digests(script, tmp_path):
    fetcher, raw, out = _Fetcher(PAGES), tmp_path / "raw", tmp_path / "out"
    script.fetch_pages(raw, fetcher)
    assert fetcher.urls == [sa.LISTING_URL, f"{sa.LISTING_URL}?page=1"]
    assert script.build(raw, out)["rows"] == 3
    (raw / "page-001.html").write_text("changed")
    with pytest.raises(ValueError, match="differs from"):
        script.build(raw, tmp_path / "second")
    assert not (tmp_path / "second").exists()


# --- Committed index ---------------------------------------------------------


def test_committed_index_agrees_with_its_manifest():
    path = COMMITTED / "safety_alert_index.csv"
    manifest = json.loads((COMMITTED / "manifest.json").read_text(encoding="utf-8"))
    alerts = sa.read_index(path)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == manifest["index_sha256"]
    assert len(alerts) == manifest["rows"]
    assert json.loads(json.dumps(sa.counts(alerts))) == manifest["counts"]
    assert len({a.alert_id for a in alerts}) == len(alerts)
    for alert in alerts:
        assert alert.url.startswith("https://www.bsee.gov/")
        assert not sa._NAMED.search(alert.title)
        if not alert.title_withheld:  # tags follow from the committed title
            tags = (alert.equipment_classes, alert.tag_rules)
            assert sa.tag_title(alert.title) == tags
