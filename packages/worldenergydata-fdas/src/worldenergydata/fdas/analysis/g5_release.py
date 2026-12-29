"""Reader of the Board's G.5 monthly release page, Australian dollar row (#824).

The page read is the G.5 Foreign Exchange Rates (monthly averages) release,
https://www.federalreserve.gov/releases/g5/current/default.htm (terms and
basis in ``fx_basis.FRB_H10_AUD_USD``). Its markup, observed on 2026-12-26:

- a table titled ``Foreign Exchange Rates -- G.5 Monthly``, with one column
  header per month (``November 2026``) after ``COUNTRY`` and ``CURRENCY``;
- a note that rates are in currency units per U.S. dollar except as noted;
- the row ``*AUSTRALIA`` / ``DOLLAR``, whose asterisk the page footnote reads
  as ``U.S. dollars per currency unit``, the ``usd_per_unit`` convention of
  ``fx_basis.monthly_prices_to_usd``;
- ``ND`` for a month with no data (the Board's no-data marker; inference from
  the H.10 and G.5 release tables, no ND cell was on the page read).

The reader takes page text the caller fetched; it makes no request and
commits no rate. It refuses a page whose AUD row or footnote does not carry
the USD-per-AUD quote, rather than inverting a rate.
"""

import re
from dataclasses import dataclass
from datetime import datetime
from html.parser import HTMLParser
from math import isfinite

G5_TABLE_TITLE = "Foreign Exchange Rates -- G.5 Monthly"
USD_PER_UNIT_FOOTNOTE = "U.S. dollars per currency unit"
NO_DATA = "ND"


@dataclass(frozen=True)
class G5Rates:
    """USD per AUD by month, as published on one G.5 release page."""

    release_date: str | None
    rates: dict[str, float]
    no_data_months: tuple[str, ...]
    quote: str = USD_PER_UNIT_FOOTNOTE
    source_url: str = "https://www.federalreserve.gov/releases/g5/current/default.htm"


def read_g5_usd_per_aud(html: str) -> G5Rates:
    """Read the Australian dollar row of a G.5 monthly release page.

    Args:
        html: Text of the G.5 release page, as fetched by the caller.

    Returns:
        ``G5Rates`` with ``YYYY-MM`` -> USD per AUD for each numeric month,
        the ``ND`` months listed separately (never filled), and the release
        date as ``YYYY-MM-DD`` when the page states one.

    Raises:
        ValueError: not the G.5 monthly table, no AUD row, an AUD row
            without the asterisk, no USD-per-unit footnote, an unreadable
            month header, a cell count unlike the header, or a rate that is
            not a finite positive number.
    """
    if not isinstance(html, str):
        raise ValueError("html must be the page text")
    parser = _G5TableParser()
    parser.feed(html)
    parser.close()
    if not parser.found_table:
        raise ValueError(f"No table titled {G5_TABLE_TITLE!r}: not the G.5 page")
    note = " ".join("".join(parser.footnote).split())
    if not re.match(r"\*\s*" + re.escape(USD_PER_UNIT_FOOTNOTE) + r"(?:\.|$)", note):
        raise ValueError(
            f"No footnote '*  {USD_PER_UNIT_FOOTNOTE}': the AUD quote is not established"
        )

    months = [_month_key(text) for text in parser.header[2:]]
    if not months:
        raise ValueError("No month columns in the G.5 table header")
    aud = [row for row in parser.rows if row and "AUSTRALIA" in row[0].upper()]
    if len(aud) != 1:
        raise ValueError(f"Expected one AUSTRALIA row, found {len(aud)}")
    row = aud[0]
    if not row[0].lstrip().startswith("*"):
        raise ValueError(
            "AUSTRALIA row has no asterisk: the rate would be AUD per USD, "
            "not USD per AUD; refused rather than inverted"
        )
    if len(row) != len(parser.header):
        raise ValueError(
            f"AUSTRALIA row has {len(row)} cells, header has {len(parser.header)}"
        )
    if row[1].upper() != "DOLLAR":
        raise ValueError("Expected DOLLAR as the AUSTRALIA currency")

    rates: dict[str, float] = {}
    no_data: list[str] = []
    for month, cell in zip(months, row[2:]):
        if month in rates or month in no_data:
            raise ValueError(f"Duplicate month column {month}")
        if cell == NO_DATA:
            no_data.append(month)
            continue
        rates[month] = _rate(cell, month)
    return G5Rates(
        release_date=_release_date(html),
        rates=rates,
        no_data_months=tuple(no_data),
    )


class _G5TableParser(HTMLParser):
    """Collect the G.5 rows and the note immediately following the table."""

    def __init__(self) -> None:
        super().__init__()
        self.found_table = False
        self.header: list[str] = []
        self.rows: list[list[str]] = []
        self.footnote: list[str] = []
        self._after_table = False
        self._ignored: list[str] = []
        self._in_table = False
        self._in_head = False
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if self._ignored:
            if tag == self._ignored[-1]:
                self._ignored.append(tag)
            return
        if self._after_table:
            attributes = dict(attrs)
            style = attributes.get("style") or ""
            if tag == "table":
                self._after_table = False
            elif (
                tag in ("script", "style", "template")
                or "hidden" in attributes
                or re.search(r"display\s*:\s*none|visibility\s*:\s*hidden", style, re.I)
            ):
                self._ignored.append(tag)
            return
        if tag == "table" and not self.found_table:
            if (dict(attrs).get("title") or "").strip() == G5_TABLE_TITLE:
                self.found_table = self._in_table = True
        elif not self._in_table:
            return
        elif tag == "thead":
            self._in_head = True
        elif tag == "tr":
            self._row = []
        elif tag in ("th", "td") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if self._ignored:
            if tag == self._ignored[-1]:
                self._ignored.pop()
            return
        if self._after_table and tag in ("p", "div") and self.footnote:
            self._after_table = False
        if not self._in_table:
            return
        if tag in ("th", "td") and self._cell is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._in_head:
                self.header = self._row
            else:
                self.rows.append(self._row)
            self._row = None
        elif tag == "thead":
            self._in_head = False
        elif tag == "table":
            self._in_table = False
            self._after_table = True

    def handle_data(self, data):
        if self._ignored:
            return
        if self._after_table and (self.footnote or data.strip()):
            self.footnote.append(data)
        elif self._cell is not None:
            self._cell.append(data)


def _month_key(text: str) -> str:
    try:
        return datetime.strptime(text.strip(), "%B %Y").strftime("%Y-%m")
    except ValueError:
        raise ValueError(f"Cannot read month header {text!r}") from None


def _rate(cell: str, month: str) -> float:
    if re.fullmatch(r"[0-9]+(\.[0-9]+)?", cell) is None:
        raise ValueError(f"Invalid rate for {month}: {cell!r}")
    value = float(cell)
    if not isfinite(value) or value <= 0:
        raise ValueError(f"Invalid rate for {month}: {cell!r}")
    return value


def _release_date(html: str) -> str | None:
    match = re.search(r"Release Date:\s*([A-Z][a-z]+ [0-9]{1,2}, [0-9]{4})", html)
    if match is None:
        return None
    return datetime.strptime(match.group(1), "%B %d, %Y").strftime("%Y-%m-%d")
