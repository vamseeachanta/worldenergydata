"""
ABOUTME: Field and asset operating costs (OPEX) from public disclosures, re-validated on every read (issue #1923).
ABOUTME: A figure without a cited page and quote is a TODO row with no value; nothing here is estimated or converted.

Input: ``data/modules/cost/curated/field_opex_observations.csv``, one row per
(asset, year, source, cost scope). The column contract and the vocabulary are
documented in ``data/modules/cost/curated/FIELD_OPEX.md``.

``PROVENANCE`` is one of:

* ``reported``: read off the cited page. The quoted text must contain every
  stored number exactly as written (thousands separators ignored).
* ``derived``: arithmetic on reported figures from the cited page.
  ``DERIVATION`` states the formula with its inputs, for example
  ``OPEX_VALUE = 412.0 / 25.3 (USD MM production costs / MMboe produced, p. 87)``.
* ``todo``: a candidate source that has not been read. It carries no value.

Values stay in the currency and money year of the source. No exchange rate
or escalation is applied.

Run ``python -m worldenergydata.cost.field_opex`` to validate and summarise.
"""

from __future__ import annotations

import argparse
import csv
import re
from collections import Counter
from datetime import date
from pathlib import Path

from worldenergydata.cost import megaprojects as mp

__all__ = [
    "ASSET_SCOPES",
    "COLUMNS",
    "COST_SCOPES",
    "OBSERVATIONS_CSV",
    "PROVENANCE",
    "UNITS",
    "load_observations",
    "select",
    "validate_rows",
]

OBSERVATIONS_CSV = "field_opex_observations.csv"

COLUMNS = (
    "OBSERVATION_ID",
    "FIELD",
    "OPERATOR",
    "REGION",
    "COUNTRY",
    "HOST_TYPE",
    "WATER_DEPTH_M",
    "YEAR",
    "OPEX_VALUE",
    "OPEX_LOW",
    "OPEX_HIGH",
    "UNIT",
    "CURRENCY",
    "MONEY_YEAR",
    "PRICE_BASIS",
    "ASSET_SCOPE",
    "COST_SCOPE",
    "PRODUCTION_BOEPD",
    "PROVENANCE",
    "DERIVATION",
    "SOURCE_TITLE",
    "SOURCE_URL",
    "PAGE_REFERENCE",
    "QUOTED_TEXT",
    "ACCESSED_DATE",
    "CONFIDENCE",
    "NOTES",
)

PROVENANCE = ("reported", "derived", "todo")
# What the figure is denominated per. Currency sits in its own column.
UNITS = ("per_boe", "mm_per_year", "per_well_per_year", "per_day")
# What the figure covers physically.
ASSET_SCOPES = ("field", "platform", "hub", "well", "company_segment", "country", "basin")
# What the figure covers financially. Lifting cost excludes transport and
# tariffs; production cost as defined in SEC Regulation S-X 4-10 and FASB
# ASC 932 excludes DD&A and income taxes and may include production taxes.
COST_SCOPES = ("lifting", "production", "incl_transport", "incl_lease", "total_opex")
PRICE_BASES = ("nominal", "real")
CONFIDENCES = ("high", "medium", "low")
VALUE_COLUMNS = ("OPEX_VALUE", "OPEX_LOW", "OPEX_HIGH")
CURRENCY = re.compile(r"^[A-Z]{3}$")
YEAR = re.compile(r"^\d{4}$")
FIRST_YEAR = 1950


def _number(text: str, what: str, key: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise ValueError(f"{key}: {what} {text!r} is not a number") from None
    if value != value or value in (float("inf"), float("-inf")):
        raise ValueError(f"{key}: {what} {text!r} is not finite")
    return value


def _year(text: str, what: str, key: str, today: date) -> int:
    if not YEAR.fullmatch(text) or not FIRST_YEAR <= int(text) <= today.year:
        raise ValueError(f"{key}: {what} {text!r} must be a year {FIRST_YEAR}-{today.year}")
    return int(text)


def _check_optional_measure(row: dict[str, str], column: str, key: str) -> None:
    if row[column] and _number(row[column], column, key) < 0:
        raise ValueError(f"{key}: {column} must not be negative")


def _check_todo(row: dict[str, str], key: str) -> None:
    filled = [c for c in VALUE_COLUMNS if row[c]]
    if filled:
        raise ValueError(f"{key}: a todo row carries no value ({', '.join(filled)})")
    if row["DERIVATION"]:
        raise ValueError(f"{key}: a todo row has no derivation")


def _check_valued(row: dict[str, str], key: str, today: date) -> None:
    value, low, high = (row[c] for c in VALUE_COLUMNS)
    if bool(low) != bool(high):
        raise ValueError(f"{key}: a range needs both OPEX_LOW and OPEX_HIGH")
    if not value and not low:
        raise ValueError(f"{key}: OPEX_VALUE or an OPEX_LOW/OPEX_HIGH range is required")
    numbers = {c: _number(row[c], c, key) for c in VALUE_COLUMNS if row[c]}
    if any(v <= 0 for v in numbers.values()):
        raise ValueError(f"{key}: operating costs must be positive")
    if low:
        if numbers["OPEX_LOW"] > numbers["OPEX_HIGH"]:
            raise ValueError(f"{key}: OPEX_LOW exceeds OPEX_HIGH")
        if value and not numbers["OPEX_LOW"] <= numbers["OPEX_VALUE"] <= numbers["OPEX_HIGH"]:
            raise ValueError(f"{key}: OPEX_VALUE lies outside its range")

    if row["UNIT"] not in UNITS:
        raise ValueError(f"{key}: UNIT must be one of {UNITS}")
    if not CURRENCY.fullmatch(row["CURRENCY"]):
        raise ValueError(f"{key}: CURRENCY must be an ISO 4217 code")
    if row["PRICE_BASIS"] not in PRICE_BASES:
        raise ValueError(f"{key}: PRICE_BASIS must be one of {PRICE_BASES}")
    money_year = _year(row["MONEY_YEAR"], "MONEY_YEAR", key, today)
    if row["PRICE_BASIS"] == "nominal" and money_year != int(row["YEAR"]):
        raise ValueError(f"{key}: a nominal figure is in the money of its own YEAR")
    if row["CONFIDENCE"] not in CONFIDENCES:
        raise ValueError(f"{key}: CONFIDENCE must be one of {CONFIDENCES}")
    for column in ("SOURCE_TITLE", "PAGE_REFERENCE", "QUOTED_TEXT", "ACCESSED_DATE"):
        if not row[column].strip():
            raise ValueError(f"{key}: {column} is required for a {row['PROVENANCE']} row")

    if row["PROVENANCE"] == "reported":
        if row["DERIVATION"]:
            raise ValueError(f"{key}: a reported row has no derivation; mark it derived")
        quote = row["QUOTED_TEXT"].replace(",", "")
        missing = [row[c] for c in VALUE_COLUMNS if row[c] and row[c] not in quote]
        if missing:
            raise ValueError(f"{key}: reported value(s) {missing} not found in QUOTED_TEXT")
    elif not row["DERIVATION"].strip():
        raise ValueError(f"{key}: a derived row must show its derivation")


def validate_rows(rows: list[dict[str, str]], today: date | None = None) -> list[dict[str, str]]:
    """Validate rows already read from the CSV; return them unchanged."""
    today = today or date.today()
    ids: set[str] = set()
    keys: set[tuple[str, ...]] = set()
    for row in rows:
        key = row["OBSERVATION_ID"]
        if not key.strip():
            raise ValueError(f"{OBSERVATIONS_CSV}: blank OBSERVATION_ID")
        if key in ids:
            raise ValueError(f"{OBSERVATIONS_CSV}: duplicate OBSERVATION_ID {key}")
        ids.add(key)
        natural = tuple(row[c] for c in (
            "FIELD", "YEAR", "ASSET_SCOPE", "COST_SCOPE", "UNIT", "SOURCE_URL", "PAGE_REFERENCE"
        ))
        if natural in keys:
            raise ValueError(f"{key}: duplicates another row's asset, year, scope and locator")
        keys.add(natural)

        for column in ("FIELD", "REGION", "COUNTRY", "SOURCE_URL"):
            if not row[column].strip():
                raise ValueError(f"{key}: {column} is required")
        if not row["SOURCE_URL"].startswith("https://"):
            raise ValueError(f"{key}: an https SOURCE_URL is required")
        _year(row["YEAR"], "YEAR", key, today)
        if row["ASSET_SCOPE"] not in ASSET_SCOPES:
            raise ValueError(f"{key}: ASSET_SCOPE must be one of {ASSET_SCOPES}")
        # A todo row may leave the cost scope blank until the source is read.
        if row["COST_SCOPE"] not in COST_SCOPES and not (
            row["PROVENANCE"] == "todo" and not row["COST_SCOPE"]
        ):
            raise ValueError(f"{key}: COST_SCOPE must be one of {COST_SCOPES}")
        for column in ("WATER_DEPTH_M", "PRODUCTION_BOEPD"):
            _check_optional_measure(row, column, key)
        if row["ACCESSED_DATE"]:
            mp._check_date(row["ACCESSED_DATE"])
            if len(row["ACCESSED_DATE"]) != 10 or date.fromisoformat(row["ACCESSED_DATE"]) > today:
                raise ValueError(f"{key}: ACCESSED_DATE must be a full past date")

        if row["PROVENANCE"] == "todo":
            _check_todo(row, key)
        elif row["PROVENANCE"] in ("reported", "derived"):
            _check_valued(row, key, today)
        else:
            raise ValueError(f"{key}: PROVENANCE must be one of {PROVENANCE}")
    return rows


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != COLUMNS:
            raise ValueError(f"{path.name}: header does not match schema")
        rows = list(reader)
    for row in rows:
        if None in row or None in row.values():
            raise ValueError(f"{path.name}: incorrect field count")
        for value in row.values():
            if any(ch in value for ch in mp.FORBIDDEN_TEXT):
                raise ValueError(f"{path.name}: en or em dash in {value!r}")
            if value != value.strip():
                raise ValueError(f"{path.name}: surrounding whitespace in {value!r}")
    return rows


def load_observations(
    root: Path | None = None, *, path: Path | None = None, today: date | None = None
) -> list[dict[str, str]]:
    """Read and validate the observations. ``path`` overrides the curated file."""
    path = path or mp.curated_dir(root) / OBSERVATIONS_CSV
    return validate_rows(_read(path), today)


def select(
    rows: list[dict[str, str]],
    *,
    unit: str,
    currency: str,
    cost_scope: str,
    price_basis: str,
    asset_scope: str | None = None,
) -> list[dict[str, str]]:
    """Valued rows that share one unit, currency, cost scope and price basis.

    All four are required so a caller cannot mix lifting with production cost,
    GBP with USD, or nominal with real figures by leaving a filter out.
    """
    for name, value, allowed in (
        ("unit", unit, UNITS),
        ("cost_scope", cost_scope, COST_SCOPES),
        ("price_basis", price_basis, PRICE_BASES),
    ):
        if value not in allowed:
            raise ValueError(f"{name} must be one of {allowed}")
    if not CURRENCY.fullmatch(currency):
        raise ValueError("currency must be an ISO 4217 code")
    if asset_scope is not None and asset_scope not in ASSET_SCOPES:
        raise ValueError(f"asset_scope must be one of {ASSET_SCOPES}")
    return [
        r for r in rows
        if r["PROVENANCE"] != "todo"
        and r["UNIT"] == unit
        and r["CURRENCY"] == currency
        and r["COST_SCOPE"] == cost_scope
        and r["PRICE_BASIS"] == price_basis
        and (asset_scope is None or r["ASSET_SCOPE"] == asset_scope)
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--path", type=Path, help="CSV to validate instead of the curated file")
    args = parser.parse_args(argv)
    rows = load_observations(path=args.path)
    by_status = Counter(r["PROVENANCE"] for r in rows)
    valued = [r for r in rows if r["PROVENANCE"] != "todo"]
    regions = sorted({r["REGION"] for r in valued})
    print(f"{len(rows)} rows valid: " + ", ".join(f"{k} {by_status[k]}" for k in PROVENANCE))
    print(f"valued rows cover {len(regions)} region(s): {', '.join(regions) or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
