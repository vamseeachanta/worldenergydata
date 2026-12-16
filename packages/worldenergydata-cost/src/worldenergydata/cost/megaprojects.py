"""
ABOUTME: Loader and validator for the Megaprojects reference-class tables.
ABOUTME: LNG export terminals and large data center campuses, each with a sources table.

Layout under ``data/modules/cost/curated/``:

* ``megaprojects_lng_export_terminals.csv`` and ``..._sources.csv``
* ``megaprojects_data_center_campuses.csv`` and ``..._sources.csv``

Every figure is a public, cited statement. Blank means not public or not
found; nothing is filled by assumption. Derived columns (cost per tpa, cost
per MW, cost growth, schedule slip) are computed here, written into the CSV
for convenience, and recomputed by the tests.

Run ``python -m worldenergydata.cost.megaprojects`` to validate, or
``--write`` to recompute the derived columns in place after editing a CSV.
"""

from __future__ import annotations

import argparse
import csv
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

__all__ = [
    "LNG",
    "DATA_CENTERS",
    "TableSpec",
    "load_lng_export_terminals",
    "load_data_center_campuses",
    "load_sources",
    "derive_lng",
    "derive_data_center",
    "validate",
    "slip_months",
]


@dataclass(frozen=True)
class TableSpec:
    name: str
    csv: str
    sources_csv: str
    key: str
    input_columns: tuple[str, ...]
    derived_columns: tuple[str, ...]

    @property
    def columns(self) -> tuple[str, ...]:
        return self.input_columns + self.derived_columns


SOURCE_COLUMNS = (
    "URL",
    "PUBLISHER",
    "PUBLISHED_DATE",
    "ACCESSED_DATE",
    "SUPPORTS",
    "QUOTE",
)

LNG = TableSpec(
    name="lng_export_terminals",
    csv="megaprojects_lng_export_terminals.csv",
    sources_csv="megaprojects_lng_export_terminals_sources.csv",
    key="LNG_PROJECT_ID",
    input_columns=(
        "LNG_PROJECT_ID",
        "LNG_PROJECT",
        "COUNTRY",
        "OPERATOR",
        "CAPACITY_MTPA",
        "TRAINS",
        "DEVELOPMENT_TYPE",
        "FID_YEAR",
        "STARTUP_PLANNED",
        "STARTUP_ACTUAL",
        "ANNOUNCED_COST_MM",
        "ANNOUNCED_COST_CURRENCY",
        "ANNOUNCED_COST_MONEY_YEAR",
        "ANNOUNCED_COST_IS_ESTIMATE",
        "LATEST_COST_MM",
        "LATEST_COST_CURRENCY",
        "LATEST_COST_MONEY_YEAR",
        "LATEST_COST_IS_ESTIMATE",
        "COST_SCOPE",
        "COST_SCOPE_CLASS",
        "STATUS",
        "REPORTED_ON_BUDGET",
        "NOTES",
    ),
    derived_columns=(
        "COST_PER_TPA",
        "COST_PER_TPA_CURRENCY",
        "COST_PER_TPA_BASIS",
        "COST_GROWTH_PCT",
        "COST_GROWTH_BASIS",
        "SCHEDULE_SLIP_MONTHS",
        "SLIP_PRECISION",
    ),
)

DATA_CENTERS = TableSpec(
    name="data_center_campuses",
    csv="megaprojects_data_center_campuses.csv",
    sources_csv="megaprojects_data_center_campuses_sources.csv",
    key="CAMPUS_ID",
    input_columns=(
        "CAMPUS_ID",
        "CAMPUS",
        "OWNER",
        "LOCATION",
        "STATE_OR_REGION",
        "COUNTRY",
        "PLANNED_CAPACITY_MW",
        "CAPACITY_BASIS",
        "ANNOUNCED_CAPEX_MM",
        "CAPEX_CURRENCY",
        "CAPEX_MONEY_YEAR",
        "CAPEX_IS_ESTIMATE",
        "CAPEX_SCOPE",
        "POWER_SOURCE_NOTES",
        "ANNOUNCEMENT_DATE",
        "STATUS",
        "STATUS_AS_OF",
        "NOTES",
    ),
    derived_columns=("COST_PER_MW_MM",),
)

ENUMS = {
    "DEVELOPMENT_TYPE": {"greenfield", "brownfield"},
    "COST_SCOPE_CLASS": {"epc_only", "liquefaction_plant", "integrated_upstream", "unknown"},
    "LNG_STATUS": {
        "operating",
        "partially_operating",
        "under_construction",
        "suspended",
    },
    "CAPACITY_BASIS": {"IT", "facility", "unspecified"},
    "DC_STATUS": {
        "announced",
        "under_construction",
        "partially_operating",
        "operating",
        "paused",
        "cancelled",
    },
    "BOOL": {"true", "false"},
}

PERIOD = re.compile(r"^(\d{4})(?:-(\d{2}))?$")
DAY = re.compile(r"^\d{4}-\d{2}(?:-\d{2})?$")
PUBLISHED = re.compile(r"^\d{4}(?:-\d{2}(?:-\d{2})?)?$")
CURRENCY = re.compile(r"^[A-Z]{3}$")
# Text rules for the article series: no em or en dashes.
FORBIDDEN_TEXT = ("\u2014", "\u2013")


def curated_dir(project_root: Path | None = None) -> Path:
    if project_root is not None:
        return project_root / "data" / "modules" / "cost" / "curated"
    from worldenergydata.common.data_resolver import get_module_data

    return get_module_data("cost") / "curated"


# ---------------------------------------------------------------------------
# Derivations
# ---------------------------------------------------------------------------


def _num(value: str) -> float | None:
    return float(value) if value.strip() else None


def _fmt(value: float | None, places: int) -> str:
    if value is None:
        return ""
    return f"{value:.{places}f}"


def _period(value: str) -> tuple[int, int | None]:
    match = PERIOD.match(value)
    if not match:
        raise ValueError(f"expected YYYY or YYYY-MM, got {value!r}")
    month = int(match.group(2)) if match.group(2) else None
    if month is not None and not 1 <= month <= 12:
        raise ValueError(f"bad month in {value!r}")
    return int(match.group(1)), month


def slip_months(planned: str, actual: str) -> tuple[int | None, str]:
    """Months from planned to actual start-up, and the precision used.

    Both at month precision: exact month difference, precision ``month``.
    Either at year precision: 12 times the year difference, precision ``year``.
    Either blank: no value.
    """
    if not planned.strip() or not actual.strip():
        return None, ""
    (py, pm), (ay, am) = _period(planned), _period(actual)
    if pm is not None and am is not None:
        return (ay - py) * 12 + (am - pm), "month"
    return (ay - py) * 12, "year"


def derive_lng(row: dict[str, str]) -> dict[str, str]:
    """Derived LNG columns. Cost basis is the latest cost when public, else announced."""
    capacity = _num(row["CAPACITY_MTPA"])
    latest = _num(row["LATEST_COST_MM"])
    announced = _num(row["ANNOUNCED_COST_MM"])
    if latest is not None:
        cost, currency, basis = latest, row["LATEST_COST_CURRENCY"], "latest"
    elif announced is not None:
        cost, currency, basis = announced, row["ANNOUNCED_COST_CURRENCY"], "announced"
    else:
        cost, currency, basis = None, "", ""
    per_tpa = None
    if cost is not None and capacity:
        # cost in millions / capacity in million tonnes = currency per tonne per annum
        per_tpa = cost / capacity
    else:
        currency, basis = "", ""

    growth, growth_basis = None, ""
    if (
        latest is not None
        and announced
        and row["LATEST_COST_CURRENCY"] == row["ANNOUNCED_COST_CURRENCY"]
    ):
        growth = (latest / announced - 1) * 100
        growth_basis = "latest_vs_announced"
    elif announced and latest is None and row.get("REPORTED_ON_BUDGET") == "true":
        # A reported outcome establishes zero overrun without inventing a final cost.
        growth, growth_basis = 0.0, "reported_on_budget"

    if row["STATUS"] != "operating":
        growth_basis = "provisional"

    slip, precision = slip_months(row["STARTUP_PLANNED"], row["STARTUP_ACTUAL"])
    return {
        "COST_PER_TPA": _fmt(per_tpa, 0),
        "COST_PER_TPA_CURRENCY": currency,
        "COST_PER_TPA_BASIS": basis,
        "COST_GROWTH_PCT": _fmt(growth, 1),
        "COST_GROWTH_BASIS": growth_basis,
        "SCHEDULE_SLIP_MONTHS": "" if slip is None else str(slip),
        "SLIP_PRECISION": precision,
    }


def derive_data_center(row: dict[str, str]) -> dict[str, str]:
    """Cost per MW in millions of the capex currency, on the stated capacity basis."""
    capex = _num(row["ANNOUNCED_CAPEX_MM"])
    mw = _num(row["PLANNED_CAPACITY_MW"])
    per_mw = capex / mw if capex is not None and mw else None
    return {"COST_PER_MW_MM": _fmt(per_mw, 2)}


DERIVE = {LNG.name: derive_lng, DATA_CENTERS.name: derive_data_center}


# ---------------------------------------------------------------------------
# IO
# ---------------------------------------------------------------------------


def _read(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def _write(path: Path, columns: tuple[str, ...], rows: list[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({c: row.get(c, "") for c in columns})


def load_table(spec: TableSpec, root: Path | None = None) -> list[dict[str, str]]:
    """Rows as string dicts, validated against the schema and the sources table."""
    directory = curated_dir(root)
    header, rows = _read(directory / spec.csv)
    if tuple(header) != spec.columns:
        raise ValueError(f"{spec.csv}: header does not match schema")
    validate(spec, rows, load_sources(spec, root))
    return rows


def load_sources(spec: TableSpec, root: Path | None = None) -> list[dict[str, str]]:
    header, rows = _read(curated_dir(root) / spec.sources_csv)
    if tuple(header) != (spec.key,) + SOURCE_COLUMNS:
        raise ValueError(f"{spec.sources_csv}: header does not match schema")
    return rows


def load_lng_export_terminals(root: Path | None = None) -> list[dict[str, str]]:
    return load_table(LNG, root)


def load_data_center_campuses(root: Path | None = None) -> list[dict[str, str]]:
    return load_table(DATA_CENTERS, root)


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def _check_cost(errors, rid, row, amount, currency, year, estimate):
    if row[amount]:
        if float(row[amount]) <= 0:
            errors.append(f"{rid}: {amount} must be positive")
        if not CURRENCY.match(row[currency]):
            errors.append(f"{rid}: {currency} must be an ISO code")
        if row[year] and not (row[year].isdigit() and 2000 <= int(row[year]) <= 2030):
            errors.append(f"{rid}: {year} must be blank or a year 2000 to 2030")
        if row[estimate] not in ENUMS["BOOL"]:
            errors.append(f"{rid}: {estimate} must be true or false")
    elif row[currency] or row[year] or row[estimate]:
        errors.append(f"{rid}: {amount} blank but its currency, year or flag is set")


def _row_errors(spec: TableSpec, row: dict[str, str]) -> list[str]:
    rid = row[spec.key]
    errors: list[str] = []
    for column, value in row.items():
        if value != value.strip():
            errors.append(f"{rid}: {column} has surrounding whitespace")
        if any(ch in value for ch in FORBIDDEN_TEXT):
            errors.append(f"{rid}: {column} contains an em or en dash")
    if spec is LNG:
        if row["DEVELOPMENT_TYPE"] not in ENUMS["DEVELOPMENT_TYPE"]:
            errors.append(f"{rid}: bad DEVELOPMENT_TYPE")
        if row["COST_SCOPE_CLASS"] not in ENUMS["COST_SCOPE_CLASS"]:
            errors.append(f"{rid}: bad COST_SCOPE_CLASS")
        if row["STATUS"] not in ENUMS["LNG_STATUS"]:
            errors.append(f"{rid}: bad STATUS")
        if row["REPORTED_ON_BUDGET"]:
            if row["REPORTED_ON_BUDGET"] not in ENUMS["BOOL"]:
                errors.append(f"{rid}: REPORTED_ON_BUDGET must be true, false or blank")
            if row["STATUS"] != "operating" or not row["ANNOUNCED_COST_MM"] or row["LATEST_COST_MM"]:
                errors.append(
                    f"{rid}: REPORTED_ON_BUDGET requires an operating project "
                    "with an announced cost and no numeric latest cost"
                )
        # Blank is allowed (not public); a value must be in range.
        cap = _num(row["CAPACITY_MTPA"])
        if cap is not None and not 0 < cap <= 40:
            errors.append(f"{rid}: CAPACITY_MTPA must be in (0, 40]")
        if row["TRAINS"] and not (row["TRAINS"].isdigit() and 1 <= int(row["TRAINS"]) <= 20):
            errors.append(f"{rid}: TRAINS must be an integer 1 to 20")
        if row["FID_YEAR"] and not (
            row["FID_YEAR"].isdigit() and 2005 <= int(row["FID_YEAR"]) <= 2026
        ):
            errors.append(f"{rid}: FID_YEAR must be 2005 to 2026")
        for column in ("STARTUP_PLANNED", "STARTUP_ACTUAL"):
            if row[column]:
                try:
                    year, _ = _period(row[column])
                except ValueError as exc:
                    errors.append(f"{rid}: {column} {exc}")
                    continue
                if row["FID_YEAR"].isdigit() and year < int(row["FID_YEAR"]):
                    errors.append(f"{rid}: {column} before FID")
        if row["STARTUP_ACTUAL"] and row["STATUS"] == "under_construction":
            errors.append(f"{rid}: STARTUP_ACTUAL set but STATUS under_construction")
        _check_cost(errors, rid, row, "ANNOUNCED_COST_MM", "ANNOUNCED_COST_CURRENCY",
                    "ANNOUNCED_COST_MONEY_YEAR", "ANNOUNCED_COST_IS_ESTIMATE")
        _check_cost(errors, rid, row, "LATEST_COST_MM", "LATEST_COST_CURRENCY",
                    "LATEST_COST_MONEY_YEAR", "LATEST_COST_IS_ESTIMATE")
    else:
        if row["CAPACITY_BASIS"] and row["CAPACITY_BASIS"] not in ENUMS["CAPACITY_BASIS"]:
            errors.append(f"{rid}: bad CAPACITY_BASIS")
        if row["STATUS"] not in ENUMS["DC_STATUS"]:
            errors.append(f"{rid}: bad STATUS")
        mw = _num(row["PLANNED_CAPACITY_MW"])
        if mw is not None and not 1 <= mw <= 20000:
            errors.append(f"{rid}: PLANNED_CAPACITY_MW must be 1 to 20000")
        if mw is None and row["CAPACITY_BASIS"]:
            errors.append(f"{rid}: CAPACITY_BASIS set without capacity")
        if mw is not None and not row["CAPACITY_BASIS"]:
            errors.append(f"{rid}: capacity set without CAPACITY_BASIS")
        _check_cost(errors, rid, row, "ANNOUNCED_CAPEX_MM", "CAPEX_CURRENCY",
                    "CAPEX_MONEY_YEAR", "CAPEX_IS_ESTIMATE")
        for column in ("ANNOUNCEMENT_DATE", "STATUS_AS_OF"):
            if not DAY.match(row[column]):
                errors.append(f"{rid}: {column} must be YYYY-MM or YYYY-MM-DD")
        if not row["ANNOUNCEMENT_DATE"][:4].isdigit() or int(row["ANNOUNCEMENT_DATE"][:4]) < 2020:
            errors.append(f"{rid}: ANNOUNCEMENT_DATE before 2020")
    derived = DERIVE[spec.name](row)
    for column, value in derived.items():
        if row.get(column, "") != value:
            errors.append(f"{rid}: {column} is {row.get(column)!r}, recomputed {value!r}")
    return errors


def _source_errors(spec: TableSpec, ids: set[str], sources: list[dict[str, str]]) -> list[str]:
    errors = []
    allowed = set(spec.input_columns)
    for n, src in enumerate(sources, start=2):
        where = f"{spec.sources_csv} line {n}"
        if src[spec.key] not in ids:
            errors.append(f"{where}: unknown {spec.key} {src[spec.key]!r}")
        if not src["URL"].startswith(("https://", "http://")):
            errors.append(f"{where}: URL must be http(s)")
        if not src["PUBLISHER"]:
            errors.append(f"{where}: PUBLISHER blank")
        if src["PUBLISHED_DATE"] and not PUBLISHED.match(src["PUBLISHED_DATE"]):
            errors.append(f"{where}: PUBLISHED_DATE must be YYYY, YYYY-MM or YYYY-MM-DD")
        try:
            accessed = date.fromisoformat(src["ACCESSED_DATE"])
        except ValueError:
            errors.append(f"{where}: ACCESSED_DATE must be YYYY-MM-DD")
        else:
            if accessed > date.today():
                errors.append(f"{where}: ACCESSED_DATE in the future")
        supports = [s for s in src["SUPPORTS"].split(";") if s]
        if not supports or set(supports) - allowed:
            errors.append(f"{where}: SUPPORTS must list input column names")
        if any(ch in v for v in src.values() for ch in FORBIDDEN_TEXT):
            errors.append(f"{where}: contains an em or en dash")
    return errors


def validate(spec: TableSpec, rows: list[dict[str, str]], sources: list[dict[str, str]]) -> None:
    """Raise ValueError listing every schema, unit, source or derivation problem."""
    errors: list[str] = []
    ids = [row[spec.key] for row in rows]
    if len(ids) != len(set(ids)):
        errors.append(f"duplicate {spec.key}")
    for row in rows:
        errors.extend(_row_errors(spec, row))
    cited = {src[spec.key] for src in sources}
    errors.extend(f"{rid}: no source" for rid in ids if rid not in cited)
    errors.extend(_source_errors(spec, set(ids), sources))
    if errors:
        raise ValueError(f"{spec.csv}: " + "; ".join(errors))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def rewrite_derived(spec: TableSpec, root: Path | None = None) -> None:
    path = curated_dir(root) / spec.csv
    _, rows = _read(path)
    for row in rows:
        row.update(DERIVE[spec.name](row))
    _write(path, spec.columns, rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--root", type=Path, help="repository root (default: resolved data root)")
    parser.add_argument("--write", action="store_true", help="recompute derived columns in place")
    args = parser.parse_args(argv)
    for spec in (LNG, DATA_CENTERS):
        if args.write:
            rewrite_derived(spec, args.root)
        rows = load_table(spec, args.root)
        print(f"{spec.csv}: {len(rows)} rows valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
