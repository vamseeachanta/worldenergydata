"""Load and check the regional sanctioned-project cost register, 2016-2026 (#1897).

The register lives in one staging CSV per region tranche under
``data/modules/cost/staging/<tranche>-2016-2026.csv``. The tranches were built
at different times, so their column sets differ slightly (the Americas file has
no ``CAPEX_LOCAL``/``CURRENCY``; only the Africa and Middle East file has
``TOPSIDES_WEIGHT_T``). This module reads all of them into one record type and
applies the rules every row must meet:

* a figure needs a source: a row with a CAPEX value must carry a source URL, a
  verbatim quote, the money (statement) year, the currency and the scope;
* blank cells mean *not public* and stay ``None`` — nothing is estimated here;
  the literal text ``not public`` is accepted as a blank;
* FID years fall in 2016-2026; confidence is high, medium or low.

The schema is documented in ``docs/modules/cost/SANCTIONED_REGISTER_2016_2026.md``.
"""

from __future__ import annotations

import csv
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from worldenergydata.cost.data_collection.operator_statement_registry import (
    validate_url,
)

#: Tranche key -> file name under ``data/modules/cost/staging``.
TRANCHES: dict[str, str] = {
    "americas": "americas-2016-2026.csv",
    "asia-pacific-caspian": "asia-pacific-caspian-2016-2026.csv",
    "europe": "europe-2016-2026.csv",
    "africa-middle-east": "africa-middle-east-2016-2026.csv",
}

STAGING_DIR = Path("data/modules/cost/staging")
NOT_PUBLIC = "not public"
FID_YEAR_RANGE = (2016, 2026)
CONFIDENCE_LEVELS = frozenset({"high", "medium", "low"})

#: Columns every tranche must have (the curated 26 plus the shared additions).
REQUIRED_COLUMNS: tuple[str, ...] = (
    "PROJECT",
    "OPERATOR",
    "REGION",
    "COUNTRY",
    "WATER_DEPTH_M",
    "FID_YEAR",
    "FIRST_OIL_YEAR",
    "SANCTIONED_CAPEX_USD_MM",
    "ACTUAL_COST_USD_MM",
    "CAPEX_BASIS",
    "WELL_COUNT",
    "DEVELOPMENT_TYPE",
    "HOST_TYPE",
    "SURF_KM",
    "PEAK_PRODUCTION_BOEPD",
    "RECOVERABLE_RESOURCE_MMBOE",
    "USD_PER_BOE",
    "SOURCE_TITLE",
    "SOURCE_URL",
    "PAGE_REFERENCE",
    "QUOTED_TEXT",
    "ACCESSED_DATE",
    "CONFIDENCE",
    "SOURCE_PRIORITY",
    "NOTES",
    "SCOPE_IS_OFFSHORE_ONLY",
    "CAPEX_STATEMENT_YEAR",
    "CAPEX_SCOPE",
    "PRODUCER_WELLS",
    "INJECTOR_WELLS",
    "SUBSEA_TREES",
    "MANIFOLDS",
    "UMBILICAL_KM",
    "RISER_COUNT",
    "RISER_TYPE",
    "TIEBACK_KM",
    "PARTNERS",
)
#: Columns a tranche may lack; missing means not public for every row.
OPTIONAL_COLUMNS: tuple[str, ...] = ("CAPEX_LOCAL", "CURRENCY", "TOPSIDES_WEIGHT_T")

#: Cost-driving quantities, column -> attribute.
QUANTITY_COLUMNS: dict[str, str] = {
    "WATER_DEPTH_M": "water_depth_m",
    "WELL_COUNT": "well_count",
    "PRODUCER_WELLS": "producer_wells",
    "INJECTOR_WELLS": "injector_wells",
    "SUBSEA_TREES": "subsea_trees",
    "MANIFOLDS": "manifolds",
    "SURF_KM": "surf_km",
    "UMBILICAL_KM": "umbilical_km",
    "RISER_COUNT": "riser_count",
    "TIEBACK_KM": "tieback_km",
    "TOPSIDES_WEIGHT_T": "topsides_weight_t",
    "PEAK_PRODUCTION_BOEPD": "peak_production_boepd",
    "RECOVERABLE_RESOURCE_MMBOE": "recoverable_resource_mmboe",
}


_SECOND_SOURCE = re.compile(
    r"second[_ ]source[a-z_]*\s*[=:]\s*https?://", re.IGNORECASE
)


class RegisterError(ValueError):
    """A register file breaks a rule; the message lists every problem."""


@dataclass(frozen=True)
class RegisterRow:
    """One project or phase in a regional tranche."""

    tranche: str
    project: str
    operator: str
    region: str
    country: str
    fid_year: int | None
    first_oil_year: int | None
    #: The CAPEX in the currency the source states (``CAPEX_LOCAL``), or the
    #: USD column when the tranche records USD only.
    capex_announced: float | None
    currency: str | None
    #: The money year of the figure (``CAPEX_STATEMENT_YEAR``).
    money_year: int | None
    capex_usd_mm: float | None
    capex_scope: str
    capex_basis: str
    development_type: str
    host_type: str
    riser_type: str
    partners: str
    source_title: str
    source_url: str
    page_reference: str
    quoted_text: str
    accessed_date: str
    confidence: str
    source_priority: str
    scope_is_offshore_only: bool | None
    notes: str
    quantities: dict[str, float | None] = field(default_factory=dict)

    @property
    def has_capex(self) -> bool:
        return self.capex_announced is not None

    @property
    def has_second_source(self) -> bool:
        """True when NOTES give a second-source URL (``second_source=https://...``).

        A note saying ``SECOND_SOURCE=none found`` or ``not established`` does
        not count; only a recorded URL does.
        """
        return bool(_SECOND_SOURCE.search(self.notes))

    def not_public(self) -> list[str]:
        """Quantity attributes with no public value in this row."""
        return [name for name, value in self.quantities.items() if value is None]


def _blank(value: str | None) -> bool:
    text = (value or "").strip()
    return not text or text.lower() == NOT_PUBLIC


def _float(value: str) -> float | None:
    """Parse finite nonnegative decimal text, including .5 and grouped thousands.

    Blanks and 'not public' mean absent. Non-text inputs are invalid CSV cells.
    """
    if not isinstance(value, str):
        raise ValueError("expected a numeric CSV cell")
    text = value.strip()
    if _blank(text):
        return None
    if text.startswith("."):
        text = "0" + text
    if not re.fullmatch(
        r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?", text
    ):
        raise ValueError(f"expected a finite decimal quantity, got {value!r}")
    number = float(text.replace(",", ""))
    if not math.isfinite(number):
        raise ValueError(f"expected a finite number, got {value!r}")
    return number


def _int(value: str) -> int | None:
    """Parse a whole decimal CSV cell, blank or 'not public'."""
    number = _float(value)
    if number is None:
        return None
    if not number.is_integer():
        raise ValueError(f"expected a whole number, got {value!r}")
    return int(number)


def _bool(value: str | None) -> bool | None:
    if _blank(value):
        return None
    text = str(value).strip().lower()
    if text not in {"true", "false"}:
        raise ValueError(f"expected True or False, got {value!r}")
    return text == "true"


def _text(record: dict[str, str], column: str) -> str:
    value = record.get(column) or ""
    return "" if _blank(value) else value.strip()


def _row(tranche: str, record: dict[str, str]) -> RegisterRow:
    """Parse a nonblank tranche and NUL-free CSV text, with optional columns.

    A missing local amount leaves only the published USD figure, regardless
    of the currency column that described the local amount.
    """
    if not isinstance(tranche, str) or _blank(tranche) or "\x00" in tranche:
        raise ValueError("expected a nonblank tranche name")
    if not isinstance(record, dict):
        raise TypeError("expected a CSV record")
    if any(
        not isinstance(cell, str) or "\x00" in cell
        for pair in record.items()
        for cell in pair
    ):
        raise ValueError("expected text column names and CSV cells")
    usd = _float(record.get("SANCTIONED_CAPEX_USD_MM", ""))
    local = _float(record.get("CAPEX_LOCAL", ""))
    currency = _text(record, "CURRENCY") or None
    if local is None and usd is not None:
        # Tranche or row records the figure in USD only.
        local, currency = usd, "USD"
    return RegisterRow(
        tranche=tranche,
        project=_text(record, "PROJECT"),
        operator=_text(record, "OPERATOR"),
        region=_text(record, "REGION"),
        country=_text(record, "COUNTRY"),
        fid_year=_int(record.get("FID_YEAR", "")),
        first_oil_year=_int(record.get("FIRST_OIL_YEAR", "")),
        capex_announced=local,
        currency=currency if local is not None else None,
        money_year=_int(record.get("CAPEX_STATEMENT_YEAR", "")),
        capex_usd_mm=usd,
        capex_scope=_text(record, "CAPEX_SCOPE"),
        capex_basis=_text(record, "CAPEX_BASIS"),
        development_type=_text(record, "DEVELOPMENT_TYPE"),
        host_type=_text(record, "HOST_TYPE"),
        riser_type=_text(record, "RISER_TYPE"),
        partners=_text(record, "PARTNERS"),
        source_title=_text(record, "SOURCE_TITLE"),
        # Stripping a bare URL could hide whitespace at the end of its host.
        source_url=record.get("SOURCE_URL") or "",
        page_reference=_text(record, "PAGE_REFERENCE"),
        quoted_text=_text(record, "QUOTED_TEXT"),
        accessed_date=_text(record, "ACCESSED_DATE"),
        confidence=_text(record, "CONFIDENCE").lower(),
        source_priority=_text(record, "SOURCE_PRIORITY"),
        scope_is_offshore_only=_bool(record.get("SCOPE_IS_OFFSHORE_ONLY")),
        notes=_text(record, "NOTES"),
        quantities={
            attr: _float(record.get(column, ""))
            for column, attr in QUANTITY_COLUMNS.items()
        },
    )


def check_row(row: RegisterRow, record: dict[str, str]) -> list[str]:
    """Check a parsed RegisterRow and its original CSV record.

    Citations require an HTTP(S) URL without whitespace or credentials
    and a calendar date written as YYYY-MM-DD. Return all violations.
    """
    if not isinstance(row, RegisterRow) or not isinstance(record, dict):
        raise TypeError("expected a RegisterRow and its CSV record")
    problems: list[str] = []
    if not row.project:
        problems.append("PROJECT is blank")
    if row.confidence not in CONFIDENCE_LEVELS:
        problems.append(f"CONFIDENCE {row.confidence!r} not in high/medium/low")
    url = row.source_url
    try:
        valid_url = isinstance(url, str) and validate_url(url).startswith(
            ("https://", "http://")
        )
    except ValueError:
        valid_url = False
    if not valid_url:
        problems.append(
            "SOURCE_URL must be an http(s) URL with a hostname and no whitespace or credentials"
        )
    try:
        valid_date = (
            date.fromisoformat(row.accessed_date).isoformat() == row.accessed_date
        )
    except (TypeError, ValueError):
        valid_date = False
    if not valid_date:
        problems.append("ACCESSED_DATE must be a calendar date in YYYY-MM-DD format")
    if not row.page_reference:
        problems.append("PAGE_REFERENCE is blank")
    low, high = FID_YEAR_RANGE
    if row.fid_year is not None and not low <= row.fid_year <= high:
        problems.append(f"FID_YEAR {row.fid_year} outside {low}-{high}")
    if not _blank(record.get("CAPEX_LOCAL")) and _blank(record.get("CURRENCY")):
        problems.append("CAPEX_LOCAL without CURRENCY")
    if row.has_capex:
        for label, value in (
            ("QUOTED_TEXT", row.quoted_text),
            ("CAPEX_STATEMENT_YEAR", row.money_year),
            ("CAPEX_SCOPE", row.capex_scope),
            ("CAPEX_BASIS", row.capex_basis),
        ):
            if value in (None, ""):
                problems.append(f"CAPEX given without {label}")
    for column, attr in QUANTITY_COLUMNS.items():
        value = row.quantities[attr]
        if value is not None and value < 0:
            problems.append(f"{column} is negative")
    return problems


def read_tranche(path: Path, tranche: str) -> list[RegisterRow]:
    """Read one tranche file; raise :class:`RegisterError` listing every problem."""
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        columns = list(reader.fieldnames or [])
        records = list(reader)
    problems: list[str] = []
    missing = [c for c in REQUIRED_COLUMNS if c not in columns]
    if missing:
        problems.append(f"missing columns: {missing}")
    unknown = [c for c in columns if c not in REQUIRED_COLUMNS + OPTIONAL_COLUMNS]
    if unknown:
        problems.append(f"unknown columns: {unknown}")
    rows: list[RegisterRow] = []
    seen: set[str] = set()
    if not missing:
        for number, record in enumerate(records, start=2):
            try:
                row = _row(tranche, record)
            except ValueError as exc:
                problems.append(f"line {number}: {exc}")
                continue
            for problem in check_row(row, record):
                problems.append(f"line {number} ({row.project}): {problem}")
            if row.project in seen:
                problems.append(f"line {number}: duplicate PROJECT {row.project!r}")
            seen.add(row.project)
            rows.append(row)
    if problems:
        raise RegisterError(f"{path}:\n  " + "\n  ".join(problems))
    return rows


def load_register(
    root: Path | str = ".", tranches: Iterable[str] | None = None
) -> list[RegisterRow]:
    """Load the named tranches (all four by default) from ``root``."""
    names = list(tranches) if tranches is not None else list(TRANCHES)
    rows: list[RegisterRow] = []
    for name in names:
        if name not in TRANCHES:
            raise KeyError(
                f"unknown tranche {name!r}; expected one of {sorted(TRANCHES)}"
            )
        rows.extend(read_tranche(Path(root) / STAGING_DIR / TRANCHES[name], name))
    return rows


def summarize(rows: Iterable[RegisterRow]) -> dict[str, dict[str, int]]:
    """Per-tranche counts: rows, rows with CAPEX, and second-source checks."""
    out: dict[str, dict[str, int]] = {}
    for row in rows:
        entry = out.setdefault(
            row.tranche,
            {"rows": 0, "with_capex": 0, "with_fid_year": 0, "second_source": 0},
        )
        entry["rows"] += 1
        entry["with_capex"] += row.has_capex
        entry["with_fid_year"] += row.fid_year is not None
        entry["second_source"] += row.has_second_source
    return out


def largest(
    rows: Iterable[RegisterRow], tranche: str, n: int = 10
) -> list[RegisterRow]:
    """The ``n`` largest USD CAPEX rows in a tranche (USD-stated figures only)."""
    priced = [r for r in rows if r.tranche == tranche and r.capex_usd_mm is not None]
    return sorted(priced, key=lambda r: r.capex_usd_mm or 0.0, reverse=True)[:n]


if __name__ == "__main__":  # pragma: no cover
    import json
    import sys

    print(
        json.dumps(
            summarize(load_register(sys.argv[1] if len(sys.argv) > 1 else ".")),
            indent=2,
        )
    )
