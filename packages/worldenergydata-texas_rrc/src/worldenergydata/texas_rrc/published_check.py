"""Compare a local PDQ snapshot with the Commission's own published figures.

Two public pages are used:

* the PDQ web query, field view, monthly totals
  (``https://webapps2.rrc.texas.gov/EWA/productionQueryAction.do``);
* "Texas Monthly Oil & Gas Production"
  (``https://www.rrc.texas.gov/oil-and-gas/research-and-statistics/production-data/texas-monthly-oil-gas-production/``).

The web query reads the Commission's live database, so later reports and
corrections make it differ from an older dump; the comparison reports both
numbers and their difference instead of asserting equality.

The query host refuses Python's TLS handshake (``SSLV3_ALERT_HANDSHAKE_FAILURE``
on 2026-12-29) while ``curl`` connects, so fetching runs ``curl``.
"""

from __future__ import annotations

import html as html_lib
import re
import subprocess
import tempfile
import urllib.parse
from pathlib import Path
from typing import Any, Iterable, Mapping

from worldenergydata.texas_rrc.local_snapshot import (
    YYYYMM_PATTERN,
    field_month_volumes,
    iter_pdq_rows,
    parse_volume,
)

EWA_QUERY_URL = "https://webapps2.rrc.texas.gov/EWA/productionQueryAction.do"
MONTHLY_PAGE_URL = (
    "https://www.rrc.texas.gov/oil-and-gas/research-and-statistics/"
    "production-data/texas-monthly-oil-gas-production/"
)
_MONTHS = ("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec").split()
_FULL_MONTHS = (
    "JANUARY FEBRUARY MARCH APRIL MAY JUNE JULY AUGUST SEPTEMBER OCTOBER "
    "NOVEMBER DECEMBER"
).split()

# EWA column -> PDQ field-table column; units as the page heads them.
EWA_FIELD_COLUMNS = {
    "oil_bbl": "FIELD_OIL_PROD_VOL",
    "casinghead_mcf": "FIELD_CSGD_PROD_VOL",
    "gas_well_gas_mcf": "FIELD_GAS_PROD_VOL",
    "condensate_bbl": "FIELD_COND_PROD_VOL",
}


def _text(page: str) -> str:
    page = re.sub(r"<script.*?</script>|<style.*?</style>", " ", page, flags=re.S)
    return re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", " ", page)))


def parse_ewa_field_monthly(page: str) -> dict[str, Any]:
    """Read the field name, number and monthly rows from an EWA results page."""
    text = _text(page)
    head = re.search(r"Field Name:\s*(.+?)\s*,\s*Field No\.:\s*(\d+)", text)
    if not head or "Oil (BBL)" not in text:
        raise ValueError("page is not an EWA field production result")
    header = re.search(
        r"Date Oil \(BBL\) Casinghead \(MCF\) GW Gas \(MCF\) Condensate \(BBL\)", text
    )
    if not header:
        raise ValueError("EWA result columns are not the expected four volumes")
    pager = re.search(r"(\d+) - (\d+) of (\d+) results", text)
    if pager and int(pager.group(2)) < int(pager.group(3)):
        raise ValueError(
            f"EWA result shows rows {pager.group(1)}-{pager.group(2)} of "
            f"{pager.group(3)}; query at most {EWA_PAGE_ROWS} months at a time"
        )
    rows: dict[str, dict[str, int]] = {}
    pattern = re.compile(
        r"\b(" + "|".join(_MONTHS) + r") (\d{4}) (\d+) (\d+) (\d+) (\d+)\b"
    )
    for match in pattern.finditer(text, header.end()):
        month = f"{match.group(2)}{_MONTHS.index(match.group(1)) + 1:02d}"
        rows[month] = dict(
            zip(EWA_FIELD_COLUMNS, (int(match.group(i)) for i in range(3, 7)))
        )
    if not rows:
        raise ValueError("EWA result lists no monthly rows")
    return {"field_name": head.group(1), "field_no": head.group(2), "months": rows}


_ROW = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S | re.I)
_CELL = re.compile(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", re.S | re.I)
_PUBLISHED_NUMBER = re.compile(r"\d{1,3}(?:,\d{3})*|\d+")


def _cells(row_html: str) -> list[str]:
    return [_text(cell).strip() for cell in _CELL.findall(row_html)]


def parse_statewide_monthly(page: str) -> dict[str, dict[str, int]]:
    """Read total oil (BBL) and total gas (MCF) by month from the monthly page.

    Returns ``{"oil_bbl": {"YYYYMM": n}, "gas_mcf": {...}}``. Values are read
    by table cell, so a month's value belongs to the year heading its own
    column; an empty cell is a missing month and is left out, never filled
    from the next column. A ``*`` before a value (a month still being
    reported) is dropped; the value is kept.

    Accepted input: the page's HTML as text. Not text raises ``TypeError``;
    a page without both tables, or a cell that is neither empty nor a whole
    number, raises ``ValueError``.
    """
    if not isinstance(page, str):
        raise TypeError("monthly page must be HTML text")
    sections = {
        "TOTAL OIL PRODUCTION (Barrels; includes Crude Oil and Condensate)": "oil_bbl",
        "TOTAL NATURAL GAS PRODUCTION (MCF, includes Gas Well Gas and "
        "Casinghead Gas)": "gas_mcf",
    }
    # A title may head the table in its own row or sit above it (``<h2>``);
    # each row belongs to the nearest title before it.
    starts = sorted(
        (match.start(), key)
        for title, key in sections.items()
        for match in re.finditer(
            r"\s+".join(re.escape(word) for word in title.split()), page
        )
    )
    result: dict[str, dict[str, int]] = {key: {} for _, key in starts}
    current: str | None = None
    years: list[str] = []
    next_title = 0
    for row in _ROW.finditer(page):
        while next_title < len(starts) and starts[next_title][0] < row.start(1):
            current, years = starts[next_title][1], []
            next_title += 1
        cells = _cells(row.group(1))
        if not cells or current is None:
            continue
        name = cells[0].upper()
        if name == "MONTH":
            years = cells[1:]
            if not all(re.fullmatch(r"\d{4}", year) for year in years):
                raise ValueError(f"monthly page year heading is malformed: {years}")
            continue
        if name == "ANNUAL TOTAL":
            current = None
            continue
        if name not in _FULL_MONTHS:
            continue
        if not years:
            raise ValueError(f"monthly page row {name} comes before its years")
        if len(cells) - 1 > len(years):
            raise ValueError(f"monthly page row {name} has more cells than years")
        month = _FULL_MONTHS.index(name) + 1
        for year, cell in zip(years, cells[1:]):
            value = cell.replace("*", "").strip()
            if not value:
                continue
            if not _PUBLISHED_NUMBER.fullmatch(value):
                raise ValueError(
                    f"monthly page {name} {year} is not a number: {cell!r}"
                )
            result[current][f"{year}{month:02d}"] = int(value.replace(",", ""))
    for key in sections.values():
        if key not in result:
            raise ValueError(f"monthly page has no {key} table")
    return result


def _curl(args: list[str]) -> str:
    completed = subprocess.run(
        ["curl", "-sS", "--fail", "-m", "180", "-A", "Mozilla/5.0", *args],
        check=True,
        capture_output=True,
    )
    return completed.stdout.decode("utf-8", errors="replace")


def fetch_ewa_field_monthly(field_no: str, start: str, end: str) -> str:
    """Return the EWA field result page for months ``start``..``end`` (YYYYMM)."""
    with tempfile.TemporaryDirectory() as work:
        jar = str(Path(work) / "cookies.txt")
        form = _curl(["-c", jar, "-b", jar, EWA_QUERY_URL])
        action = re.search(
            r'<form name="generalProductionQueryActionForm" method="post" '
            r'action="([^"]*)"',
            form,
        )
        if not action:
            raise ValueError("EWA query form not found")
        fields = {
            m.group(1): html_lib.unescape(m.group(2))
            for m in re.finditer(
                r'<input type="hidden" name="([^"]*)" value="([^"]*)">', form
            )
        }
        fields.update(
            {
                "searchArgs.initialViewArg": "Field",
                "searchArgs.startMonthArg": start[4:],
                "searchArgs.startYearArg": start[:4],
                "searchArgs.endMonthArg": end[4:],
                "searchArgs.endYearArg": end[:4],
                "searchArgs.fieldNumbersArg": field_no,
                "fieldNumberName": field_no,
                "operatorNumberName": "None Selected",
                "searchArgs.districtCodeArg": "None Selected",
                "searchArgs.onShoreCountyCodeArg": "None Selected",
                "searchArgs.offShoreCountyCodeArg": "None Selected",
                "searchArgs.leaseTypeArg": "Both",
                "submit": "Submit",
            }
        )
        body = Path(work) / "body.txt"
        body.write_text(urllib.parse.urlencode(fields), encoding="ascii")
        url = urllib.parse.urljoin(EWA_QUERY_URL, action.group(1))
        return _curl(["-c", jar, "-b", jar, "--data", f"@{body}", url])


EWA_PAGE_ROWS = 10


def month_windows(
    start: str, end: str, size: int = EWA_PAGE_ROWS
) -> list[tuple[str, str]]:
    """Split ``start``..``end`` (YYYYMM) into windows of at most ``size`` months.

    Accepted input: ``YYYYMM`` text with month 01-12 (``202613`` and
    ``202600`` are refused, not rolled into another year) and ``size`` a
    positive ``int``.
    """
    for value in (start, end):
        if not isinstance(value, str):
            raise TypeError("months must be YYYYMM text")
        if not YYYYMM_PATTERN.fullmatch(value):
            raise ValueError(f"month is not YYYYMM with month 01-12: {value!r}")
    if not isinstance(size, int) or isinstance(size, bool) or size < 1:
        raise ValueError("size must be a positive whole number")
    first = int(start[:4]) * 12 + int(start[4:]) - 1
    last = int(end[:4]) * 12 + int(end[4:]) - 1
    if last < first:
        raise ValueError("end month is before start month")
    windows = []
    for low in range(first, last + 1, size):
        high = min(low + size - 1, last)
        windows.append(
            (f"{low // 12}{low % 12 + 1:02d}", f"{high // 12}{high % 12 + 1:02d}")
        )
    return windows


def fetch_field_months(field_no: str, start: str, end: str) -> dict[str, Any]:
    """Fetch and merge EWA field results, one page-sized window at a time."""
    merged: dict[str, Any] | None = None
    for low, high in month_windows(start, end):
        page = parse_ewa_field_monthly(fetch_ewa_field_monthly(field_no, low, high))
        if merged is None:
            merged = page
        else:
            merged["months"].update(page["months"])
    assert merged is not None
    return merged


def fetch_monthly_page() -> str:
    """Return the Commission's monthly production page."""
    return _curl([MONTHLY_PAGE_URL])


def _difference(local: int | None, published: int) -> dict[str, Any]:
    """Both numbers and their gap; no gap when the local value is unknown.

    ``local`` is ``None`` when the snapshot has no row or a blank volume; it
    is never read as zero.
    """
    if local is None:
        return {
            "local": None,
            "published": published,
            "difference": None,
            "difference_pct": None,
        }
    gap = local - published
    return {
        "local": local,
        "published": published,
        "difference": gap,
        "difference_pct": round(100.0 * gap / published, 2) if published else None,
    }


def compare_fields(
    archive_path: Path | str,
    published: Iterable[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """One row per field and month: local PDQ value beside the published one."""
    pages = list(published)
    months = {month for page in pages for month in page["months"]}
    local = field_month_volumes(
        archive_path, (page["field_no"] for page in pages), months
    )
    rows = []
    for page in pages:
        for month, values in sorted(page["months"].items()):
            mine = local.get((page["field_no"], month))
            row: dict[str, Any] = {
                "field_no": page["field_no"],
                "field_name": page["field_name"],
                "month": month,
                "in_local_snapshot": mine is not None,
            }
            for key, column in EWA_FIELD_COLUMNS.items():
                row[key] = _difference(mine[column] if mine else None, values[key])
            rows.append(row)
    return rows


def statewide_local(
    archive_path: Path | str, months: Iterable[str]
) -> dict[str, dict[str, int]]:
    """Sum the district table into the monthly page's two totals.

    A month whose district rows leave any summed volume blank has no total
    (``None``): a blank district oil volume plus 10 BBL condensate is not a
    10 BBL state total.
    """
    wanted = set(months)
    oil: dict[str, int | None] = {}
    gas: dict[str, int | None] = {}
    columns = (
        "CYCLE_YEAR_MONTH",
        "DIST_OIL_PROD_VOL",
        "DIST_COND_PROD_VOL",
        "DIST_GAS_PROD_VOL",
        "DIST_CSGD_PROD_VOL",
    )
    for row in iter_pdq_rows(archive_path, "OG_DISTRICT_CYCLE_DATA_TABLE", columns):
        month = row["CYCLE_YEAR_MONTH"]
        if month not in wanted:
            continue
        for totals, part in ((oil, columns[1:3]), (gas, columns[3:])):
            values = [parse_volume(c, row[c]) for c in part]
            previous = totals.get(month, 0)
            totals[month] = (
                None
                if previous is None or any(v is None for v in values)
                else previous + sum(values)
            )
    return {"oil_bbl": oil, "gas_mcf": gas}


def compare_statewide(
    archive_path: Path | str,
    published: Mapping[str, Mapping[str, int]],
    months: Iterable[str],
) -> list[dict[str, Any]]:
    """Local district-table totals beside the monthly page, per month."""
    wanted = sorted(months)
    local = statewide_local(archive_path, wanted)
    rows = []
    for month in wanted:
        row: dict[str, Any] = {"month": month}
        for key in ("oil_bbl", "gas_mcf"):
            if month in published[key] and month in local[key]:
                row[key] = _difference(local[key][month], published[key][month])
        rows.append(row)
    return rows


__all__ = [
    "EWA_QUERY_URL",
    "MONTHLY_PAGE_URL",
    "compare_fields",
    "compare_statewide",
    "fetch_ewa_field_monthly",
    "fetch_field_months",
    "month_windows",
    "fetch_monthly_page",
    "parse_ewa_field_monthly",
    "parse_statewide_monthly",
    "statewide_local",
]
