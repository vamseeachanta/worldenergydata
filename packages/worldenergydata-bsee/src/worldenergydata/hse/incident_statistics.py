# ABOUTME: Read BSEE's yearly offshore incident totals and recount them from its workbooks.
# ABOUTME: Keeps published and recounted figures apart; returns counts only, no names.

"""BSEE offshore incident statistics, without network access.

BSEE publishes yearly totals on one page and links a workbook of individual
incidents for most years. ``parse_listing`` reads the page. ``count_workbook``
recounts one workbook with the rules BSEE's totals follow: people for fatalities
and injuries, and one count per marked column for every other category.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin

import openpyxl

from worldenergydata.hse.monthly_refresh_fetch import check_content

LISTING_URL = "https://www.bsee.gov/stats-facts/offshore-incident-statistics"
CATEGORIES = {
    "Fatalities": "fatalities",
    "Injuries": "injuries",
    "Lifting": "lifting",
    "Fires": "fires",
    "Explosions": "explosions",
    "Musters": "musters",
    "Gas Releases": "gas_releases",
    "Collisions": "collisions",
    "Loss of Well Control": "loss_of_well_control",
    "Spills ≥ 1 BBL": "spills_1_bbl_or_more",
}
# The workbooks have no spill column, so spills cannot be recounted.
COUNTED = tuple(name for name in CATEGORIES.values() if not name.startswith("spills"))
# Column patterns, matched from the start of a lower-case header. Wording differs
# between years. Each pattern lists the number of columns it may match.
_PEOPLE = {
    "fatalities": (r"(operator |contractor |number (of )?)fatalities$", {1, 2}),
    "injuries": (r"(operator |contractor )?number (of )?(other )?injur", {5, 10}),
}
_FLAGS = {
    "lifting": (r"(crane|other lifting device)$", {2}),
    "fires": (r"fire$", {1}),
    "explosions": (r"explosion$", {1}),
    "musters": (r"(required )?muster$", {1}),
    "gas_releases": (r"(reportable h2s release|shut down gas release)$", {2}),
    "collisions": (r"(major|minor) collision", {2}),
    "loss_of_well_control": (r"loss of well control", {4}),
}
# Some sheets carry a million formatted but empty rows after the last incident.
MAX_BLANK_ROWS = 5000


@dataclass(frozen=True)
class Period:
    """One reporting period as BSEE labels it, with its first and last day."""

    year: int
    kind: str
    start: date
    end: date


@dataclass
class ListedPeriod:
    """Published totals of one period and the notes BSEE attaches to them."""

    period: Period
    workbook_url: str | None = None
    counts: dict[str, int] = field(default_factory=dict)
    notes: dict[str, str] = field(default_factory=dict)


def parse_period(label: str) -> Period:
    """Read ``2024 CY``, ``2017 FY`` or ``2017 4th Qtr``."""
    match = re.fullmatch(r"(\d{4}) (CY|FY|4th Qtr)", label)
    if not match:
        raise ValueError(f"unknown reporting period: {label!r}")
    year = int(match[1])
    if match[2] == "FY":
        return Period(year, "fiscal_year", date(year - 1, 10, 1), date(year, 9, 30))
    if match[2] == "CY":
        return Period(year, "calendar_year", date(year, 1, 1), date(year, 12, 31))
    return Period(year, "fourth_quarter", date(year, 10, 1), date(year, 12, 31))


class _Listing(HTMLParser):
    """Collect the text of buttons, headings, paragraphs and links in order."""

    def __init__(self) -> None:
        super().__init__()
        self.items: list[tuple[str, str, list[str], str | None]] = []
        self._open: str | None = None
        self._text = ""
        self._sup: str | None = None
        self._marks: list[str] = []
        self._href: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("button", "h4", "p"):
            self._open, self._text, self._marks, self._href = tag, "", [], None
        elif tag == "sup":
            self._sup = ""
        elif tag == "a" and self._open == "p":
            self._href = dict(attrs).get("href")

    def handle_data(self, data: str) -> None:
        if self._sup is not None:
            self._sup += data
        elif self._open:
            self._text += data

    def handle_endtag(self, tag: str) -> None:
        if tag == "sup" and self._sup is not None:
            mark, self._sup = self._sup.strip(), None
            if mark.isdigit():
                self._marks.append(mark)
            else:
                self._text += mark
        elif tag == self._open:
            text = " ".join(self._text.split())
            self.items.append((tag, text, self._marks, self._href))
            self._open = None


def _footnotes(html: str) -> dict[str, str]:
    """Return the numbered notes printed below the totals."""
    text = html.replace("&nbsp;", " ")
    tail = text[text.rfind('class="usa-accordion__button') :]
    notes = {}
    for mark, body in re.findall(
        r"<sup>\s*(\d)\s*</sup>(.*?)(?=<sup>\s*\d|</p>)", tail, re.S
    ):
        note = " ".join(re.sub(r"<[^>]+>", " ", body).split())
        if note:
            notes[mark] = note
    return notes


def parse_listing(html: str, url: str = LISTING_URL) -> list[ListedPeriod]:
    """Return every published period. A period without all ten totals is an error."""
    parser = _Listing()
    parser.feed(html)
    footnotes = _footnotes(html)
    periods: list[ListedPeriod] = []
    heading: str | None = None
    current: ListedPeriod | None = None
    for tag, text, marks, href in parser.items:
        if tag == "button":
            current, heading = None, None
            if re.match(r"\d{4} ", text):
                current = ListedPeriod(parse_period(text))
                periods.append(current)
        elif current is None:
            continue
        elif tag == "h4":
            if text not in CATEGORIES:
                raise ValueError(f"unknown incident category: {text!r}")
            heading = CATEGORIES[text]
        elif heading:
            if heading in current.counts or not re.fullmatch(r"\d[\d,]*", text):
                raise ValueError(f"unreadable total for {heading}: {text!r}")
            current.counts[heading] = int(text.replace(",", ""))
            if any(mark not in footnotes for mark in marks):
                raise ValueError(f"missing footnote for {heading}")
            current.notes[heading] = " ".join(footnotes[mark] for mark in marks)
            heading = None
        elif href and "excel" in text.lower():
            current.workbook_url = urljoin(url, href)
    for listed in periods:
        if set(listed.counts) != set(CATEGORIES.values()):
            raise ValueError(f"incomplete totals for {listed.period}")
    if not periods:
        raise ValueError("page holds no incident totals")
    return periods


def _clean(value: Any) -> str:
    return " ".join(str(value).split()) if value is not None else ""


def _columns(header: list[str]) -> dict[str, list[int]]:
    found = {}
    for category, (pattern, sizes) in {**_PEOPLE, **_FLAGS}.items():
        columns = [i for i, h in enumerate(header) if re.match(pattern, h.lower())]
        if len(columns) not in sizes:
            names = [header[i] for i in columns]
            raise ValueError(f"unexpected {category} columns: {names}")
        found[category] = columns
    return found


def _incident_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    try:
        return datetime.strptime(_clean(value), "%d-%b-%Y").date()
    except ValueError:
        return None


def _number(value: Any, name: str) -> int:
    text = _clean(value)
    if text == "":
        return 0
    if not re.fullmatch(r"\d+(\.0)?", text):
        raise ValueError(f"unreadable number in {name}: {text!r}")
    return int(float(text))


def _flag(value: Any, name: str) -> int:
    text = _clean(value)
    if text not in ("Y", "N", ""):
        raise ValueError(f"unreadable mark in {name}: {text!r}")
    return int(text == "Y")


def count_workbook(content: bytes, period: Period) -> dict[str, int]:
    """Recount one workbook. A web page served in its place is refused.

    Blank people cells count as none reported. The closing totals row of the newer
    sheets is not an incident; it must equal the recount. Text notes are skipped.
    """
    check_content(content, "xlsx")
    workbook = openpyxl.load_workbook(
        io.BytesIO(content), read_only=True, data_only=True
    )
    try:
        sheet = workbook.worksheets[0]
        sheet.reset_dimensions()
        return _count_rows(sheet.iter_rows(values_only=True), period)
    finally:
        workbook.close()


def _count_rows(rows: Any, period: Period) -> dict[str, int]:
    header: list[str] = []
    columns: dict[str, list[int]] = {}
    by_column: dict[int, int] = {}
    incidents = blank = 0
    for row in rows:
        filled = [value for value in row if _clean(value)]
        if not filled:
            blank += 1
            if blank > MAX_BLANK_ROWS:
                break
            continue
        blank = 0
        if not header:
            if "Date" in [_clean(value) for value in row]:
                header = [_clean(value) for value in row]
                columns = _columns(header)
                by_column = dict.fromkeys(sum(columns.values(), []), 0)
            continue
        cells = list(row) + [None] * (len(header) - len(row))
        when = _incident_date(cells[header.index("Date")])
        if when is None:
            _check_undated(cells, filled, header, by_column)
            continue
        if not period.start <= when <= period.end:
            raise ValueError(f"incident outside the reporting period: {when}")
        incidents += 1
        for category, indexes in columns.items():
            read = _number if category in _PEOPLE else _flag
            for index in indexes:
                by_column[index] += read(cells[index], header[index])
    if not incidents:
        raise ValueError("workbook holds no incidents")
    counts = {
        category: sum(by_column[index] for index in indexes)
        for category, indexes in columns.items()
    }
    return {"incidents": incidents, **counts}


def _check_undated(
    cells: list[Any], filled: list[Any], header: list[str], by_column: dict[int, int]
) -> None:
    """Accept a one-cell note or a totals row that agrees with the recount."""
    if len(filled) == 1 and len(_clean(filled[0])) > 40:
        return
    if not all(re.fullmatch(r"\d+(\.0)?", _clean(value)) for value in filled):
        raise ValueError("row without a readable date")
    for index, total in by_column.items():
        if _number(cells[index], header[index]) != total:
            raise ValueError(f"totals row differs from the recount: {header[index]}")
