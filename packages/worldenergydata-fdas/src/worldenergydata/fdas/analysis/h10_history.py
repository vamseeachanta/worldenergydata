"""Reader of the Board's H.10 historical Australian dollar page (#824).

The page read is the H.10 country data page for the Australian dollar,
https://www.federalreserve.gov/releases/h10/hist/dat00_al.htm (terms and
basis in ``fx_basis.FRB_H10_AUD_USD``). Its markup, observed on 2026-12-26
(release date 21 December 2026, rows 3 January 2000 to 18 December 2026):

- the table head ``Historical Rates for the Australian Dollar``;
- the unit line ``(Rates in U.S. dollars per Australian dollar)``, the
  ``usd_per_unit`` convention of ``fx_basis.monthly_prices_to_usd``;
- one row per business day, the date as ``D-MON-YY`` (``3-JAN-00``) and the
  rate with four decimals;
- ``ND`` on days with no data (US holidays, e.g. 17 January 2000).

Two-digit years are read as 20YY: the ``dat00`` page starts in 2000 (the
page name and its first row; inference that no row before 2000 is on it).
The reader takes page text the caller fetched; it makes no request, commits
no rate and does no averaging (the averaging basis of the Australian marker
is an owner decision).
"""

import re
from dataclasses import dataclass
from datetime import date, datetime
from html.parser import HTMLParser
from math import isfinite

H10_AUD_HISTORY_URL = "https://www.federalreserve.gov/releases/h10/hist/dat00_al.htm"
TABLE_HEAD = "Historical Rates for the Australian Dollar"
UNIT_LINE = "U.S. dollars per Australian dollar"
NO_DATA = "ND"


@dataclass(frozen=True)
class H10DailyRates:
    """USD per AUD by business day, as published on the H.10 history page."""

    release_date: str | None
    rates: dict[str, float]
    no_data_dates: tuple[str, ...]
    quote: str = UNIT_LINE
    source_url: str = H10_AUD_HISTORY_URL


def read_h10_daily_usd_per_aud(html: str) -> H10DailyRates:
    """Read the daily rates of the H.10 historical Australian dollar page.

    Args:
        html: Text of the page, as fetched by the caller.

    Returns:
        ``H10DailyRates`` with ``YYYY-MM-DD`` -> USD per AUD for each numeric
        day, the ``ND`` days listed separately (never filled), and the release
        date as ``YYYY-MM-DD`` when the page states one.

    Raises:
        ValueError: no rate table, a table head other than the Australian
            dollar, a unit line other than USD per AUD, no rows, an
            unreadable date, dates not strictly ascending, or a rate that is
            not a finite positive number.
    """
    if not isinstance(html, str):
        raise ValueError("html must be the page text")
    parser = _H10TableParser()
    parser.feed(html)
    parser.close()
    if parser.title is None:
        raise ValueError("No rate table: not an H.10 historical rates page")
    if " ".join(parser.title.split()) != TABLE_HEAD:
        raise ValueError(
            f"Table is {parser.title.strip()!r}, not the Australian dollar page"
        )
    unit = " ".join("".join(parser.unit).split())
    if not re.fullmatch(r"\(\s*Rates in " + re.escape(UNIT_LINE) + r"\s*\)", unit):
        raise ValueError(
            f"Expected a single unit line 'Rates in {UNIT_LINE}' for the rate table"
        )
    if not parser.rows:
        raise ValueError("No rate rows in the table")

    rates: dict[str, float] = {}
    no_data: list[str] = []
    last: date | None = None
    for label, cell in parser.rows:
        day = _day(label)
        if last is not None and day <= last:
            raise ValueError(f"Dates not in ascending order at {day.isoformat()}")
        last = day
        key = day.isoformat()
        if cell == NO_DATA:
            no_data.append(key)
        else:
            rates[key] = _rate(cell, key)
    return H10DailyRates(
        release_date=_release_date(html),
        rates=rates,
        no_data_dates=tuple(no_data),
    )


class _H10TableParser(HTMLParser):
    """Collect the unit preceding the rate table, its title and its body rows."""

    def __init__(self) -> None:
        super().__init__()
        self.title: str | None = None
        self.unit: list[str] = []
        self._unit_span_depth = 0
        self._skip_tag: str | None = None
        self._skip_depth = 0
        self.rows: list[tuple[str, str]] = []
        self._in_table = False
        self._in_head = False
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if self._skip_tag:
            if tag == self._skip_tag:
                self._skip_depth += 1
            return
        if self.title is None:
            attributes = dict(attrs)
            classes = (attributes.get("class") or "").split()
            if tag in ("script", "style", "template") or (
                tag in ("span", "div") and "hidden" in attributes
            ):
                self._skip_tag = tag
                self._skip_depth = 1
            elif tag == "table" and "pubtables" in classes:
                self.title = attributes.get("title") or ""
                self._in_table = True
            elif tag == "table" or "tablehead" in classes:
                # A preceding unit belongs to a different table.
                self.unit.clear()
            elif tag == "span" and (self._unit_span_depth or "tableunit" in classes):
                self._unit_span_depth += 1
        elif not self._in_table:
            return
        elif tag == "thead":
            self._in_head = True
        elif tag == "tr" and not self._in_head:
            self._finish_row()
            self._row = []
        elif tag in ("th", "td") and self._row is not None:
            self._finish_cell()
            self._cell = []

    def handle_endtag(self, tag):
        if self._skip_tag:
            if tag == self._skip_tag:
                self._skip_depth -= 1
                if self._skip_depth == 0:
                    self._skip_tag = None
            return
        if tag == "span" and self._unit_span_depth:
            self._unit_span_depth -= 1
        if not self._in_table:
            return
        if tag in ("th", "td"):
            self._finish_cell()
        elif tag in ("tr", "tbody", "table"):
            self._finish_row()
            if tag == "table":
                self._in_table = False
        elif tag == "thead":
            self._in_head = False

    def _finish_cell(self):
        if self._cell is not None and self._row is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None

    def _finish_row(self):
        if self._row is None:
            return
        self._finish_cell()
        if len(self._row) != 2:
            raise ValueError(f"Row with {len(self._row)} cells, expected 2")
        self.rows.append((self._row[0], self._row[1]))
        self._row = None

    def handle_data(self, data):
        if self._unit_span_depth and not self._skip_tag and self.title is None:
            self.unit.append(data)
        elif self._cell is not None:
            self._cell.append(data)

    def close(self):
        super().close()
        if self._in_table:
            raise ValueError("Truncated H.10 rate table")


def _day(label: str) -> date:
    match = re.fullmatch(r"([0-9]{1,2})-([A-Z]{3})-([0-9]{2})", label.strip())
    if match is None:
        raise ValueError(f"Cannot read date {label!r}")
    text = f"{match.group(1)}-{match.group(2).title()}-20{match.group(3)}"
    try:
        return datetime.strptime(text, "%d-%b-%Y").date()
    except ValueError:
        raise ValueError(f"Cannot read date {label!r}") from None


def _rate(cell: str, key: str) -> float:
    if re.fullmatch(r"[0-9]+(\.[0-9]+)?", cell) is None:
        raise ValueError(f"Invalid rate for {key}: {cell!r}")
    value = float(cell)
    if not isfinite(value) or value <= 0:
        raise ValueError(f"Invalid rate for {key}: {cell!r}")
    return value


def _release_date(html: str) -> str | None:
    match = re.search(
        r"Release Date:\s*(?:[A-Z][a-z]+,\s*)?([A-Z][a-z]+ [0-9]{1,2}, [0-9]{4})",
        html,
    )
    if match is None:
        return None
    return datetime.strptime(match.group(1), "%B %d, %Y").strftime("%Y-%m-%d")
