"""
ABOUTME: Loader and validator for the Megaprojects reference-class tables.
ABOUTME: LNG export terminals, large data center campuses and other large energy
ABOUTME: and industry projects, each with a sources table.

Layout under ``data/modules/cost/curated/``:

* ``megaprojects_lng_export_terminals.csv`` and ``..._sources.csv``
* ``megaprojects_data_center_campuses.csv`` and ``..._sources.csv``
* ``megaprojects_energy_industry_projects.csv`` and ``..._sources.csv``

Source rows identify the public figures. Notes flag assumed scope matches.
Blanks include unknown or incomparable values. Derived columns (cost per tpa, cost
per MW, cost growth, schedule slip) are computed here, written into the CSV
for convenience, and recomputed by the tests.

Run ``python -m worldenergydata.cost.megaprojects`` to validate, or
``--write`` to recompute the derived columns in place after editing a CSV.
"""

from __future__ import annotations

import argparse
import csv
import math
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

__all__ = [
    "DATA_CENTERS",
    "ENERGY_INDUSTRY",
    "LNG",
    "TableSpec",
    "derive_data_center",
    "derive_energy_industry",
    "derive_lng",
    "figure_1_point",
    "load_data_center_campuses",
    "load_energy_industry_projects",
    "load_lng_export_terminals",
    "load_sources",
    "slip_months",
    "validate",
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
    "ACCESS_RESULT",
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
        "CONCEPT",
        "FID_DATE",
        "FID_YEAR",
        "TARGET_FID_DATE",
        "STARTUP_EXPECTED",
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
        "FINANCING_COSTS",
        "STATUS",
        "REPORTED_ON_BUDGET",
        "FIGURE_1_ORDER",
        "FIGURE_1_LATEST",
        "FIGURE_1_CAPACITY_MIN_MTPA",
        "FIGURE_1_CAPACITY_MAX_MTPA",
        "FIGURE_1_FID_MIN_USD_MM",
        "FIGURE_1_FID_MAX_USD_MM",
        "FIGURE_1_LATEST_MIN_USD_MM",
        "FIGURE_1_LATEST_MAX_USD_MM",
        "FIGURE_1_BASIS",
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
        "RECORD_TYPE",
        "OWNER",
        "OPERATOR",
        "STARTUP_EXPECTED",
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
        "BUILDER",
        "STAGE_EVIDENCE",
        "CAPEX_INCLUDES_IT",
        "LATITUDE",
        "LONGITUDE",
        "LOCATION_PRECISION",
        "COORD_SOURCE",
        "VERIFIED",
        "CAPEX_COVERS_CAPACITY",
    ),
    derived_columns=("IT_MW", "COST_PER_MW_MM"),
)

ENERGY_INDUSTRY = TableSpec(
    name="energy_industry_projects",
    csv="megaprojects_energy_industry_projects.csv",
    sources_csv="megaprojects_energy_industry_projects_sources.csv",
    key="MEGAPROJECT_ID",
    input_columns=(
        "MEGAPROJECT_ID",
        "MEGAPROJECT",
        "KIND",
        "COUNTRY",
        "OWNER",
        "SIZE",
        "SIZE_UNIT",
        "APPROVAL_DATE",
        "APPROVAL_YEAR",
        "APPROVAL_EVENT",
        "STARTUP_PLANNED",
        "STARTUP_ACTUAL",
        "STARTUP_EXPECTED",
        "ANNOUNCED_COST_MM",
        "ANNOUNCED_COST_CURRENCY",
        "ANNOUNCED_COST_MONEY_YEAR",
        "ANNOUNCED_COST_IS_ESTIMATE",
        "LATEST_COST_MM",
        "LATEST_COST_CURRENCY",
        "LATEST_COST_MONEY_YEAR",
        "LATEST_COST_IS_ESTIMATE",
        "LATEST_COST_DATE",
        "LATEST_COST_IS_FINAL",
        "COST_SCOPE",
        "COST_SCOPE_CLASS",
        "FINANCING_COSTS",
        "STATUS",
        "NOTES",
    ),
    derived_columns=(
        "COST_PER_UNIT",
        "COST_PER_UNIT_CURRENCY",
        "COST_PER_UNIT_BASIS",
        "COST_GROWTH_PCT",
        "COST_GROWTH_BASIS",
        "SCHEDULE_SLIP_MONTHS",
        "SLIP_PRECISION",
    ),
)

SPECS = (LNG, DATA_CENTERS, ENERGY_INDUSTRY)

# Size units for the energy and industry table. Cost per unit is in whole units
# of the cost currency per one unit of size (e.g. USD per MW, USD per bbl/d).
SIZE_UNITS = {
    "MW": "electrical capacity (generation, transmission or electrolysis input)",
    "bbl/d": "crude or feed throughput, barrels per day",
    "ktpa": "product capacity, thousand tonnes per year",
    "MtCO2/yr": "carbon dioxide capture or injection capacity, million tonnes per year",
}

ENUMS = {
    "DEVELOPMENT_TYPE": {"greenfield", "brownfield"},
    "COST_SCOPE_CLASS": {
        "epc_only",
        "liquefaction_plant",
        "integrated_upstream",
        "unknown",
    },
    "LNG_STATUS": {
        "operating",
        "partially_operating",
        "under_construction",
        "suspended",
        "sanctioned",
        "pre_fid",
    },
    "CAPACITY_BASIS": {"IT", "facility", "generation", "unspecified"},
    # Data centers have no formal FID. pre_fid: announced or proposed with no
    # binding owner commitment. sanctioned: binding commitment (financing,
    # signed lease, contractor award or definitive owner decision) before
    # reported construction. STAGE_EVIDENCE records the event for each row.
    "DC_STATUS": {
        "pre_fid",
        "sanctioned",
        "under_construction",
        "partially_operating",
        "operating",
        "paused",
        "cancelled",
    },
    "KIND": {
        "refinery_petrochemical",
        "nuclear_power",
        "hydro_power",
        "offshore_wind",
        "hv_power_link",
        "carbon_storage",
        "hydrogen_ammonia",
    },
    # A cost always covers the whole project or the whole construction scope,
    # never one partner's share, and never a loan or financing package.
    "EI_SCOPE_CLASS": {"whole_project", "construction_only"},
    "FINANCING_COSTS": {"included", "excluded", "not_stated"},
    "EI_STATUS": {
        "operating",
        "partially_operating",
        "under_construction",
        "suspended",
        "cancelled",
    },
    "BOOL": {"true", "false"},
    "LOCATION_PRECISION": {"site", "town", "county", "region"},
}

PERIOD = re.compile(r"^(\d{4})(?:-(\d{2}))?$", re.ASCII)
DAY = re.compile(r"^\d{4}-\d{2}(?:-\d{2})?$")
PUBLISHED = re.compile(r"^\d{4}(?:-\d{2}(?:-\d{2})?)?$")
CURRENCY = re.compile(r"^[A-Z]{3}$")
SCOPE_SEPARATORS = re.compile(r"[-\s]+")
SCOPE_PLACEHOLDERS = {"nan", "none", "null", "n/a", "true", "false"}
# A cost net of a partner's stake, or one party's portion, describes only part
# of the project. Check the entire scope, regardless of who pays.
PARTNER_SHARE = re.compile(r"\b(?:shares?|stakes?|portions?|contributions?)\b", re.I)
# Any percentage other than 100 marks a fraction of the project.
PERCENT = re.compile(r"(?<!\d)(\d+(?:\.\d+)?)\s*(?:%|per ?cent|pct\b)", re.I)
# Require the total and its treatment of financing in the same clause.
# Strip just that component so a separate funding amount still fails.
PROJECT_TOTAL = (
    r"\b(?:(?:whole|total) (?:project|plant)|project total|FID estimate"
    r"|(?:total|project|plant|capital|gross) costs?),? "
)
EXCLUDED_CLAUSE = re.compile(
    rf"(?:{PROJECT_TOTAL}|^cost )"
    r"(?:excluding|excludes?|exclusive of|net of|without) (?:the )?"
    r"(?:(?:federal )?loan guarantees?|(?:project )?financ(?:e|ing) packages?)\b",
    re.I,
)
AFUDC = r"(?:AFUDC|allowance for funds used during construction(?: \(AFUDC\))?)"
# Only financing items determine the flag. A grant or reserve can be in
# the same total without establishing how interest was treated.
FINANCING = (
    rf"(?:{AFUDC}|IDC|financing(?: costs?)?"
    r"|(?:construction |capitali[sz]ed |interim )?interest(?: during construction)?"
    r"(?: and other financing costs?)?)"
)
COMPONENT = (
    rf"(?:(?:an?|the) )?(?:{FINANCING}|(?:federal )?grants?|debt service reserves?)"
)
TOTAL_CLAUSE = re.compile(
    rf"{PROJECT_TOTAL}(?:(includes?|including)|excludes?|excluding) "
    rf"({COMPONENT}(?: and {COMPONENT})*)(?=$|[,.;]| and )",
    re.I,
)
LOAN_OR_PACKAGE = re.compile(
    rf"\b(?:loans?|credit facilit(?:y|ies)|debt|equity|interests?|IDC|{AFUDC}"
    r"|grants?|financ(?:e|ing)|proxy for cost)\b",
    re.I,
)
MENTIONS_FINANCING = re.compile(rf"financ|\b(?:interest|IDC|{AFUDC})\b", re.I)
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


def figure_1_point(row: dict[str, str]) -> dict[str, str]:
    """Resolve the selected historical USD comparison, including scope ranges."""
    order = row["FIGURE_1_ORDER"]
    if (
        not order.isdigit()
        or order.startswith("0")
        or not row["FID_YEAR"]
        or not row["FIGURE_1_BASIS"]
    ):
        raise ValueError("figure requires order, FID year and basis")

    def bounds(metric, unit, fallback):
        lo = row[f"FIGURE_1_{metric}_MIN_{unit}"]
        hi = row[f"FIGURE_1_{metric}_MAX_{unit}"]
        if not lo and not hi:
            lo = hi = fallback
        if not lo or not hi or not 0 < float(lo) <= float(hi) < math.inf:
            raise ValueError(f"invalid figure {metric} range")
        return float(lo), float(hi)

    small, large = bounds("CAPACITY", "MTPA", row["CAPACITY_MTPA"])
    result = {
        c: row[c]
        for c in (
            "LNG_PROJECT_ID",
            "LNG_PROJECT",
            "COUNTRY",
            "FID_YEAR",
            "CONCEPT",
            "FIGURE_1_BASIS",
        )
    }
    if row["FIGURE_1_LATEST"] not in ENUMS["BOOL"]:
        raise ValueError("invalid FIGURE_1_LATEST")
    for label, field in (("FID", "ANNOUNCED"), ("LATEST", "LATEST")):
        low = high = ""
        if label == "FID" or row["FIGURE_1_LATEST"] == "true":
            usd = row[field + "_COST_CURRENCY"] == "USD"
            minimum, maximum = bounds(
                label, "USD_MM", row[field + "_COST_MM"] if usd else ""
            )
            low, high = _fmt(minimum / large, 0), _fmt(maximum / small, 0)
        elif row["FIGURE_1_LATEST_MIN_USD_MM"] or row["FIGURE_1_LATEST_MAX_USD_MM"]:
            raise ValueError("latest range without latest marker")
        result[label + "_MIN_USD_PER_TPA"] = low
        result[label + "_MAX_USD_PER_TPA"] = high
    return result


def derive_data_center(row: dict[str, str]) -> dict[str, str]:
    """Cost per MW in millions of the capex currency, on the stated capacity basis.

    CSV strings only. Capex and MW must be blank or positive decimals (1 to
    20000 for MW). Basis and coverage may be omitted or blank. Otherwise use
    a CAPACITY_BASIS value and a lowercase boolean with both amounts present.
    No value when ``CAPEX_COVERS_CAPACITY`` is ``false``: the capex is for a
    different or unstated capacity than the one recorded.
    """
    if not isinstance(row, dict):
        raise TypeError("expected a campus CSV row")
    for column, value in row.items():
        if not isinstance(value, str):
            raise TypeError(f"{column} must be CSV text")
    for column in ("ANNOUNCED_CAPEX_MM", "PLANNED_CAPACITY_MW"):
        value = row[column]
        if value and not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value):
            raise ValueError(f"{column} must be a decimal or blank")
    capex = _num(row["ANNOUNCED_CAPEX_MM"])
    mw = _num(row["PLANNED_CAPACITY_MW"])
    if capex is not None and not 0 < capex < math.inf:
        raise ValueError("ANNOUNCED_CAPEX_MM must be positive and finite")
    if mw is not None and not 1 <= mw <= 20000:
        raise ValueError("PLANNED_CAPACITY_MW must be 1 to 20000")
    basis = row.get("CAPACITY_BASIS", "")
    flag = row.get("CAPEX_COVERS_CAPACITY", "")
    if basis and (basis not in ENUMS["CAPACITY_BASIS"] or mw is None):
        raise ValueError("bad CAPACITY_BASIS or missing capacity")
    if flag and (flag not in ENUMS["BOOL"] or capex is None or mw is None):
        raise ValueError(
            "CAPEX_COVERS_CAPACITY must be true, false or blank, "
            "with a capex and a capacity"
        )
    per_mw = capex / mw if capex is not None and mw and flag != "false" else None
    return {
        "IT_MW": row["PLANNED_CAPACITY_MW"] if basis == "IT" else "",
        "COST_PER_MW_MM": _fmt(per_mw, 2),
    }


def derive_energy_industry(row: dict[str, str]) -> dict[str, str]:
    """Cost per unit of size, cost growth and schedule slip for the third table.

    Cost per unit uses the latest (or final) cost when public, else the cost at
    approval, in whole units of that currency per one ``SIZE_UNIT``. Growth
    compares latest with approval cost only in the same currency; it is
    ``final_vs_approval`` once the final cost is published and ``provisional``
    otherwise.
    """
    size = _num(row["SIZE"])
    latest = _num(row["LATEST_COST_MM"])
    announced = _num(row["ANNOUNCED_COST_MM"])
    if latest is not None:
        cost, currency, basis = latest, row["LATEST_COST_CURRENCY"], "latest"
    elif announced is not None:
        cost, currency, basis = announced, row["ANNOUNCED_COST_CURRENCY"], "announced"
    else:
        cost, currency, basis = None, "", ""
    per_unit = cost * 1e6 / size if cost is not None and size else None
    if per_unit is None:
        currency, basis = "", ""
    growth, growth_basis = None, ""
    if (
        latest is not None
        and announced
        and row["LATEST_COST_CURRENCY"] == row["ANNOUNCED_COST_CURRENCY"]
    ):
        growth = (latest / announced - 1) * 100
        growth_basis = (
            "final_vs_approval"
            if row["LATEST_COST_IS_FINAL"] == "true"
            else "provisional"
        )
    slip, precision = slip_months(row["STARTUP_PLANNED"], row["STARTUP_ACTUAL"])
    return {
        "COST_PER_UNIT": _fmt(per_unit, 0),
        "COST_PER_UNIT_CURRENCY": currency,
        "COST_PER_UNIT_BASIS": basis,
        "COST_GROWTH_PCT": _fmt(growth, 1),
        "COST_GROWTH_BASIS": growth_basis,
        "SCHEDULE_SLIP_MONTHS": "" if slip is None else str(slip),
        "SLIP_PRECISION": precision,
    }


DERIVE = {
    LNG.name: derive_lng,
    DATA_CENTERS.name: derive_data_center,
    ENERGY_INDUSTRY.name: derive_energy_industry,
}


# ---------------------------------------------------------------------------
# IO
# ---------------------------------------------------------------------------


def _read(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        if any(None in row or None in row.values() for row in rows):
            raise ValueError(f"{path}: incorrect field count")
        return list(reader.fieldnames or []), rows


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


def load_energy_industry_projects(root: Path | None = None) -> list[dict[str, str]]:
    return load_table(ENERGY_INDUSTRY, root)


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def _check_date(value: str) -> None:
    """Check a partial ISO date without increasing the stored precision."""
    if not PUBLISHED.fullmatch(value):
        raise ValueError(value)
    date.fromisoformat(value + {4: "-01-01", 7: "-01", 10: ""}[len(value)])


def _after_today(value: str) -> bool:
    """True when a partial ISO date lies after today at its own precision."""
    return bool(value) and value > date.today().isoformat()[: len(value)]


def _check_cost(errors, rid, row, amount, currency, year, estimate):
    """Check a CSV amount and its currency, four-digit year and estimate flag."""
    if row[amount]:
        try:
            value = float(row[amount])
        except ValueError:
            value = math.nan
        if "_" in row[amount] or not math.isfinite(value) or value <= 0:
            errors.append(f"{rid}: {amount} must be positive")
        if not CURRENCY.match(row[currency]):
            errors.append(f"{rid}: {currency} must be an ISO code")
        if not (
            re.fullmatch(r"[0-9]{4}", row[year])
            and 2000 <= int(row[year]) <= date.today().year
        ):
            errors.append(f"{rid}: {year} must be a reporting year since 2000")
        if row[estimate] not in ENUMS["BOOL"]:
            errors.append(f"{rid}: {estimate} must be true or false")
    elif row[currency] or row[year] or row[estimate]:
        errors.append(f"{rid}: {amount} blank but its currency, year or flag is set")


def _row_errors(spec: TableSpec, row: dict[str, str]) -> list[str]:
    """Validate a complete CSV input row of strings for one of the three tables."""
    if not any(spec is table for table in SPECS):
        raise ValueError("unknown megaproject table")
    if not isinstance(row, dict):
        raise TypeError("expected a megaproject CSV row")
    missing = [c for c in spec.input_columns if c not in row]
    if missing:
        return [f"{spec.csv}: missing input column {c}" for c in missing]
    rid = row[spec.key]
    errors: list[str] = []
    for column, value in row.items():
        if not isinstance(column, str) or not isinstance(value, str):
            raise TypeError(f"{column} must be CSV text")
        if value != value.strip():
            errors.append(f"{rid}: {column} has surrounding whitespace")
        if any(ch in value for ch in FORBIDDEN_TEXT):
            errors.append(f"{rid}: {column} contains an em or en dash")
    name = {LNG.name: "LNG_PROJECT", DATA_CENTERS.name: "CAMPUS"}.get(
        spec.name, "MEGAPROJECT"
    )
    if not rid.strip():
        return errors + [f"{spec.key} required"]
    for column in ("COUNTRY", name):
        if not row[column]:
            errors.append(f"{rid}: {column} required")
    dates = {
        LNG.name: ("FID_DATE", "TARGET_FID_DATE"),
        DATA_CENTERS.name: ("ANNOUNCEMENT_DATE", "STATUS_AS_OF"),
    }.get(spec.name, ("APPROVAL_DATE", "LATEST_COST_DATE"))
    for column in (*dates, "STARTUP_EXPECTED"):
        if row[column]:
            try:
                _check_date(row[column])
            except ValueError:
                errors.append(f"{rid}: invalid {column}")
    if spec is ENERGY_INDUSTRY:
        _energy_industry_errors(errors, rid, row)
    elif spec is LNG:
        if row["CONCEPT"] not in {"onshore", "nearshore", "floating", ""}:
            errors.append(f"{rid}: bad CONCEPT")
        if row["FID_DATE"] > date.today().isoformat():
            errors.append(f"{rid}: actual FID_DATE is in the future")
        if row["FID_DATE"][:4] != row["FID_YEAR"]:
            errors.append(f"{rid}: FID_DATE disagrees with FID_YEAR")
        pre = row["STATUS"] == "pre_fid"
        if pre != bool(row["TARGET_FID_DATE"]) or (pre and row["FID_DATE"]):
            errors.append(f"{rid}: pre_fid requires only TARGET_FID_DATE")
        if row["STATUS"] == "sanctioned" and not row["FID_DATE"]:
            errors.append(f"{rid}: sanctioned requires FID_DATE")
        decision = row["FID_DATE"] or row["TARGET_FID_DATE"]
        for field in ("STARTUP_EXPECTED", "STARTUP_PLANNED", "STARTUP_ACTUAL"):
            start = row[field]
            precision = min(len(start), len(decision))
            if start[:precision] < decision[:precision]:
                errors.append(f"{rid}: {field} before FID")
        if row["FIGURE_1_ORDER"]:
            try:
                figure_1_point(row)
            except ValueError as exc:
                errors.append(f"{rid}: {exc}")
        elif any(v for k, v in row.items() if k.startswith("FIGURE_1_")):
            errors.append(f"{rid}: figure inputs without FIGURE_1_ORDER")
        if (
            row["DEVELOPMENT_TYPE"]
            and row["DEVELOPMENT_TYPE"] not in ENUMS["DEVELOPMENT_TYPE"]
        ):
            errors.append(f"{rid}: bad DEVELOPMENT_TYPE")
        if row["COST_SCOPE_CLASS"] not in ENUMS["COST_SCOPE_CLASS"]:
            errors.append(f"{rid}: bad COST_SCOPE_CLASS")
        _lng_financing_errors(errors, rid, row)
        if row["STATUS"] not in ENUMS["LNG_STATUS"]:
            errors.append(f"{rid}: bad STATUS")
        if row["REPORTED_ON_BUDGET"]:
            if row["REPORTED_ON_BUDGET"] not in ENUMS["BOOL"]:
                errors.append(f"{rid}: REPORTED_ON_BUDGET must be true, false or blank")
            if (
                row["STATUS"] != "operating"
                or not row["ANNOUNCED_COST_MM"]
                or row["LATEST_COST_MM"]
            ):
                errors.append(
                    f"{rid}: REPORTED_ON_BUDGET requires an operating project "
                    "with an announced cost and no numeric latest cost"
                )
        # Blank is allowed (not public); a value must be in range.
        cap = _num(row["CAPACITY_MTPA"])
        if cap is not None and not 0 < cap <= 40:
            errors.append(f"{rid}: CAPACITY_MTPA must be in (0, 40]")
        if row["TRAINS"] and not (
            row["TRAINS"].isdigit() and 1 <= int(row["TRAINS"]) <= 100
        ):
            errors.append(f"{rid}: TRAINS must be an integer 1 to 100")
        if row["FID_YEAR"] and not (
            row["FID_YEAR"].isdigit()
            and 2005 <= int(row["FID_YEAR"]) <= date.today().year
        ):
            errors.append(
                f"{rid}: FID_YEAR must be 2005 or later through the current year"
            )
        for column in ("STARTUP_PLANNED", "STARTUP_ACTUAL"):
            if row[column]:
                try:
                    _period(row[column])
                except ValueError as exc:
                    errors.append(f"{rid}: {column} {exc}")

        if _after_today(row["STARTUP_ACTUAL"]):
            errors.append(f"{rid}: STARTUP_ACTUAL is in the future")
        if row["STARTUP_ACTUAL"] and row["STATUS"] in {
            "under_construction",
            "sanctioned",
            "pre_fid",
        }:
            errors.append(f"{rid}: STARTUP_ACTUAL incompatible with STATUS")
    else:
        if row["RECORD_TYPE"] not in {"campus", "programme"}:
            errors.append(f"{rid}: invalid RECORD_TYPE")
        if row["STATUS"] not in ENUMS["DC_STATUS"]:
            errors.append(f"{rid}: bad STATUS")
        if row["PLANNED_CAPACITY_MW"] and not row["CAPACITY_BASIS"]:
            errors.append(f"{rid}: capacity set without CAPACITY_BASIS")
        _check_cost(
            errors,
            rid,
            row,
            "ANNOUNCED_CAPEX_MM",
            "CAPEX_CURRENCY",
            "CAPEX_MONEY_YEAR",
            "CAPEX_IS_ESTIMATE",
        )
        for column in ("ANNOUNCEMENT_DATE", "STATUS_AS_OF"):
            if (row[column] or column == "STATUS_AS_OF") and not DAY.match(row[column]):
                errors.append(f"{rid}: {column} must be YYYY-MM or YYYY-MM-DD")
        if row["ANNOUNCEMENT_DATE"] and row["ANNOUNCEMENT_DATE"][:4] < "2020":
            errors.append(f"{rid}: ANNOUNCEMENT_DATE before 2020")
        if row["VERIFIED"] not in ENUMS["BOOL"]:
            errors.append(
                f"{rid}: VERIFIED must be true (every figure has an opened source) or false"
            )
        if not row["STAGE_EVIDENCE"]:
            errors.append(f"{rid}: STAGE_EVIDENCE required")
        if row["CAPEX_INCLUDES_IT"] and (
            row["CAPEX_INCLUDES_IT"] not in ENUMS["BOOL"]
            or not row["ANNOUNCED_CAPEX_MM"]
        ):
            errors.append(
                f"{rid}: CAPEX_INCLUDES_IT must be true, false or blank, with a capex"
            )
        lat, lon = _num(row["LATITUDE"]), _num(row["LONGITUDE"])
        if (lat is None) != (lon is None):
            errors.append(f"{rid}: LATITUDE and LONGITUDE go together")
        if lat is not None and lon is not None:
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                errors.append(f"{rid}: coordinates out of range")
            if row["LOCATION_PRECISION"] not in ENUMS["LOCATION_PRECISION"]:
                errors.append(f"{rid}: bad LOCATION_PRECISION")
            if not row["COORD_SOURCE"]:
                errors.append(f"{rid}: COORD_SOURCE required with coordinates")
            if row["RECORD_TYPE"] != "campus":
                errors.append(f"{rid}: a programme has no single location")
        elif lat is None and (row["LOCATION_PRECISION"] or row["COORD_SOURCE"]):
            errors.append(f"{rid}: coordinate fields without coordinates")
    # Invalid dates and amounts cannot be safely recomputed.
    if errors:
        return errors
    try:
        derived = DERIVE[spec.name](row)
    except ValueError as exc:
        errors.append(f"{rid}: {exc}")
        return errors
    for column, value in derived.items():
        if row.get(column, "") != value:
            errors.append(
                f"{rid}: {column} is {row.get(column)!r}, recomputed {value!r}"
            )
    return errors


def _lng_financing_errors(errors: list[str], rid: str, row: dict[str, str]) -> None:
    """Check LNG costs and scope for a matching ID and a row of CSV strings.

    Pass a list of error strings. Each cost is blank with empty metadata or
    positive with currency, reporting year and estimate flag. A cost requires
    a descriptive scope and a financing flag consistent with any explicit
    financing clause. Use empty strings for blanks.
    """
    if not isinstance(errors, list) or not all(isinstance(e, str) for e in errors):
        raise TypeError("expected a list of error strings")
    if (
        not isinstance(rid, str)
        or not isinstance(row, dict)
        or not all(isinstance(k, str) and isinstance(v, str) for k, v in row.items())
    ):
        raise TypeError("expected a text project ID and an LNG CSV row of strings")
    if not rid.strip() or rid != row[LNG.key]:
        raise ValueError("expected a nonempty project ID matching the row")
    for prefix in ("ANNOUNCED", "LATEST"):
        _check_cost(
            errors,
            rid,
            row,
            f"{prefix}_COST_MM",
            f"{prefix}_COST_CURRENCY",
            f"{prefix}_COST_MONEY_YEAR",
            f"{prefix}_COST_IS_ESTIMATE",
        )
    has_cost = bool(row["ANNOUNCED_COST_MM"] or row["LATEST_COST_MM"])
    scope = SCOPE_SEPARATORS.sub(" ", row["COST_SCOPE"]).strip()
    if (has_cost or row["COST_SCOPE"]) and (
        scope.casefold() in SCOPE_PLACEHOLDERS or not any(c.isalpha() for c in scope)
    ):
        errors.append(f"{rid}: COST_SCOPE must describe the project cost")
    if LOAN_OR_PACKAGE.search(TOTAL_CLAUSE.sub("", scope)):
        errors.append(
            f"{rid}: COST_SCOPE describes a loan or financing package, interest "
            "or another funding amount. Record it in NOTES"
        )
    if not has_cost:
        if row["FINANCING_COSTS"]:
            errors.append(f"{rid}: FINANCING_COSTS set without a cost")
        return
    flag = row["FINANCING_COSTS"]
    if flag not in ENUMS["FINANCING_COSTS"]:
        errors.append(
            f"{rid}: FINANCING_COSTS must be included, excluded or not_stated"
        )
    elif flag == "not_stated" and MENTIONS_FINANCING.search(scope):
        errors.append(f"{rid}: COST_SCOPE requires an explicit FINANCING_COSTS flag")
    else:
        for includes, items in TOTAL_CLAUSE.findall(scope):
            expected = "included" if includes else "excluded"
            if flag != expected and MENTIONS_FINANCING.search(items):
                errors.append(f"{rid}: FINANCING_COSTS disagrees with COST_SCOPE")


def _energy_industry_errors(errors: list[str], rid: str, row: dict[str, str]) -> None:
    """Append errors for a matching text project ID and complete energy CSV row.

    Supply a list of messages and a dictionary of CSV strings. Optional blanks
    are empty strings. COST_SCOPE must describe the whole project or construction
    across all owners. A stated financing flag must match the total. Use
    not_stated for uncertain or differing bases across the two observations.
    """
    if not isinstance(errors, list) or not all(isinstance(e, str) for e in errors):
        raise TypeError("expected a list of error strings")
    if (
        not isinstance(rid, str)
        or not isinstance(row, dict)
        or not all(isinstance(k, str) and isinstance(v, str) for k, v in row.items())
    ):
        raise TypeError("expected a text project ID and an energy CSV row of strings")
    if not rid.strip() or rid != row[ENERGY_INDUSTRY.key]:
        raise ValueError("expected a nonempty project ID matching the row")
    required = (
        "KIND",
        "OWNER",
        "SIZE",
        "SIZE_UNIT",
        "APPROVAL_DATE",
        "APPROVAL_YEAR",
        "APPROVAL_EVENT",
        "ANNOUNCED_COST_MM",
        "LATEST_COST_MM",
        "LATEST_COST_DATE",
        "LATEST_COST_IS_FINAL",
        "COST_SCOPE",
        "COST_SCOPE_CLASS",
        "FINANCING_COSTS",
    )
    for column in required:
        if not row[column]:
            errors.append(f"{rid}: {column} required")
    if row["KIND"] and row["KIND"] not in ENUMS["KIND"]:
        errors.append(f"{rid}: bad KIND")
    if row["SIZE_UNIT"] and row["SIZE_UNIT"] not in SIZE_UNITS:
        errors.append(f"{rid}: bad SIZE_UNIT")
    if row["SIZE"]:
        try:
            size = float(row["SIZE"])
        except ValueError:
            size = math.nan
        if "_" in row["SIZE"] or not (math.isfinite(size) and size > 0):
            errors.append(f"{rid}: SIZE must be positive")
    if (
        row["COST_SCOPE_CLASS"]
        and row["COST_SCOPE_CLASS"] not in ENUMS["EI_SCOPE_CLASS"]
    ):
        errors.append(
            f"{rid}: bad COST_SCOPE_CLASS (whole project or construction only)"
        )
    scope = SCOPE_SEPARATORS.sub(" ", row["COST_SCOPE"].replace("’", "'")).strip()
    if scope.casefold() in SCOPE_PLACEHOLDERS or not any(c.isalpha() for c in scope):
        errors.append(f"{rid}: COST_SCOPE must describe the project cost")
    fraction = any(float(p) != 100 for p in PERCENT.findall(scope))
    if (
        fraction
        or PARTNER_SHARE.search(scope)
        or LOAN_OR_PACKAGE.search(TOTAL_CLAUSE.sub("", EXCLUDED_CLAUSE.sub("", scope)))
    ):
        errors.append(
            f"{rid}: COST_SCOPE must cover the project. Move a partner share or a loan "
            "or other financing amount to NOTES"
        )
    flag = row["FINANCING_COSTS"]
    if flag and flag not in ENUMS["FINANCING_COSTS"]:
        errors.append(f"{rid}: bad FINANCING_COSTS")
    elif flag != "not_stated":
        for includes, items in TOTAL_CLAUSE.findall(scope):
            expected = "included" if includes else "excluded"
            if flag != expected and MENTIONS_FINANCING.search(items):
                errors.append(f"{rid}: FINANCING_COSTS disagrees with COST_SCOPE")
    if row["STATUS"] not in ENUMS["EI_STATUS"]:
        errors.append(f"{rid}: bad STATUS")
    if not (
        row["APPROVAL_YEAR"].isdigit()
        and 2000 <= int(row["APPROVAL_YEAR"]) <= date.today().year
    ):
        errors.append(f"{rid}: APPROVAL_YEAR must be 2000 through the current year")
    if row["APPROVAL_DATE"][:4] != row["APPROVAL_YEAR"]:
        errors.append(f"{rid}: APPROVAL_DATE disagrees with APPROVAL_YEAR")
    if row["APPROVAL_DATE"] > date.today().isoformat():
        errors.append(f"{rid}: APPROVAL_DATE is in the future")
    if not (row["STARTUP_ACTUAL"] or row["STARTUP_EXPECTED"]):
        errors.append(
            f"{rid}: a start year is required (STARTUP_ACTUAL or STARTUP_EXPECTED)"
        )
    for column in ("STARTUP_PLANNED", "STARTUP_ACTUAL"):
        if row[column]:
            try:
                _period(row[column])
            except ValueError as exc:
                errors.append(f"{rid}: {column} {exc}")
    for field in ("STARTUP_EXPECTED", "STARTUP_PLANNED", "STARTUP_ACTUAL"):
        precision = min(len(row[field]), len(row["APPROVAL_DATE"]))
        if row[field][:precision] < row["APPROVAL_DATE"][:precision]:
            errors.append(f"{rid}: {field} before approval")
    if row["STARTUP_ACTUAL"] and row["STATUS"] not in {
        "operating",
        "partially_operating",
    }:
        errors.append(f"{rid}: STARTUP_ACTUAL incompatible with STATUS")
    if row["LATEST_COST_IS_FINAL"]:
        if row["LATEST_COST_IS_FINAL"] not in ENUMS["BOOL"]:
            errors.append(f"{rid}: LATEST_COST_IS_FINAL must be true or false")
        elif row["LATEST_COST_IS_FINAL"] == "true" and row["STATUS"] != "operating":
            errors.append(f"{rid}: a final cost requires an operating project")
    precision = min(len(row["LATEST_COST_DATE"]), len(row["APPROVAL_DATE"]))
    if (
        row["LATEST_COST_DATE"][:precision] < row["APPROVAL_DATE"][:precision]
        or row["LATEST_COST_DATE"][:4] < row["APPROVAL_YEAR"]
    ):
        errors.append(f"{rid}: LATEST_COST_DATE before approval")
    for column in ("LATEST_COST_DATE", "STARTUP_ACTUAL"):
        if _after_today(row[column]):
            errors.append(f"{rid}: {column} is in the future")
    for prefix in ("ANNOUNCED", "LATEST"):
        _check_cost(
            errors,
            rid,
            row,
            f"{prefix}_COST_MM",
            f"{prefix}_COST_CURRENCY",
            f"{prefix}_COST_MONEY_YEAR",
            f"{prefix}_COST_IS_ESTIMATE",
        )


def _source_errors(
    spec: TableSpec, ids: set[str], sources: list[dict[str, str]]
) -> list[str]:
    errors = []
    allowed = set(spec.input_columns)
    for n, src in enumerate(sources, start=2):
        where = f"{spec.sources_csv} line {n}"
        if src[spec.key] not in ids:
            errors.append(f"{where}: unknown {spec.key} {src[spec.key]!r}")
        if not src["URL"].startswith(("https://", "http://")):
            errors.append(f"{where}: URL must be http(s)")
        if src["ACCESS_RESULT"] not in {"opened", "unavailable"}:
            errors.append(f"{where}: invalid ACCESS_RESULT")
        if not src["PUBLISHER"]:
            errors.append(f"{where}: PUBLISHER blank")
        if src["PUBLISHED_DATE"]:
            try:
                _check_date(src["PUBLISHED_DATE"])
            except ValueError:
                errors.append(
                    f"{where}: PUBLISHED_DATE must be YYYY, YYYY-MM or YYYY-MM-DD"
                )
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


def validate(
    spec: TableSpec, rows: list[dict[str, str]], sources: list[dict[str, str]]
) -> None:
    """Validate lists of CSV text dictionaries for one of the three table specs.

    All input and source columns must be present. Use empty strings for blanks.
    Check types before indexing, hashing IDs or parsing dates and numbers.
    """
    if not any(spec is known for known in SPECS):
        raise ValueError("unknown megaproject table")
    for records, columns, filename in (
        (rows, spec.input_columns, spec.csv),
        (sources, (spec.key,) + SOURCE_COLUMNS, spec.sources_csv),
    ):
        if not isinstance(records, list):
            raise ValueError(f"{filename}: expected a list of rows")
        for n, record in enumerate(records, start=2):
            if not isinstance(record, dict):
                raise ValueError(f"{filename} line {n}: expected a CSV row")
            missing = set(columns) - record.keys()
            if missing:
                raise ValueError(f"{filename} line {n}: missing {sorted(missing)}")
            for column, value in record.items():
                if not isinstance(column, str) or not isinstance(value, str):
                    raise ValueError(f"{filename} line {n}: {column!r} must be text")
    errors: list[str] = []
    ids = [row[spec.key] for row in rows]
    if len(ids) != len(set(ids)):
        errors.append(f"duplicate {spec.key}")
    for row in rows:
        errors.extend(_row_errors(spec, row))
    if spec is LNG:
        orders = [r["FIGURE_1_ORDER"] for r in rows if r["FIGURE_1_ORDER"]]
        if len(orders) != len(set(orders)):
            errors.append("duplicate FIGURE_1_ORDER")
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
    header, rows = _read(path)
    if tuple(header) != spec.columns:
        raise ValueError(f"{spec.csv}: header does not match schema")
    for row in rows:
        row.update(DERIVE[spec.name](row))
    validate(spec, rows, load_sources(spec, root))
    _write(path, spec.columns, rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument(
        "--root", type=Path, help="repository root (default: resolved data root)"
    )
    parser.add_argument(
        "--write", action="store_true", help="recompute derived columns in place"
    )
    args = parser.parse_args(argv)
    for spec in SPECS:
        if args.write:
            rewrite_derived(spec, args.root)
        rows = load_table(spec, args.root)
        print(f"{spec.csv}: {len(rows)} rows valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
