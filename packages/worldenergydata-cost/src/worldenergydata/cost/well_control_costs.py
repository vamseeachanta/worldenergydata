"""Published costs of offshore blowouts and losses of well control.

Data: ``data/modules/hse/well_control_costs/`` (README.md there is the note).
Each cost keeps the amount, currency and money year as published. The 2026
US dollar value is derived here, never stored: a non-USD amount is first
turned into USD at the Federal Reserve G.5A annual average rate for its money
year (``fx_rates.csv``), then escalated with
:meth:`worldenergydata.cost.escalation.CostEscalator.factor` using
``public_only=True`` (the BLS machinery/drilling PPI blend). That index is a
capital-cost index; using it for fines or claims is a method assumption.

Run ``python -m worldenergydata.cost.well_control_costs`` for the counts, or
``--table events|costs`` for a CSV on standard output.
"""

from __future__ import annotations

import argparse
import csv
import math
import re
import sys
from dataclasses import dataclass, fields
from datetime import date
from decimal import Decimal
from io import TextIOWrapper
from pathlib import Path
from types import EllipsisType
from typing import Sequence

TARGET_YEAR = 2026
COVERS = {
    "well_control",
    "clean_up",
    "claims",
    "fines",
    "lost_facility",
    "total",
    "other",
}
STATUSES = {"estimate", "provision", "final"}
SCALES = {"unit": 1.0, "thousand": 1e3, "million": 1e6, "billion": 1e9}
AMOUNT_BASES = {"total", "per_day"}
SOURCE_TYPES = {
    "annual_report",
    "sec_filing",
    "exchange_filing",
    "company_release",
    "court",
    "regulator",
    "investigation",
    "official_statistics",
    "trade_press",
}
FACT_UNITS = {
    "water_depth": {"ft", "m"},
    "days_to_control": {"days", "hours", "months"},
    "fire_duration": {"hours"},
    "oil_spilled": {"bbl", "m3", "tonnes", "gal", "bbl/day", "tonnes/day"},
    "condensate_expelled": {"bbl"},
    "deaths": {""},
    "activity": {""},
    "wellhead": {""},
    "facility_lost": {""},
    "control_date": {""},
}
ACTIVITIES = {"drilling", "completion", "workover", "production", "other"}
LINK_PATTERNS = (
    re.compile(r"^bsee_incinv:\d{4}-\d{2}-\d{2}\|[A-Z]{2} A?\d+\|[ G]?\d{5}$"),
    re.compile(r"^safety_alert:[0-9a-f]{12}$"),
    re.compile(r"^equipment_case:[a-z0-9-]+$"),
    re.compile(r"^hse_offshore:[a-z0-9-]+$"),
)
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# One plain decimal: refuses NaN, inf, blanks, signs, exponents and ranges.
_DECIMAL = re.compile(r"^\d+(\.\d+)?$")


def data_dir(project_root: Path | None = None) -> Path:
    """Folder holding the five CSV files and the note."""
    if project_root is not None:
        return project_root / "data" / "modules" / "hse" / "well_control_costs"
    from worldenergydata.common.data_resolver import get_module_data

    return get_module_data("hse") / "well_control_costs"


@dataclass(frozen=True)
class Event:
    event_id: str
    name: str
    date: str
    country: str
    area: str
    in_scope: str
    scope_note: str
    repo_links: str


@dataclass(frozen=True)
class Fact:
    event_id: str
    field: str
    value: str
    unit: str
    value_basis: str
    note: str
    source_id: str
    quote: str


@dataclass(frozen=True)
class Cost:
    cost_id: str
    event_id: str
    amount: str
    scale: str
    currency: str
    money_year: str
    amount_basis: str
    covers: str
    status: str
    party: str
    description: str
    overlaps_with: str
    source_id: str
    quote: str


@dataclass(frozen=True)
class Source:
    source_id: str
    url: str
    publisher: str
    title: str
    published_date: str
    accessed_date: str
    source_type: str
    quoted_official_source: str


@dataclass(frozen=True)
class FxRate:
    currency: str
    year: str
    rate: str
    quote_direction: str
    source_id: str

    def usd_per_unit(self) -> float:
        value = float(self.rate)
        return value if self.quote_direction == "usd_per_currency" else 1.0 / value


@dataclass(frozen=True)
class Dataset:
    events: tuple[Event, ...]
    facts: tuple[Fact, ...]
    costs: tuple[Cost, ...]
    sources: tuple[Source, ...]
    fx_rates: tuple[FxRate, ...]


EVENT_COLUMNS = tuple(f.name for f in fields(Event)) + (
    "water_depth",
    "activity",
    "wellhead",
    "deaths",
    "oil_spilled",
    "condensate_expelled",
    "facility_lost",
    "facility_lost_notes",
    "fire_duration",
    "control_dates",
    "control_notes",
    "days_to_control",
    "costs",
    "final_costs",
)
COST_COLUMNS = tuple(f.name for f in fields(Cost)) + (
    "fx_rate_usd_per_unit",
    "escalation_factor",
    "usd_2026_mm",
    "index_used",
    "usd_2026_note",
)


def _read(path: Path, cls):
    """Read a UTF-8 CSV Path with the exact header and width of its record type."""
    if not isinstance(path, Path):
        raise TypeError("path must be a Path")
    if not isinstance(cls, type) or cls not in (Event, Fact, Cost, Source, FxRate):
        raise TypeError("cls must be a well control record type")
    names = [f.name for f in fields(cls)]
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.reader(fh, strict=True)
        records = []
        try:
            header = next(reader, None)
            if header != names:
                raise ValueError(f"{path.name} line 1: columns {header} != {names}")
            for row in reader:
                if not row:
                    continue
                if len(row) != len(names):
                    raise ValueError(
                        f"{path.name} line {reader.line_num}: expected {len(names)} "
                        f"fields, got {len(row)}"
                    )
                records.append(cls(*(value.strip() for value in row)))
        except csv.Error as exc:
            raise ValueError(f"{path.name} line {reader.line_num}: {exc}") from exc
        return tuple(records)


def load(folder: Path | EllipsisType = ...) -> Dataset:
    """Check CSV structure in a folder Path or the default data directory.

    Use :func:`validate` to check field values and links between tables.
    """
    if folder is ...:
        folder = data_dir()
    if not isinstance(folder, Path):
        raise TypeError("folder must be a Path")
    return Dataset(
        events=_read(folder / "events.csv", Event),
        facts=_read(folder / "facts.csv", Fact),
        costs=_read(folder / "costs.csv", Cost),
        sources=_read(folder / "sources.csv", Source),
        fx_rates=_read(folder / "fx_rates.csv", FxRate),
    )


def _iso(value: str) -> bool:
    if not _DATE.match(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _quote_errors(where: str, quote: str) -> list[str]:
    errors = []
    if not quote:
        errors.append(f"{where}: quote missing")
    elif len(quote.split()) >= 15:
        errors.append(f"{where}: quote must be under 15 words")
    return errors


def validate(data: Dataset) -> list[str]:
    """Return every problem found; an empty list means the dataset is usable.

    Accepted input: a :class:`Dataset` whose five tables are tuples or lists of
    their record type with every field a ``str`` (as :func:`load` gives).
    Any other value in a field (bool, NumPy scalar, None, NaN, datetime,
    timedelta, complex) is reported. IDs must be nonempty ASCII tokens
    starting with a letter or digit, with dots, hyphens and underscores
    allowed thereafter. Null markers are invalid. Amounts and rates
    must be plain positive decimals that remain finite after scaling the
    amount or inverting a currency-per-USD rate. Depth, spill, condensate and
    control duration accept unsigned decimals or nondecreasing ranges.
    """
    if not isinstance(data, Dataset):
        raise TypeError("validate needs a Dataset (see load)")
    errors: list[str] = []
    for table, cls in (
        ("events", Event),
        ("facts", Fact),
        ("costs", Cost),
        ("sources", Source),
        ("fx_rates", FxRate),
    ):
        records = getattr(data, table)
        if not isinstance(records, (tuple, list)):
            return [f"{table}: must be a tuple or list of {cls.__name__}"]
        for i, record in enumerate(records):
            if not isinstance(record, cls):
                return [f"{table}[{i}]: must be a {cls.__name__}"]
            for field in fields(cls):
                value = getattr(record, field.name)
                if not isinstance(value, str):
                    return [f"{table}[{i}]: {field.name} must be text"]
                if field.name.endswith("_id") and (
                    not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", value)
                    or value.casefold() in {"nan", "none", "null"}
                ):
                    errors.append(f"{table}[{i}]: missing or invalid {field.name}")
    if errors:
        return errors
    for table, name in (
        ("events", "events.csv"),
        ("costs", "costs.csv"),
        ("sources", "sources.csv"),
    ):
        if not getattr(data, table):
            errors.append(f"{name} has no rows; the dataset is unusable")
    events = {e.event_id: e for e in data.events}
    sources = {s.source_id: s for s in data.sources}
    fx = {(r.currency, r.year) for r in data.fx_rates}
    for kind, ids in (
        ("event", [e.event_id for e in data.events]),
        ("cost", [c.cost_id for c in data.costs]),
        ("source", [s.source_id for s in data.sources]),
    ):
        dupes = {i for i in ids if ids.count(i) > 1}
        if dupes:
            errors.append(f"duplicate {kind} ids: {sorted(dupes)}")

    for e in data.events:
        where = f"event {e.event_id}"
        if not e.name:
            errors.append(f"{where}: name missing")
        if not _iso(e.date):
            errors.append(f"{where}: date must be YYYY-MM-DD")
        if not re.fullmatch(r"[A-Z]{2}", e.country):
            errors.append(f"{where}: country must be an ISO two-letter code")
        if e.in_scope not in {"yes", "no"}:
            errors.append(f"{where}: in_scope must be yes or no")
        if e.in_scope == "no" and not e.scope_note:
            errors.append(f"{where}: an out-of-scope event needs a scope_note")
        for link in filter(None, e.repo_links.split(";")):
            if not any(p.match(link) for p in LINK_PATTERNS):
                errors.append(f"{where}: bad repo link {link!r}")

    for i, f in enumerate(data.facts, 2):
        where = f"facts.csv line {i} ({f.event_id} {f.field})"
        if f.event_id not in events:
            errors.append(f"{where}: unknown event")
        if f.source_id not in sources:
            errors.append(f"{where}: unknown source")
        if f.field not in FACT_UNITS:
            errors.append(f"{where}: unknown field")
            continue
        if f.unit not in FACT_UNITS[f.field]:
            errors.append(f"{where}: unit {f.unit!r} not allowed")
        if f.value_basis not in {"published", "inferred"}:
            errors.append(f"{where}: value_basis must be published or inferred")
        if f.field == "deaths" and not f.value.isdigit():
            errors.append(f"{where}: deaths must be a whole number")
        if f.field in {
            "water_depth",
            "oil_spilled",
            "condensate_expelled",
            "days_to_control",
        }:
            bounds = f.value.split("-", 1)
            if not all(_DECIMAL.fullmatch(bound) for bound in bounds):
                errors.append(f"{where}: {f.field} must be a number or a range")
            elif len(bounds) == 2 and Decimal(bounds[0]) > Decimal(bounds[1]):
                errors.append(f"{where}: {f.field} range is reversed")
        if f.field == "fire_duration" and not _DECIMAL.match(f.value):
            errors.append(f"{where}: fire_duration must be a number")
        if f.field == "control_date":
            if not _iso(f.value):
                errors.append(f"{where}: control_date must be YYYY-MM-DD")
            elif (
                f.event_id in events
                and _iso(events[f.event_id].date)
                and f.value < events[f.event_id].date
            ):
                errors.append(f"{where}: control_date precedes the event date")
        if f.field == "activity" and f.value not in ACTIVITIES:
            errors.append(f"{where}: activity must be one of {sorted(ACTIVITIES)}")
        if f.field == "wellhead" and f.value not in {"surface", "subsea"}:
            errors.append(f"{where}: wellhead must be surface or subsea")
        if f.field == "facility_lost" and f.value not in {"yes", "no"}:
            errors.append(f"{where}: facility_lost must be yes or no")
        errors += _quote_errors(where, f.quote)

    costs = {c.cost_id: c for c in data.costs}
    for c in data.costs:
        where = f"cost {c.cost_id}"
        if c.event_id not in events:
            errors.append(f"{where}: unknown event")
        if c.source_id not in sources:
            errors.append(f"{where}: unknown source")
        if (
            not _DECIMAL.fullmatch(c.amount)
            or not 0 < float(c.amount) * SCALES.get(c.scale, 1.0) < math.inf
        ):
            errors.append(
                f"{where}: amount must be a positive number and finite after scaling"
            )
        if c.scale not in SCALES:
            errors.append(f"{where}: scale must be one of {sorted(SCALES)}")
        if not re.fullmatch(r"[A-Z]{3}", c.currency):
            errors.append(f"{where}: currency must be a three-letter code")
        if not re.fullmatch(r"\d{4}", c.money_year):
            errors.append(f"{where}: money_year must be a year")
        elif int(c.money_year) > TARGET_YEAR:
            errors.append(f"{where}: money_year after {TARGET_YEAR}")
        elif c.currency != "USD" and (c.currency, c.money_year) not in fx:
            errors.append(f"{where}: no exchange rate for {c.currency} {c.money_year}")
        if c.amount_basis not in AMOUNT_BASES:
            errors.append(f"{where}: amount_basis must be total or per_day")
        if c.covers not in COVERS:
            errors.append(f"{where}: covers must be one of {sorted(COVERS)}")
        if c.status not in STATUSES:
            errors.append(f"{where}: status must be one of {sorted(STATUSES)}")
        if not c.description or not c.party:
            errors.append(f"{where}: party and description are required")
        errors += _quote_errors(where, c.quote)
        if c.quote and not re.search(r"\d|million|billion", c.quote):
            errors.append(f"{where}: quote must carry the figure")
        for other in filter(None, c.overlaps_with.split(";")):
            peer = costs.get(other)
            if (
                peer is None
                or peer.event_id != c.event_id
                or c.cost_id not in peer.overlaps_with.split(";")
            ):
                errors.append(
                    f"{where}: overlap {other!r} must be a two-way link within one event"
                )

    for s in data.sources:
        where = f"source {s.source_id}"
        if not s.url.startswith("https://") and not s.url.startswith("http://"):
            errors.append(f"{where}: url must be http(s)")
        if not s.publisher or not s.title:
            errors.append(f"{where}: publisher and title are required")
        if not _iso(s.accessed_date):
            errors.append(f"{where}: accessed_date must be YYYY-MM-DD")
        if s.source_type not in SOURCE_TYPES:
            errors.append(f"{where}: source_type {s.source_type!r} not allowed")
        if s.source_type == "trade_press" and not s.quoted_official_source:
            errors.append(
                f"{where}: trade press must name the official source it quotes"
            )

    pairs = [(r.currency, r.year) for r in data.fx_rates]
    dupes = {p for p in pairs if pairs.count(p) > 1}
    if dupes:
        errors.append(f"duplicate fx currency-year pairs: {sorted(dupes)}")
    for r in data.fx_rates:
        if not re.fullmatch(r"[A-Z]{3}", r.currency) or r.currency == "USD":
            errors.append(f"fx {r.currency} {r.year}: currency must be a non-USD code")
        if not re.fullmatch(r"\d{4}", r.year):
            errors.append(f"fx {r.currency} {r.year}: year must be a year")
        if (
            not _DECIMAL.fullmatch(r.rate)
            or not 0 < float(r.rate) < math.inf
            or not math.isfinite(r.usd_per_unit())
        ):
            errors.append(
                f"fx {r.currency} {r.year}: rate must be a finite positive number"
            )
        if r.source_id not in sources:
            errors.append(f"fx {r.currency} {r.year}: unknown source")
        if r.quote_direction not in {"usd_per_currency", "currency_per_usd"}:
            errors.append(f"fx {r.currency} {r.year}: bad quote_direction")
    return errors


def _escalator(root: Path | None):
    from worldenergydata.cost.escalation import CostEscalator
    from worldenergydata.cost.timeseries.dataset import read_timeseries_csv

    if root is None:
        from worldenergydata.common.data_resolver import get_module_data

        curated = get_module_data("cost") / "curated"
    else:
        curated = root / "data" / "modules" / "cost" / "curated"
    return CostEscalator(read_timeseries_csv(curated / "cost_component_timeseries.csv"))


def _checked(data: Dataset) -> None:
    errors = validate(data)
    if errors:
        raise ValueError("invalid dataset: " + "; ".join(errors[:5]))


def cost_table(data: Dataset, root: Path | EllipsisType = ...) -> list[dict[str, str]]:
    """One row per published cost, with the derived 2026 USD value (USD million).

    ``data`` must pass :func:`validate`. Supply a project root Path or omit
    it to use the data resolver. A money year gets a 2026 value only within
    index coverage (1998 to 2026). The result must be finite and positive.
    """
    _checked(data)
    if root is not ... and not isinstance(root, Path):
        raise TypeError("root must be a Path")
    escalator = _escalator(None if root is ... else root)
    fx = {(r.currency, r.year): r for r in data.fx_rates}
    out = []
    for c in data.costs:
        row = {f.name: getattr(c, f.name) for f in fields(Cost)}
        nominal = float(c.amount) * SCALES[c.scale]
        rate = (
            1.0
            if c.currency == "USD"
            else fx[(c.currency, c.money_year)].usd_per_unit()
        )
        row["fx_rate_usd_per_unit"] = "1" if c.currency == "USD" else f"{rate:.10g}"
        notes = []
        try:
            esc = escalator.factor(int(c.money_year), TARGET_YEAR, public_only=True)
            if any(step.get("method") == "extrapolated" for step in esc.trace):
                raise ValueError("extrapolated index point")
        except ValueError:
            row.update(escalation_factor="", usd_2026_mm="")
            notes.append(
                f"money year {c.money_year} outside the held index coverage; no 2026 value"
            )
        else:
            converted = nominal * rate * esc.factor / 1e6
            if not 0 < converted < math.inf:
                raise ValueError(f"cost {c.cost_id}: 2026 USD value out of range")
            row["escalation_factor"] = f"{esc.factor:.6f}"
            row["usd_2026_mm"] = f"{converted:.6g}"
            row["index_used"] = esc.index_used
            notes.append(
                "method assumption: capital-cost PPI blend applied to a "
                f"{c.covers} cost; {esc.note}"
            )
        if c.amount_basis == "per_day":
            notes.append("rate per day, not a total; do not add to totals")
        if c.overlaps_with:
            notes.append(
                "counts the same money as " + c.overlaps_with.replace(";", ", ")
            )
        row.setdefault("index_used", "")
        row["usd_2026_note"] = "; ".join(notes)
        out.append({k: row[k] for k in COST_COLUMNS})
    return out


def _days_between(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def event_table(data: Dataset) -> list[dict[str, str]]:
    """One row per event: identity, published facts, and the count of costs.

    Accepts a :class:`Dataset` that passes :func:`validate`. Facility loss
    notes identify the affected unit. Spill and condensate measurements
    include their qualifiers. Published durations take precedence over
    day counts derived from the individual control dates.
    """
    _checked(data)
    facts: dict[str, dict[str, list[Fact]]] = {}
    for f in data.facts:
        facts.setdefault(f.event_id, {}).setdefault(f.field, []).append(f)
    costs: dict[str, list[Cost]] = {}
    for c in data.costs:
        costs.setdefault(c.event_id, []).append(c)

    def show(f: Fact) -> str:
        text = f"{f.value} {f.unit}".strip()
        if f.field in {"oil_spilled", "condensate_expelled"} and f.note:
            text += f" ({f.note})"
        return f"{text} (inferred)" if f.value_basis == "inferred" else text

    rows = []
    for e in data.events:
        got = facts.get(e.event_id, {})
        row = {f.name: getattr(e, f.name) for f in fields(Event)}
        for field in FACT_UNITS.keys() - {"control_date", "days_to_control"}:
            row[field] = "; ".join(dict.fromkeys(show(f) for f in got.get(field, [])))
        row["facility_lost_notes"] = "; ".join(
            f.note for f in got.get("facility_lost", []) if f.note
        )
        milestones = sorted(got.get("control_date", []), key=lambda f: f.value)
        dates = list(dict.fromkeys(f.value for f in milestones))
        row["control_dates"] = "; ".join(dates)
        row["control_notes"] = "; ".join(
            f"{f.value}: {f.note}" for f in milestones if f.note
        )
        if got.get("days_to_control"):
            row["days_to_control"] = "; ".join(show(f) for f in got["days_to_control"])
        elif dates:
            durations = []
            for d in dates:
                days = _days_between(e.date, d)
                duration = f"{days} day" if days == 1 else f"{days} days"
                durations.append(f"{duration} to {d}" if len(dates) > 1 else duration)
            row["days_to_control"] = "; ".join(durations) + " (derived from dates)"
        else:
            row["days_to_control"] = ""
        own = costs.get(e.event_id, [])
        row["costs"] = str(len(own))
        row["final_costs"] = str(sum(c.status == "final" for c in own))
        rows.append({k: row[k] for k in EVENT_COLUMNS})
    return rows


def summary(data: Dataset) -> dict:
    statuses: dict[str, int] = {}
    for c in data.costs:
        statuses[c.status] = statuses.get(c.status, 0) + 1
    return {
        "events": len(data.events),
        "events_in_scope": sum(e.in_scope == "yes" for e in data.events),
        "events_with_cost": len({c.event_id for c in data.costs}),
        "costs": len(data.costs),
        "costs_by_status": dict(sorted(statuses.items())),
        "sources": len(data.sources),
    }


def main(argv: Sequence[str] | EllipsisType = ...) -> int:
    """Accept a sequence of nonblank CLI strings or use the process arguments.

    Write redirected CSV in UTF-8. Return 1 on unreadable or malformed CSV, invalid
    records or a failed conversion.
    """
    if argv is ...:
        argv = sys.argv[1:]
    if (
        not isinstance(argv, Sequence)
        or isinstance(argv, (str, bytes))
        or not all(isinstance(arg, str) for arg in argv)
    ):
        raise TypeError("argv must be a sequence of text arguments")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", help="repository root")
    parser.add_argument("--table", choices=("events", "costs"), default=None)
    args = parser.parse_args(argv)
    if args.root is not None and (not args.root.strip() or "\x00" in args.root):
        parser.error("--root must be a nonblank path without null bytes")
    root = Path(args.root) if args.root is not None else None
    try:
        data = load(data_dir(root))
        if args.table is None:
            _checked(data)
            for key, value in summary(data).items():
                print(f"{key}: {value}")
            return 0
        if args.table == "events":
            rows = event_table(data)
        elif root is None:
            rows = cost_table(data)
        else:
            rows = cost_table(data, root)
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    columns = EVENT_COLUMNS if args.table == "events" else COST_COLUMNS
    if isinstance(sys.stdout, TextIOWrapper) and not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8", newline="")
    writer = csv.DictWriter(sys.stdout, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
