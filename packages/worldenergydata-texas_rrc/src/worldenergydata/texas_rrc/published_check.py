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


def parse_statewide_monthly(page: str) -> dict[str, dict[str, int]]:
    """Read total oil (BBL) and total gas (MCF) by month from the monthly page.

    Returns ``{"oil_bbl": {"YYYYMM": n}, "gas_mcf": {...}}``. A ``*`` before a
    value (a month still being reported) is dropped; the value is kept.
    """
    text = _text(page)
    sections = {
        "oil_bbl": r"TOTAL OIL PRODUCTION \(Barrels; includes Crude Oil and Condensate\)",
        "gas_mcf": r"TOTAL NATURAL GAS PRODUCTION \(MCF, includes Gas Well Gas and "
        r"Casinghead Gas\)",
    }
    result: dict[str, dict[str, int]] = {}
    for key, title in sections.items():
        match = re.search(title + r" MONTH ((?:\d{4} )+)(.*?)ANNUAL TOTAL", text)
        if not match:
            raise ValueError(f"monthly page has no {key} table")
        years = match.group(1).split()
        body = match.group(2).replace("*", " ")
        values: dict[str, int] = {}
        for index, name in enumerate(_FULL_MONTHS):
            following = _FULL_MONTHS[index + 1] if index + 1 < 12 else "$"
            row = re.search(rf"\b{name}\b(.*?)(?=\b{following}\b|$)", body)
            if not row:
                continue
            numbers = re.findall(r"\d[\d,]*", row.group(1))
            for year, number in zip(years, numbers):
                values[f"{year}{index + 1:02d}"] = int(number.replace(",", ""))
        result[key] = values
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
    """Split ``start``..``end`` (YYYYMM) into windows of at most ``size`` months."""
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


def _difference(local: int, published: int) -> dict[str, Any]:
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
                row[key] = _difference(mine[column] if mine else 0, values[key])
            rows.append(row)
    return rows


def statewide_local(
    archive_path: Path | str, months: Iterable[str]
) -> dict[str, dict[str, int]]:
    """Sum the district table into the monthly page's two totals."""
    wanted = set(months)
    oil: dict[str, int] = {}
    gas: dict[str, int] = {}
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
        oil[month] = oil.get(month, 0) + sum(
            parse_volume(c, row[c]) or 0 for c in columns[1:3]
        )
        gas[month] = gas.get(month, 0) + sum(
            parse_volume(c, row[c]) or 0 for c in columns[3:]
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
