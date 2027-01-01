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

Only displayed text is read: comments and the content of ``script``,
``style``, ``template`` and ``title`` elements, and of elements marked
``hidden`` or styled ``display: none`` / ``visibility: hidden``, are skipped
everywhere (table, footnote, release date). A header or AUSTRALIA row that
carries such hidden content is refused as ambiguous rather than read.
"""

import re
from dataclasses import dataclass
from datetime import datetime
from html.parser import HTMLParser
from math import isfinite

G5_TABLE_TITLE = "Foreign Exchange Rates -- G.5 Monthly"
USD_PER_UNIT_FOOTNOTE = "U.S. dollars per currency unit"
NO_DATA = "ND"
AUD_COUNTRY = "AUSTRALIA"
USD_PER_UNIT_MARKER = "*"
_NOT_DISPLAYED = ("script", "style", "template", "title")
_VOID = frozenset(
    "area base br col embed hr img input link meta source track wbr".split()
)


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
        html: Text of the G.5 release page, as fetched by the caller. The
            accepted domain is ``str`` (page text) only: ``None``, booleans,
            NumPy booleans, numbers (NaN included), NumPy integers and
            ``np.timedelta64``, dates, times, complex values, bytes and
            masked entries are refused; text that is not a G.5 page (empty,
            ``"nan"``, truncated markup) fails the table checks.

    Returns:
        ``G5Rates`` with ``YYYY-MM`` -> USD per AUD for each numeric month,
        the ``ND`` months listed separately (never filled), and the release
        date as ``YYYY-MM-DD`` when the page states one.

    Raises:
        ValueError: not page text, not the G.5 monthly table, not exactly one
            row labelled ``AUSTRALIA``, an AUD row whose marker is not the
            footnote's USD-per-unit marker ``*``, no single USD-per-unit
            footnote, hidden content in the header or AUD row, an unreadable
            month header, a cell count unlike the header, a rate that is not
            a finite positive number, or two different displayed release
            dates.
    """
    if not isinstance(html, str):
        raise ValueError("html must be the page text")
    parser = _G5TableParser()
    parser.feed(html)
    parser.close()
    if not parser.found_table:
        raise ValueError(f"No table titled {G5_TABLE_TITLE!r}: not the G.5 page")
    note = " ".join("".join(parser.footnote).split())
    _require_usd_per_unit_footnote(note)
    if parser.header_hidden:
        raise ValueError("G.5 header carries hidden content: ambiguous, refused")

    months = [_month_key(text) for text in parser.header[2:]]
    if not months:
        raise ValueError("No month columns in the G.5 table header")
    aud = [
        (row, hidden)
        for row, hidden in zip(parser.rows, parser.row_hidden)
        if row and _country(row[0])[1] == AUD_COUNTRY
    ]
    if len(aud) != 1:
        raise ValueError(f"Expected one {AUD_COUNTRY} row, found {len(aud)}")
    row, hidden = aud[0]
    if hidden:
        raise ValueError(
            "AUSTRALIA row carries hidden content: the displayed rate is "
            "ambiguous, refused"
        )
    marker = _country(row[0])[0]
    if not marker:
        raise ValueError(
            "AUSTRALIA row has no asterisk: the rate would be AUD per USD, "
            "not USD per AUD; refused rather than inverted"
        )
    if marker != USD_PER_UNIT_MARKER:
        raise ValueError(
            f"AUSTRALIA row marker {marker!r} is not the USD-per-unit marker "
            f"{USD_PER_UNIT_MARKER!r} of the footnote: refused"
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
        release_date=_release_date("".join(parser.text)),
        rates=rates,
        no_data_months=tuple(no_data),
    )


class _G5TableParser(HTMLParser):
    """Collect displayed G.5 rows, the note after the table and page text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found_table = False
        self.header: list[str] = []
        self.header_hidden = False
        self.rows: list[list[str]] = []
        self.row_hidden: list[bool] = []
        self.footnote: list[str] = []
        self.text: list[str] = []
        self._after_table = False
        self._ignored: list[str] = []
        self._in_table = False
        self._in_head = False
        self._row: list[str] | None = None
        self._row_has_hidden = False
        self._cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if self._ignored:
            if tag == self._ignored[-1]:
                self._ignored.append(tag)
            return
        if _not_displayed(tag, attrs):
            if self._row is not None:
                self._row_has_hidden = True
            if tag not in _VOID:
                self._ignored.append(tag)
            return
        if self._after_table:
            if tag == "table":
                self._after_table = False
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
            self._row_has_hidden = False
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
                self.header_hidden = self._row_has_hidden
            else:
                self.rows.append(self._row)
                self.row_hidden.append(self._row_has_hidden)
            self._row = None
        elif tag == "thead":
            self._in_head = False
        elif tag == "table":
            self._in_table = False
            self._after_table = True

    def handle_data(self, data):
        if self._ignored:
            return
        self.text.append(data)
        if self._after_table and (self.footnote or data.strip()):
            self.footnote.append(data)
        elif self._cell is not None:
            self._cell.append(data)


def _not_displayed(tag: str, attrs) -> bool:
    attributes = dict(attrs)
    style = attributes.get("style") or ""
    return (
        tag in _NOT_DISPLAYED
        or "hidden" in attributes
        or re.search(r"display\s*:\s*none|visibility\s*:\s*hidden", style, re.I)
        is not None
    )


def _country(label: str) -> tuple[str, str]:
    """Split a country cell into its footnote marker and normalized name."""
    match = re.fullmatch(r"(\**)\s*(.*)", " ".join(label.split()))
    return match.group(1), match.group(2).upper()


def _require_usd_per_unit_footnote(note: str) -> None:
    """Require the note to define the ``*`` marker once, as USD per unit."""
    definitions = re.findall(r"(\*+)\s*([^*]*)", note)
    star = [text for marker, text in definitions if marker == USD_PER_UNIT_MARKER]
    if (
        not note.startswith(USD_PER_UNIT_MARKER)
        or len(star) != 1
        or not re.match(re.escape(USD_PER_UNIT_FOOTNOTE) + r"(?:\.|$)", star[0].strip())
    ):
        raise ValueError(
            f"No footnote '*  {USD_PER_UNIT_FOOTNOTE}': the AUD quote is not established"
        )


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


def _release_date(text: str) -> str | None:
    """Release date from the displayed page text; two different dates refuse."""
    found = {
        datetime.strptime(date, "%B %d, %Y").strftime("%Y-%m-%d")
        for date in re.findall(
            r"Release Date:\s*([A-Z][a-z]+ [0-9]{1,2}, [0-9]{4})",
            " ".join(text.split()),
        )
    }
    if len(found) > 1:
        raise ValueError(f"Conflicting displayed release dates {sorted(found)}")
    return found.pop() if found else None
