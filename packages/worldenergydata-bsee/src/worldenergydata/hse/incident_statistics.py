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
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin

import openpyxl
from pandas.api.types import is_float, is_integer

from worldenergydata.hse.importers.input_quality import (
    QualityRow,
    summarize_input_quality,
)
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

# A repeated event key blocks the recount. Without that column only identical
# rows can be detected, and two such rows may describe different events.
QUALITY_RULES = {
    "missing_key": "flagged",
    "duplicate_key": "flagged",
    "invalid_date": "flagged",
    "out_of_window_date": "flagged",
    "unknown_code": "flagged",
    "invalid_count": "flagged",
    "totals_mismatch": "flagged",
}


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
            # Only strip separators after verifying the groups of thousands.
            if heading in current.counts or not re.fullmatch(
                r"[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+", text
            ):
                raise ValueError(f"unreadable total for {heading}: {text!r}")
            current.counts[heading] = int(text.replace(",", ""))
            if any(mark not in footnotes for mark in marks):
                raise ValueError(f"missing footnote for {heading}")
            current.notes[heading] = " ".join(footnotes[mark] for mark in marks)
            heading = None
        elif href and "excel" in text.lower():
            current.workbook_url = urljoin(url, href)
    if len({item.period for item in periods}) != len(periods):
        raise ValueError("duplicate reporting period")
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
    return int(text.split(".", 1)[0])


def _flag(value: Any, name: str) -> int:
    text = _clean(value)
    if text not in ("Y", "N", ""):
        raise ValueError(f"unreadable mark in {name}: {text!r}")
    return int(text == "Y")


@dataclass(frozen=True)
class WorkbookReview:
    """Only a passing review supplies a recount. Row numbers refer to sheet one."""

    key_basis: str
    row_count: int
    defects: list[QualityRow]
    counts: dict[str, int] | None

    def checked_counts(self) -> dict[str, int]:
        if self.counts is None:
            messages = {
                "invalid_date": "row without a readable date",
                "out_of_window_date": "incident outside the reporting period",
                "invalid_count": "unreadable number",
                "unknown_code": "unreadable mark",
                "totals_mismatch": "totals row differs from the recount",
            }
            raise ValueError(
                ", ".join(
                    messages.get(row["defect"], row["defect"])
                    for row in self.defects
                    if row["rule"] == "flagged"
                )
            )
        return self.counts


def count_workbook(content: bytes, period: Period) -> dict[str, int]:
    """Recount one workbook. A web page served in its place is refused.

    Blank people cells count as none reported. The closing totals row of the newer
    sheets is not an incident; it must equal the recount. Text notes are skipped.
    """
    return inspect_workbook(content, period).checked_counts()


def inspect_workbook(content: bytes, period: Period) -> WorkbookReview:
    """Inspect all incident rows before releasing any counts."""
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


def _count_rows(rows: Any, period: Period) -> WorkbookReview:
    """Review an iterable of list or tuple rows for an inclusive reporting Period.

    SN_EV_MASTERS accepts integer and integral float cells or decimal text
    with an optional minus sign, leading zeros and a zero-only fraction.
    Negative zero equals zero. Unusable identifiers are missing keys.
    Sheets without this column retain exact-row checks.
    """
    if not isinstance(period, Period):
        raise ValueError("Expected a reporting period")
    header: list[str] = []
    columns: dict[str, list[int]] = {}
    by_column: dict[int, int] = {}
    records = []
    totals = []
    workbook_faults = {"invalid_count": [], "totals_mismatch": []}
    blank = 0
    for number, row in enumerate(rows, start=1):
        if not isinstance(row, (tuple, list)):
            raise ValueError("Expected a worksheet row")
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
                if header.count("Date") != 1 or header.count("SN_EV_MASTERS") > 1:
                    raise ValueError("ambiguous date or event key column")
                by_column = dict.fromkeys(sum(columns.values(), []), 0)
            continue
        cells = list(row) + [None] * (len(header) - len(row))
        date_cell = cells[header.index("Date")]
        when = _incident_date(date_cell)
        if when is None and len(filled) == 1 and len(_clean(filled[0])) > 40:
            continue  # Single-cell text note.
        if not _clean(date_cell) and _is_totals_row(cells, by_column):
            totals.append(
                (number, {i: _number(cells[i], header[i]) for i in by_column})
            )
            continue
        if "SN_EV_MASTERS" in header:
            value = cells[header.index("SN_EV_MASTERS")]
            # Check the scalar before stringifying it. Even a date can look numeric.
            if is_integer(value) or (is_float(value) and value.is_integer()):
                value = str(int(value))
            # Never round decimal text through float.
            text = _clean(value) if isinstance(value, str) else ""
            match = re.fullmatch(r"(-?)([0-9]+)(?:\.0+)?", text)
            key = ""
            if match:
                digits = match[2].lstrip("0")
                key = match[1] + digits if digits else "0"
        else:
            # Compare complete rows in memory only. Never export identities or text.
            key = json.dumps(cells, default=str)
        valid_mark = True
        valid_count = True
        for category, indexes in columns.items():
            read = _number if category in _PEOPLE else _flag
            for index in indexes:
                try:
                    by_column[index] += read(cells[index], header[index])
                except ValueError:
                    if category in _PEOPLE:
                        valid_count = False
                    else:
                        valid_mark = False
        if not valid_count:
            workbook_faults["invalid_count"].append(number)
        records.append(
            {
                "row": number,
                "key": key,
                "date": when,
                "mark": "valid" if valid_mark else "invalid",
            }
        )
    if not records:
        raise ValueError("workbook holds no incidents")
    for number, reported in totals:
        if reported != by_column:
            workbook_faults["totals_mismatch"].append(number)
    key_basis = "SN_EV_MASTERS" if "SN_EV_MASTERS" in header else "exact_row"
    defects = _quality_table(records, period, key_basis, workbook_faults)
    counts = None
    if not any(row["rule"] == "flagged" for row in defects):
        counts = {"incidents": len(records)}
        counts.update(
            {
                category: sum(by_column[index] for index in indexes)
                for category, indexes in columns.items()
            }
        )
    return WorkbookReview(key_basis, len(records), defects, counts)


def _quality_table(
    records: list[dict],
    period: Period,
    key_basis: str,
    workbook_faults: dict[str, list[int]],
) -> list[QualityRow]:
    """Apply the common preflight plus checks specific to the workbook format."""
    rules = {k: v for k, v in QUALITY_RULES.items() if k not in workbook_faults}
    if key_basis == "exact_row" and "duplicate_key" in rules:
        rules["duplicate_key"] = "kept"
    defects = summarize_input_quality(
        records,
        fields={"key": "key", "date": "date", "code": "mark", "source_row_id": "row"},
        date_window=(period.start, period.end),
        date_format="%d-%b-%Y",
        allowed_codes={"valid"},
        rules=rules,
    )
    for defect, affected in workbook_faults.items():
        if affected:
            if QUALITY_RULES.get(defect) != "flagged":
                raise ValueError(f"Missing or invalid disposition rule for {defect}")
            defects.append(
                QualityRow(
                    defect=defect,
                    count=len(affected),
                    example_source_row_id=str(affected[0]),
                    rule=QUALITY_RULES[defect],
                )
            )
    return defects


def _is_totals_row(cells: list[Any], by_column: dict[int, int]) -> bool:
    """Only numeric cells in counted columns can be workbook totals."""
    return all(
        i in by_column and re.fullmatch(r"\d+(\.0)?", _clean(value))
        for i, value in enumerate(cells)
        if _clean(value)
    )
