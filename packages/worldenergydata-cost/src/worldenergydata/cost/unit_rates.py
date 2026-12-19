"""
ABOUTME: Unit rates for steel, line pipe, installation, subsea hardware, vessels and floaters (issue #1922).
ABOUTME: Stored as published; a converted column set names its index and factor, and the loader re-checks both.

Input: ``data/modules/cost/curated/unit_rates.csv``, one row per (item, source,
year). The column contract and vocabulary are in
``data/modules/cost/curated/UNIT_RATES.md``.

``PROVENANCE`` is one of:

* ``reported``: read off the cited page. ``QUOTED_TEXT`` contains every stored
  number (thousands separators ignored).
* ``derived``: arithmetic on published figures. ``DERIVATION`` gives the formula
  with its inputs, for example ``RATE_VALUE = 1900 / (100 + 90)``.
* ``todo``: a candidate source not yet read. It carries no value.

``VALUE_KIND`` keeps ranges as ranges: ``point`` fills ``RATE_VALUE``;
``range`` fills ``RATE_LOW`` and ``RATE_HIGH``; ``lower_bound`` fills only
``RATE_LOW``; ``upper_bound`` fills only ``RATE_HIGH``.

``CONVERTED_*`` hold the same figures times ``CONVERSION_FACTOR``, which must
equal index(target year) / index(money year) for the named component in
``cost_component_timeseries.csv``, rounded to 4 decimals. No FX is applied.

Run ``python -m worldenergydata.cost.unit_rates`` to validate and summarise.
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
    "CATEGORIES",
    "COLUMNS",
    "RATES_CSV",
    "SCOPES",
    "UNITS",
    "VALUE_KINDS",
    "load_index",
    "load_rates",
    "select",
    "validate_rows",
]

RATES_CSV = "unit_rates.csv"
INDEX_CSV = "cost_component_timeseries.csv"

COLUMNS = (
    "RATE_ID",
    "CATEGORY",
    "ITEM",
    "UNIT",
    "CURRENCY",
    "MONEY_YEAR",
    "YEAR",
    "VALUE_KIND",
    "RATE_VALUE",
    "RATE_LOW",
    "RATE_HIGH",
    "SCOPE",
    "SCOPE_NOTE",
    "REGION",
    "COUNTRY",
    "SOURCE_CONTEXT",
    "PROVENANCE",
    "DERIVATION",
    "EVIDENCE",
    "SOURCE_TITLE",
    "SOURCE_URL",
    "PAGE_REFERENCE",
    "QUOTED_TEXT",
    "ACCESSED_DATE",
    "CONVERTED_VALUE",
    "CONVERTED_LOW",
    "CONVERTED_HIGH",
    "CONVERTED_CURRENCY",
    "CONVERTED_MONEY_YEAR",
    "CONVERSION_INDEX",
    "CONVERSION_INDEX_SOURCE",
    "CONVERSION_FACTOR",
    "CONFIDENCE",
    "NOTES",
)

CATEGORIES = (
    "steel_plate",
    "line_pipe",
    "installation",
    "subsea_hardware",
    "vessel_day_rate",
    "floater",
)
UNITS = ("per_tonne", "per_short_ton", "mm_per_km", "mm_each", "per_day")
SCOPES = (
    "supply_only",
    "install_only",
    "epci_line",
    "epci_spsurf",
    "sps_package",
    "fabrication",
    "vessel_charter",
    "unstated",
)
VALUE_KINDS = ("point", "range", "lower_bound", "upper_bound")
PROVENANCE = ("reported", "derived", "todo")
CONFIDENCES = ("high", "medium", "low")
READ_AT_SOURCE = "read_at_source"
# Curated files a derived row may draw its inputs from; each has SOURCE_URL.
EVIDENCE_FILES = ("contract_awards.csv", "cost_component_timeseries.csv")

RATE_COLUMNS = ("RATE_VALUE", "RATE_LOW", "RATE_HIGH")
CONVERTED = dict(
    zip(RATE_COLUMNS, ("CONVERTED_VALUE", "CONVERTED_LOW", "CONVERTED_HIGH"))
)
CONVERSION_COLUMNS = (
    *CONVERTED.values(),
    "CONVERTED_CURRENCY",
    "CONVERTED_MONEY_YEAR",
    "CONVERSION_INDEX",
    "CONVERSION_INDEX_SOURCE",
    "CONVERSION_FACTOR",
)
KIND_COLUMNS = {
    "point": ("RATE_VALUE",),
    "range": ("RATE_LOW", "RATE_HIGH"),
    "lower_bound": ("RATE_LOW",),
    "upper_bound": ("RATE_HIGH",),
}
CURRENCY = re.compile(r"^[A-Z]{3}$")
COUNTRY = re.compile(r"^[A-Z]{2}$")
RATE_ID = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
YEAR = re.compile(r"^\d{4}$")
FIRST_YEAR = 1950

# component -> year -> (value, source URL, currency of the index)
Index = dict[str, dict[int, tuple[float, str, str]]]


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
        raise ValueError(
            f"{key}: {what} {text!r} must be a year {FIRST_YEAR}-{today.year}"
        )
    return int(text)


def _decimals(text: str) -> int:
    return len(text.split(".", 1)[1]) if "." in text else 0


def _check_todo(row: dict[str, str], key: str) -> None:
    filled = [
        c
        for c in (*RATE_COLUMNS, *CONVERSION_COLUMNS, "VALUE_KIND", "DERIVATION")
        if row[c]
    ]
    if filled:
        raise ValueError(f"{key}: a todo row carries no value ({', '.join(filled)})")


def _check_conversion(
    row: dict[str, str],
    numbers: dict[str, float],
    key: str,
    index: Index | None,
    today: date,
) -> None:
    filled = [c for c in CONVERSION_COLUMNS if row[c]]
    if not filled:
        return
    for column in (
        "CONVERTED_CURRENCY",
        "CONVERTED_MONEY_YEAR",
        "CONVERSION_INDEX",
        "CONVERSION_INDEX_SOURCE",
        "CONVERSION_FACTOR",
    ):
        if not row[column]:
            raise ValueError(f"{key}: a conversion needs {column}")
    if row["CONVERTED_CURRENCY"] != row["CURRENCY"]:
        raise ValueError(
            f"{key}: no FX conversion is allowed; CONVERTED_CURRENCY must equal CURRENCY"
        )
    if not row["CONVERSION_INDEX_SOURCE"].startswith("https://"):
        raise ValueError(f"{key}: an https CONVERSION_INDEX_SOURCE is required")
    target = _year(row["CONVERTED_MONEY_YEAR"], "CONVERTED_MONEY_YEAR", key, today)
    factor = _number(row["CONVERSION_FACTOR"], "CONVERSION_FACTOR", key)
    for column, conv in CONVERTED.items():
        if bool(row[column]) != bool(row[conv]):
            raise ValueError(f"{key}: {conv} must be filled exactly when {column} is")
        if row[conv]:
            expected = numbers[column] * factor
            converted = _number(row[conv], conv, key)
            tolerance = 0.6 * 10 ** -_decimals(row[conv])
            if abs(converted - expected) > tolerance:
                raise ValueError(
                    f"{key}: {conv} {converted} != {column} x factor ({expected:.4f})"
                )
    if index is None:
        return
    series = index.get(row["CONVERSION_INDEX"])
    if series is None:
        raise ValueError(
            f"{key}: CONVERSION_INDEX {row['CONVERSION_INDEX']!r} is not in {INDEX_CSV}"
        )
    money_year = int(row["MONEY_YEAR"])
    for year in (money_year, target):
        if year not in series:
            raise ValueError(f"{key}: {row['CONVERSION_INDEX']} has no {year} value")
    if series[target][2] != row["CURRENCY"]:
        raise ValueError(
            f"{key}: {row['CONVERSION_INDEX']} is a {series[target][2]} index;"
            f" it cannot escalate a {row['CURRENCY']} rate"
        )
    if series[target][1] != row["CONVERSION_INDEX_SOURCE"]:
        raise ValueError(
            f"{key}: CONVERSION_INDEX_SOURCE does not match the index's source"
        )
    expected_factor = round(series[target][0] / series[money_year][0], 4)
    if abs(factor - expected_factor) > 5e-5:
        raise ValueError(
            f"{key}: CONVERSION_FACTOR {factor} != index ratio {expected_factor}"
        )


def _check_valued(
    row: dict[str, str],
    key: str,
    today: date,
    index: Index | None,
    evidence_urls: dict[str, set[str]] | None,
) -> None:
    kind = row["VALUE_KIND"]
    if kind not in VALUE_KINDS:
        raise ValueError(f"{key}: VALUE_KIND must be one of {VALUE_KINDS}")
    expected = set(KIND_COLUMNS[kind])
    filled = {c for c in RATE_COLUMNS if row[c]}
    if filled != expected:
        raise ValueError(
            f"{key}: VALUE_KIND {kind} fills exactly {sorted(expected)}, found {sorted(filled)}"
        )
    numbers = {c: _number(row[c], c, key) for c in filled}
    if any(v <= 0 for v in numbers.values()):
        raise ValueError(f"{key}: rates must be positive")
    if kind == "range" and numbers["RATE_LOW"] >= numbers["RATE_HIGH"]:
        raise ValueError(f"{key}: RATE_LOW must be below RATE_HIGH")

    if row["UNIT"] not in UNITS:
        raise ValueError(f"{key}: UNIT must be one of {UNITS}")
    if row["SCOPE"] not in SCOPES:
        raise ValueError(f"{key}: SCOPE must be one of {SCOPES}")
    if not CURRENCY.fullmatch(row["CURRENCY"]):
        raise ValueError(f"{key}: CURRENCY must be an ISO 4217 code")
    _year(row["MONEY_YEAR"], "MONEY_YEAR", key, today)
    if row["CONFIDENCE"] not in CONFIDENCES:
        raise ValueError(f"{key}: CONFIDENCE must be one of {CONFIDENCES}")
    for column in ("SOURCE_TITLE", "PAGE_REFERENCE", "ACCESSED_DATE", "EVIDENCE"):
        if not row[column]:
            raise ValueError(f"{key}: {column} is required for a valued row")

    evidence = row["EVIDENCE"]
    if evidence == READ_AT_SOURCE:
        if not row["QUOTED_TEXT"]:
            raise ValueError(f"{key}: a row read at source must quote the text")
    elif evidence in EVIDENCE_FILES:
        if (
            evidence_urls is not None
            and row["SOURCE_URL"] not in evidence_urls[evidence]
        ):
            raise ValueError(f"{key}: SOURCE_URL is not cited in {evidence}")
    else:
        raise ValueError(
            f"{key}: EVIDENCE must be {READ_AT_SOURCE!r} or one of {EVIDENCE_FILES}"
        )

    if row["PROVENANCE"] == "reported":
        if row["DERIVATION"]:
            raise ValueError(
                f"{key}: a reported row has no derivation; mark it derived"
            )
        quote = row["QUOTED_TEXT"].replace(",", "")
        missing = [row[c] for c in filled if row[c] not in quote]
        if missing:
            raise ValueError(
                f"{key}: reported value(s) {missing} not found in QUOTED_TEXT"
            )
    else:
        derivation = row["DERIVATION"]
        missing = [
            c
            for c in filled
            if not derivation.startswith(c) and f"; {c} =" not in derivation
        ]
        if missing:
            raise ValueError(f"{key}: DERIVATION must give a formula for {missing}")

    _check_conversion(row, numbers, key, index, today)


def validate_rows(
    rows: list[dict[str, str]],
    today: date | None = None,
    *,
    index: Index | None = None,
    evidence_urls: dict[str, set[str]] | None = None,
) -> list[dict[str, str]]:
    """Validate rows already read from the CSV; return them unchanged.

    ``index`` and ``evidence_urls`` enable the cross-file checks (conversion
    factor against the held index, cited URL present in the evidence file).
    """
    today = today or date.today()
    ids: set[str] = set()
    for row in rows:
        key = row["RATE_ID"]
        if not RATE_ID.fullmatch(key):
            raise ValueError(f"{RATES_CSV}: bad RATE_ID {key!r}")
        if key in ids:
            raise ValueError(f"{RATES_CSV}: duplicate RATE_ID {key}")
        ids.add(key)
        if row["CATEGORY"] not in CATEGORIES:
            raise ValueError(f"{key}: CATEGORY must be one of {CATEGORIES}")
        for column in ("ITEM", "REGION", "SOURCE_TITLE", "SOURCE_URL"):
            if not row[column]:
                raise ValueError(f"{key}: {column} is required")
        if not row["SOURCE_URL"].startswith("https://"):
            raise ValueError(f"{key}: an https SOURCE_URL is required")
        if row["UNIT"] not in UNITS:
            raise ValueError(f"{key}: UNIT must be one of {UNITS}")
        if not COUNTRY.fullmatch(row["COUNTRY"]):
            raise ValueError(f"{key}: COUNTRY must be ISO 3166 alpha-2 or XX")
        if row["ACCESSED_DATE"]:
            mp._check_date(row["ACCESSED_DATE"])
            if (
                len(row["ACCESSED_DATE"]) != 10
                or date.fromisoformat(row["ACCESSED_DATE"]) > today
            ):
                raise ValueError(f"{key}: ACCESSED_DATE must be a full past date")

        if row["PROVENANCE"] == "todo":
            _check_todo(row, key)
        elif row["PROVENANCE"] in ("reported", "derived"):
            _year(row["YEAR"], "YEAR", key, today)
            _check_valued(row, key, today, index, evidence_urls)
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


def load_index(curated: Path) -> Index:
    """Annual index values and source URL per component, from the component time series."""
    index: Index = {}
    with (curated / INDEX_CSV).open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row["COMPONENT"].startswith("index_") and row["PROVENANCE"] == "sourced":
                index.setdefault(row["COMPONENT"], {})[int(row["YEAR"])] = (
                    float(row["VALUE"]),
                    row["SOURCE_URL"],
                    row["CURRENCY"],
                )
    return index


def _evidence_urls(curated: Path) -> dict[str, set[str]]:
    urls: dict[str, set[str]] = {}
    for name in EVIDENCE_FILES:
        with (curated / name).open(newline="", encoding="utf-8") as handle:
            urls[name] = {row["SOURCE_URL"] for row in csv.DictReader(handle)}
    return urls


def load_rates(
    root: Path | None = None, *, path: Path | None = None, today: date | None = None
) -> list[dict[str, str]]:
    """Read and validate the unit rates, including the cross-file checks.

    ``path`` overrides the rates file; the index and evidence files are always
    read from the curated directory.
    """
    curated = mp.curated_dir(root)
    return validate_rows(
        _read(path or curated / RATES_CSV),
        today,
        index=load_index(curated),
        evidence_urls=_evidence_urls(curated),
    )


def select(
    rows: list[dict[str, str]],
    *,
    category: str,
    unit: str,
    currency: str,
    scope: str,
) -> list[dict[str, str]]:
    """Valued rows sharing one category, unit, currency and scope.

    All four are required so a caller cannot mix an EPCI per-km rate with a
    supply-only price, or EUR with USD, by leaving a filter out.
    """
    for name, value, allowed in (
        ("category", category, CATEGORIES),
        ("unit", unit, UNITS),
        ("scope", scope, SCOPES),
    ):
        if value not in allowed:
            raise ValueError(f"{name} must be one of {allowed}")
    if not CURRENCY.fullmatch(currency):
        raise ValueError("currency must be an ISO 4217 code")
    return [
        r
        for r in rows
        if r["PROVENANCE"] != "todo"
        and r["CATEGORY"] == category
        and r["UNIT"] == unit
        and r["CURRENCY"] == currency
        and r["SCOPE"] == scope
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument(
        "--path", type=Path, help="CSV to validate instead of the curated file"
    )
    args = parser.parse_args(argv)
    rows = load_rates(path=args.path)
    print(f"{len(rows)} rows valid")
    counts = Counter((r["CATEGORY"], r["PROVENANCE"] == "todo") for r in rows)
    for category in CATEGORIES:
        print(
            f"  {category}: {counts[(category, False)]} valued, {counts[(category, True)]} todo"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
