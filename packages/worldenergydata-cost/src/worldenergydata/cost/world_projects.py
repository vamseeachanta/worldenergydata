"""Build the world projects table: one row per investment decision (#2954, step 1).

Inputs, all read and never changed:

* the curated register ``data/modules/cost/curated/sanctioned_projects.csv``,
  read through the escalation code so its statement years and 2026 values are
  the same ones ``sanctioned_projects_2026.csv`` holds;
* the four regional staging lists, read through
  :func:`worldenergydata.cost.sanctioned_register.load_register`;
* ``data/modules/cost/curated/fx_annual_rates.csv``: Federal Reserve G.5A
  annual average exchange rates, as published.

Outputs, all generated under ``data/modules/cost/world/``
(``python -m worldenergydata.cost.world_projects``):

* ``world_projects.csv``: one row per investment decision, with a permanent id;
* ``world_project_joins.csv``: every duplicate joined, and every near match
  kept apart, with the reason;
* ``world_project_ids.csv``: the append-only id ledger, source row -> id.

Rules: phases of one field are separate projects. Two rows are one decision
only when country, name, phase and decision year all agree; an unknown year
never joins. The published cost, currency, statement year and scope are kept
as published; a US dollar value is added from the yearly rate of the cost's
statement year. A blank stays blank. Method: ``docs/modules/cost/WORLD_PROJECTS.md``.
"""

from __future__ import annotations

import argparse
import csv
import io
import re
import sys
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from worldenergydata.cost.escalation import CostEscalator, build_projects
from worldenergydata.cost.sanctioned_register import (
    QUANTITY_COLUMNS,
    STAGING_DIR,
    TRANCHES,
    RegisterRow,
    load_register,
)
from worldenergydata.cost.timeseries.dataset import read_timeseries_csv

CURATED = Path("data/modules/cost/curated")
REGISTER_CSV = CURATED / "sanctioned_projects.csv"
STATEMENT_YEARS_CSV = CURATED / "sanctioned_project_cost_years.csv"
INDICES_CSV = CURATED / "cost_component_timeseries.csv"
FX_CSV = CURATED / "fx_annual_rates.csv"
#: Generated tables live outside ``curated/`` and ``staging/``: those lanes are
#: the project sources that the project-field crosswalk inventories.
WORLD = Path("data/modules/cost/world")
PROJECTS_CSV = WORLD / "world_projects.csv"
JOINS_CSV = WORLD / "world_project_joins.csv"
IDS_CSV = WORLD / "world_project_ids.csv"
ID_PREFIX = "WP-"

#: Physical and descriptive columns, filled from a joined row only when blank.
VALUE_COLUMNS: tuple[str, ...] = (
    "FIRST_OIL_YEAR",
    "WATER_DEPTH_M",
    "RECOVERABLE_RESOURCE_MMBOE",
    "PEAK_PRODUCTION_BOEPD",
    "DEVELOPMENT_TYPE",
    "HOST_TYPE",
    "WELL_COUNT",
    "PRODUCER_WELLS",
    "INJECTOR_WELLS",
    "SUBSEA_TREES",
    "MANIFOLDS",
    "SURF_KM",
    "UMBILICAL_KM",
    "TIEBACK_KM",
    "RISER_COUNT",
    "RISER_TYPE",
    "TOPSIDES_WEIGHT_T",
)

PROJECT_COLUMNS: tuple[str, ...] = (
    "PROJECT_ID",
    "PROJECT",
    "OTHER_NAMES",
    "OPERATOR",
    "COUNTRY",
    "REGION",
    "PHASE",
    "FID_YEAR",
    *VALUE_COLUMNS,
    "COST_PUBLISHED_MM",
    "COST_CURRENCY",
    "COST_STATEMENT_YEAR",
    "COST_STATEMENT_YEAR_BASIS",
    "COST_SCOPE",
    "COST_BASIS",
    "COST_GROSS_NET",
    "COST_INCLUDES_LNG_PLANT",
    "COST_IS_OFFSHORE_ONLY",
    "COST_USD_MM_STATED",
    "COST_USD_MM",
    "COST_USD_METHOD",
    "COST_USD_NOTE",
    "FX_USD_PER_UNIT",
    "FX_SERIES",
    "FX_SOURCE_URL",
    "FX_ACCESSED_DATE",
    "COST_USD_MM_2026",
    "ESCALATION_FACTOR",
    "ESCALATION_INDEX",
    "ACTUAL_COST_USD_MM",
    "COST_SOURCE",
    "COST_SOURCE_URL",
    "SOURCE_TABLE",
    "SOURCE_PROJECT",
    "SOURCE_TITLE",
    "SOURCE_URL",
    "PAGE_REFERENCE",
    "QUOTED_TEXT",
    "ACCESSED_DATE",
    "CONFIDENCE",
    "SOURCE_PRIORITY",
    "FILLED_FROM",
    "NOTES",
)
JOIN_COLUMNS: tuple[str, ...] = (
    "PROJECT_ID",
    "DECISION",
    "KEPT",
    "OTHER",
    "OTHER_PROJECT_ID",
    "REASON",
    "KEPT_COST",
    "OTHER_COST",
    "COST_CONFLICT",
)
ID_COLUMNS: tuple[str, ...] = ("PROJECT_ID", "SOURCE_KEY")


# --- exchange rates ------------------------------------------------------------


@dataclass(frozen=True)
class FxRate:
    """One published annual average rate, in the publisher's direction."""

    currency: str
    year: int
    rate: str
    quote: str  # USD_PER_UNIT or UNITS_PER_USD, as the publisher quotes it
    series_id: str
    source_url: str
    accessed_date: str

    @property
    def usd_per_unit(self) -> float:
        value = float(self.rate)
        if value <= 0:
            raise ValueError(f"{self.currency} {self.year}: rate must be positive")
        if self.quote == "USD_PER_UNIT":
            return value
        if self.quote == "UNITS_PER_USD":
            return 1.0 / value
        raise ValueError(f"{self.currency} {self.year}: unknown quote {self.quote!r}")


@dataclass(frozen=True)
class FxRates:
    rates: dict[tuple[str, int], FxRate]

    @classmethod
    def from_csv(cls, path: Path | str) -> FxRates:
        rates: dict[tuple[str, int], FxRate] = {}
        with Path(path).open(encoding="utf-8", newline="") as handle:
            for record in csv.DictReader(handle):
                rate = FxRate(
                    currency=record["CURRENCY"],
                    year=int(record["YEAR"]),
                    rate=record["RATE"],
                    quote=record["QUOTE"],
                    series_id=record["SERIES_ID"],
                    source_url=record["SOURCE_URL"],
                    accessed_date=record["ACCESSED_DATE"],
                )
                key = (rate.currency, rate.year)
                if key in rates:
                    raise ValueError(f"duplicate FX rate {key}")
                rates[key] = rate
        return cls(rates)

    def usd_per_unit(self, currency: str, year: int | None):
        """``(usd_per_unit, FxRate)``, or None for USD or a missing year."""
        if currency == "USD" or year is None:
            return None
        rate = self.rates.get((currency, year))
        return None if rate is None else (rate.usd_per_unit, rate)


# --- sources -----------------------------------------------------------------------


@dataclass
class Source:
    """One source row, from the register or a staging list, in one shape."""

    table: str  # "register" or "staging:<tranche>"
    project: str
    operator: str = ""
    region: str = ""
    country: str = ""
    fid_year: int | None = None
    values: dict[str, str] = field(default_factory=dict)
    cost_published: str = ""
    cost_currency: str = ""
    cost_statement_year: int | None = None
    cost_statement_basis: str = ""
    cost_scope: str = ""
    cost_basis: str = ""
    cost_usd_stated: str = ""
    cost_offshore_only: str = ""
    actual_cost_usd_mm: str = ""
    source_title: str = ""
    source_url: str = ""
    page_reference: str = ""
    quoted_text: str = ""
    accessed_date: str = ""
    confidence: str = ""
    source_priority: str = ""
    notes: str = ""

    @property
    def key(self) -> str:
        return f"{self.table}:{self.project}"

    def cost_label(self) -> str:
        if not self.cost_published:
            return ""
        return f"{self.cost_published} {self.cost_currency} {self.cost_statement_year or ''}".strip()


def _fmt(value: float | int | None) -> str:
    if value is None:
        return ""
    number = float(value)
    return str(int(number)) if number.is_integer() else repr(number)


def _num_text(value: str | None) -> str:
    text = (value or "").strip()
    if not text or text.lower() == "not public":
        return ""
    try:
        return _fmt(float(text.replace(",", "")))
    except ValueError:
        return text


def _year(value: str | None) -> int | None:
    text = _num_text(value)
    return int(float(text)) if text else None


def _basis_from_note(note: str) -> str:
    if note.startswith("Explicit statement year"):
        return "stated"
    if note.startswith("Held statement year decision"):
        return "held_decision"
    if note.startswith("FID year fallback"):
        return "fid_year_fallback"
    return ""


def register_sources(root: Path) -> list[Source]:
    """The curated register, with statement years from the escalation build."""
    path = root / REGISTER_CSV
    sidecar = root / STATEMENT_YEARS_CSV
    escalated = build_projects(
        path, root / INDICES_CSV, sidecar if sidecar.exists() else None
    )
    years = {
        row["PROJECT"]: row
        for row in escalated
        if row["NOMINAL_COST_COLUMN"] == "SANCTIONED_CAPEX_USD_MM"
    }
    out: list[Source] = []
    with path.open(encoding="utf-8", newline="") as handle:
        for record in csv.DictReader(handle):
            cost = _num_text(record["SANCTIONED_CAPEX_USD_MM"])
            year_row = years[record["PROJECT"]]
            out.append(
                Source(
                    table="register",
                    project=record["PROJECT"].strip(),
                    operator=record["OPERATOR"].strip(),
                    region=record["REGION"].strip(),
                    country=record["COUNTRY"].strip(),
                    fid_year=_year(record["FID_YEAR"]),
                    values={
                        column: (
                            _num_text(record.get(column))
                            if column
                            not in {"DEVELOPMENT_TYPE", "HOST_TYPE", "RISER_TYPE"}
                            else (record.get(column) or "").strip()
                        )
                        for column in VALUE_COLUMNS
                    },
                    cost_published=cost,
                    cost_currency="USD" if cost else "",
                    cost_statement_year=(
                        _year(year_row["INDEX_BASE_YEAR"]) if cost else None
                    ),
                    cost_statement_basis=(
                        _basis_from_note(year_row["ESCALATION_NOTE"]) if cost else ""
                    ),
                    cost_scope="",
                    cost_basis=record["CAPEX_BASIS"].strip(),
                    cost_offshore_only=record["SCOPE_IS_OFFSHORE_ONLY"].strip(),
                    actual_cost_usd_mm=_num_text(record["ACTUAL_COST_USD_MM"]),
                    source_title=record["SOURCE_TITLE"].strip(),
                    source_url=record["SOURCE_URL"].strip(),
                    page_reference=record["PAGE_REFERENCE"].strip(),
                    quoted_text=record["QUOTED_TEXT"].strip(),
                    accessed_date=record["ACCESSED_DATE"].strip(),
                    confidence=record["CONFIDENCE"].strip(),
                    source_priority=record["SOURCE_PRIORITY"].strip(),
                    notes=record["NOTES"].strip(),
                )
            )
    return out


def _staging_actuals(root: Path) -> dict[tuple[str, str], str]:
    out: dict[tuple[str, str], str] = {}
    for tranche, name in TRANCHES.items():
        with (root / STAGING_DIR / name).open(encoding="utf-8-sig", newline="") as h:
            for record in csv.DictReader(h):
                out[(tranche, record["PROJECT"].strip())] = _num_text(
                    record.get("ACTUAL_COST_USD_MM")
                )
    return out


def staging_source(row: RegisterRow, actual_cost_usd_mm: str = "") -> Source:
    """One staging row from the existing loader."""
    by_attr = {attr: column for column, attr in QUANTITY_COLUMNS.items()}
    values = {column: "" for column in VALUE_COLUMNS}
    for attr, number in row.quantities.items():
        values[by_attr[attr]] = _fmt(number)
    values.update(
        FIRST_OIL_YEAR=_fmt(row.first_oil_year),
        DEVELOPMENT_TYPE=row.development_type,
        HOST_TYPE=row.host_type,
        RISER_TYPE=row.riser_type,
    )
    stated_usd = (
        _fmt(row.capex_usd_mm) if row.has_capex and row.currency != "USD" else ""
    )
    return Source(
        table=f"staging:{row.tranche}",
        project=row.project,
        operator=row.operator,
        region=row.region,
        country=row.country,
        fid_year=row.fid_year,
        values=values,
        cost_published=_fmt(row.capex_announced),
        cost_currency=row.currency or "",
        cost_statement_year=row.money_year if row.has_capex else None,
        cost_statement_basis="stated" if row.has_capex and row.money_year else "",
        cost_scope=row.capex_scope,
        cost_basis=row.capex_basis,
        cost_usd_stated=stated_usd,
        cost_offshore_only=(
            ""
            if row.scope_is_offshore_only is None
            else str(row.scope_is_offshore_only)
        ),
        actual_cost_usd_mm=actual_cost_usd_mm,
        source_title=row.source_title,
        source_url=row.source_url,
        page_reference=row.page_reference,
        quoted_text=row.quoted_text,
        accessed_date=row.accessed_date,
        confidence=row.confidence,
        source_priority=row.source_priority,
        notes=row.notes,
    )


# --- scope rules ---------------------------------------------------------------------

_GROSS = re.compile(r"\bgross\b|\b100\s*%|100 per cent", re.IGNORECASE)
_NET = re.compile(r"\bnet\b(?![- ]zero)", re.IGNORECASE)
_LNG_PLANT = re.compile(
    r"liquefaction|\bflng\b|\blng (?:plant|train|facilit|terminal)|pluto train|"
    r"\bmtpa\b|upgrad\w*\s+(?:the\s+)?\w+\s+lng\b",
    re.IGNORECASE,
)
_EXCLUDED = re.compile(r"exclud|not in scope|outside", re.IGNORECASE)


_NOT_A_BASIS = re.compile(
    r"gross(?:\s*/\s*net)?(?: basis)?(?: is)? not stated|gross\s*/\s*net|"
    r"gross\s*=\s*net|net gross-up|gross-up",
    re.IGNORECASE,
)


def _basis(text: str) -> str:
    gross, net = bool(_GROSS.search(text)), bool(_NET.search(text))
    if gross == net:
        return ""
    return "gross" if gross else "net"


def gross_or_net(text: str, basis: str = "") -> str:
    """``gross``, ``net`` or blank when the scope text does not say, or says both.

    ``text`` is the scope (the staging ``CAPEX_SCOPE`` column, which exists to
    say gross or net); ``basis`` is read only when the scope is silent.

    Phrases that deny a basis (``gross not stated``, ``gross = net``) are
    dropped first. Text outside brackets decides; bracketed asides such as a
    partner's net share decide only when the main text is silent.
    """
    for part in (text, basis):
        part = _NOT_A_BASIS.sub(" ", part)
        main = re.sub(r"\([^)]*\)", " ", part)
        if _GROSS.search(main) or _NET.search(main):
            return _basis(main)
        if _GROSS.search(part) or _NET.search(part):
            return _basis(part)
    return ""


def includes_lng_plant(text: str) -> bool:
    """True when a clause of the cost text puts an LNG plant inside the cost."""
    for clause in re.split(r"[.;|()]", text):
        if _LNG_PLANT.search(clause) and not _EXCLUDED.search(clause):
            return True
    return False


# --- names, phases and duplicates -----------------------------------------------------

_UPDATE_TAG = re.compile(
    r"\((?:cost|curated evidence) update[^)]*\)|\[update[^\]]*\]"
    r"|\s-\s*original pdo estimate",
    re.IGNORECASE,
)
_PHASE = re.compile(
    r"\b(phases?|ph|stage|step)\s*([0-9]+[a-z]?(?:\s*-\s*[0-9]+)?|[ivx]+)\b",
    re.IGNORECASE,
)
_STOPWORDS = frozenset(
    {
        "project",
        "development",
        "energy",
        "field",
        "gas",
        "programme",
        "program",
        "the",
        "full",
        "initial",
        "and",
    }
)


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.replace("ø", "o").replace("Ø", "O"))
    return text.encode("ascii", "ignore").decode().lower()


def name_key(name: str) -> tuple[frozenset[str], tuple[str, ...]]:
    """Name aliases and phase tags of a project name.

    Update tags such as ``(cost update 2024)`` are dropped; parentheses,
    brackets and ``incl. ...`` clauses are not part of the name; ``A / B``
    gives two aliases. Phase tags come from ``Phase N``, ``Stage N``, ``Step N``
    anywhere in the name, or a trailing number (``Mero 3``).
    """
    text = _fold(_UPDATE_TAG.sub(" ", name))
    phases: list[str] = []
    for word, number in _PHASE.findall(text):
        kind = word if word in {"stage", "step"} else "phase"
        phases.append(f"{kind} {re.sub(r'\s+', '', number)}")
    main = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", text)
    main = re.split(r"\bincl\b", main)[0]
    main = _PHASE.sub(" ", main)
    aliases: set[str] = set()
    for part in main.split("/"):
        tokens = [t for t in re.findall(r"[a-z0-9]+", part) if t not in _STOPWORDS]
        if len(tokens) > 1 and re.fullmatch(r"[0-9]+[a-z]?", tokens[-1]):
            phases.append(f"phase {tokens.pop()}")
        if tokens:
            aliases.add(" ".join(tokens))
    return frozenset(aliases), tuple(sorted(set(phases)))


def _related(a: frozenset[str], b: frozenset[str]) -> bool:
    return any(
        x == y or y.startswith(x + " ") or x.startswith(y + " ") for x in a for y in b
    )


def _compare(a: Source, b: Source) -> tuple[str, str] | None:
    """``("joined"|"kept_apart", reason)`` for a near pair, else None."""
    if _fold(a.country) != _fold(b.country):
        return None
    names_a, phase_a = name_key(a.project)
    names_b, phase_b = name_key(b.project)
    if not _related(names_a, names_b):
        return None
    same_name = names_a & names_b
    if phase_a != phase_b:
        return "kept_apart", (
            f"different phase ({'; '.join(phase_a) or 'none'} vs "
            f"{'; '.join(phase_b) or 'none'})"
        )
    if a.fid_year is None or b.fid_year is None:
        return (
            "kept_apart",
            "decision year unknown on one side; never joined without it",
        )
    if a.fid_year != b.fid_year:
        return "kept_apart", f"different decision year ({a.fid_year} vs {b.fid_year})"
    if not same_name:
        return "kept_apart", (
            f"different name ({' / '.join(sorted(names_a))} vs "
            f"{' / '.join(sorted(names_b))})"
        )
    marked = (
        " The other row's notes mark it as an update of this one."
        if re.search(r"update", b.project + " " + b.notes, re.IGNORECASE)
        else ""
    )
    return "joined", (
        f"same name ({sorted(same_name)[0]}), country ({a.country}), phase "
        f"({'; '.join(phase_a) or 'none'}) and decision year ({a.fid_year}).{marked}"
    )


# --- merge -----------------------------------------------------------------------------


@dataclass
class Tables:
    projects: list[dict[str, str]]
    joins: list[dict[str, str]]
    ledger: dict[str, str]


Escalate = Callable[[float, int], tuple[float, float, str]]


def _cost_fields(
    source: Source, fx: FxRates, escalate: Escalate | None
) -> dict[str, str]:
    out = {
        column: ""
        for column in PROJECT_COLUMNS
        if column.startswith(("COST_", "FX_", "ESCALATION_"))
    }
    out["COST_USD_MM_2026"] = ""
    if not source.cost_published:
        return out
    text = " | ".join(t for t in (source.cost_scope, source.cost_basis) if t)
    out.update(
        COST_PUBLISHED_MM=source.cost_published,
        COST_CURRENCY=source.cost_currency,
        COST_STATEMENT_YEAR=_fmt(source.cost_statement_year),
        COST_STATEMENT_YEAR_BASIS=source.cost_statement_basis,
        COST_SCOPE=source.cost_scope,
        COST_BASIS=source.cost_basis,
        COST_GROSS_NET=gross_or_net(source.cost_scope, source.cost_basis),
        COST_INCLUDES_LNG_PLANT=str(includes_lng_plant(source.project + " | " + text)),
        COST_IS_OFFSHORE_ONLY=source.cost_offshore_only,
        COST_USD_MM_STATED=source.cost_usd_stated,
        COST_SOURCE=source.key,
        COST_SOURCE_URL=source.source_url,
    )
    usd: float | None = None
    if source.cost_currency == "USD":
        usd = float(source.cost_published)
        out.update(COST_USD_MM=source.cost_published, COST_USD_METHOD="published_usd")
    else:
        found = fx.usd_per_unit(source.cost_currency, source.cost_statement_year)
        if found is None:
            out["COST_USD_NOTE"] = (
                f"no annual {source.cost_currency} rate for "
                f"{source.cost_statement_year or 'an unknown year'} in the FX table; "
                "USD left blank"
            )
        else:
            per_unit, rate = found
            usd = float(source.cost_published) * per_unit
            out.update(
                COST_USD_MM=repr(usd),
                COST_USD_METHOD="fx_annual_average",
                COST_USD_NOTE=(
                    f"{source.cost_published} {source.cost_currency} x "
                    f"{per_unit!r} USD per {source.cost_currency} "
                    f"({rate.year} average, published as {rate.rate} {rate.quote})"
                ),
                FX_USD_PER_UNIT=repr(per_unit),
                FX_SERIES=rate.series_id,
                FX_SOURCE_URL=rate.source_url,
                FX_ACCESSED_DATE=rate.accessed_date,
            )
    if usd is not None and escalate is not None and source.cost_statement_year:
        try:
            value, factor, index = escalate(usd, source.cost_statement_year)
        except (LookupError, ValueError) as exc:
            out["COST_USD_NOTE"] = (
                out["COST_USD_NOTE"] + f"; not escalated: {exc}"
            ).lstrip("; ")
        else:
            out.update(
                COST_USD_MM_2026=repr(value),
                ESCALATION_FACTOR=repr(factor),
                ESCALATION_INDEX=index,
            )
    return out


def _next_id(ledger: dict[str, str]) -> Callable[[], str]:
    numbers = [
        int(v[len(ID_PREFIX) :]) for v in ledger.values() if v.startswith(ID_PREFIX)
    ]
    counter = [max(numbers, default=0)]

    def take() -> str:
        counter[0] += 1
        return f"{ID_PREFIX}{counter[0]:05d}"

    return take


def merge(
    sources: Sequence[Source],
    fx: FxRates,
    ledger: dict[str, str],
    escalate: Escalate | None = None,
) -> Tables:
    """Join duplicates, assign ids, convert costs; ``sources`` order sets priority."""
    keys = [s.key for s in sources]
    if len(keys) != len(set(keys)):
        raise ValueError("source keys (table:project) must be unique")
    parent = list(range(len(sources)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    pairs: list[tuple[int, int, str, str]] = []
    for i, a in enumerate(sources):
        for j in range(i + 1, len(sources)):
            b = sources[j]
            result = _compare(a, b)
            if result is None:
                continue
            decision, reason = result
            pairs.append((i, j, decision, reason))
            if decision == "joined":
                parent[find(j)] = find(i)
    groups: dict[int, list[int]] = {}
    for i in range(len(sources)):
        groups.setdefault(find(i), []).append(i)

    ledger = dict(ledger)
    take = _next_id(ledger)
    group_id: dict[int, str] = {}
    for root in sorted(groups, key=lambda r: min(groups[r])):
        members = groups[root]
        known = {ledger[keys[m]] for m in members if keys[m] in ledger}
        if len(known) > 1:
            raise ValueError(
                f"rows {[keys[m] for m in members]} hold different ids {sorted(known)}"
            )
        pid = known.pop() if known else take()
        group_id[root] = pid
        for m in members:
            ledger[keys[m]] = pid

    projects: list[dict[str, str]] = []
    for root, members in groups.items():
        members = sorted(members)
        primary = sources[members[0]]
        others = [sources[m] for m in members[1:]]
        row = {column: "" for column in PROJECT_COLUMNS}
        row.update(
            PROJECT_ID=group_id[root],
            PROJECT=primary.project,
            OTHER_NAMES="; ".join(o.project for o in others),
            OPERATOR=primary.operator,
            COUNTRY=primary.country,
            REGION=primary.region,
            PHASE="; ".join(name_key(primary.project)[1]),
            FID_YEAR=_fmt(primary.fid_year),
            SOURCE_TABLE=primary.table,
            SOURCE_PROJECT=primary.project,
            SOURCE_TITLE=primary.source_title,
            SOURCE_URL=primary.source_url,
            PAGE_REFERENCE=primary.page_reference,
            QUOTED_TEXT=primary.quoted_text,
            ACCESSED_DATE=primary.accessed_date,
            CONFIDENCE=primary.confidence,
            SOURCE_PRIORITY=primary.source_priority,
            NOTES=primary.notes,
            ACTUAL_COST_USD_MM=primary.actual_cost_usd_mm,
        )
        filled: list[str] = []
        for column in VALUE_COLUMNS:
            row[column] = primary.values.get(column, "")
            if not row[column]:
                for other in others:
                    if other.values.get(column, ""):
                        row[column] = other.values[column]
                        filled.append(f"{column}={other.key}")
                        break
        cost_source = primary
        if not primary.cost_published:
            cost_source = next((o for o in others if o.cost_published), primary)
        row.update(_cost_fields(cost_source, fx, escalate))
        if not row["ACTUAL_COST_USD_MM"]:
            for other in others:
                if other.actual_cost_usd_mm:
                    row["ACTUAL_COST_USD_MM"] = other.actual_cost_usd_mm
                    filled.append(f"ACTUAL_COST_USD_MM={other.key}")
                    break
        if cost_source is not primary:
            filled.insert(0, f"COST={cost_source.key}")
        row["FILLED_FROM"] = "; ".join(filled)
        projects.append(row)
    projects.sort(key=lambda r: r["PROJECT_ID"])

    joins: list[dict[str, str]] = []
    for i, j, decision, reason in pairs:
        a, b = sources[i], sources[j]
        kept, other = a, b  # a comes first in source order, so it is kept
        if decision == "joined":
            conflict = (
                "yes"
                if kept.cost_published
                and other.cost_published
                and kept.cost_label() != other.cost_label()
                else (
                    "filled"
                    if other.cost_published and not kept.cost_published
                    else "no"
                )
            )
        else:
            conflict = ""
        joins.append(
            dict(
                PROJECT_ID=ledger[kept.key],
                DECISION=decision,
                KEPT=kept.key,
                OTHER=other.key,
                OTHER_PROJECT_ID=ledger[other.key],
                REASON=reason,
                KEPT_COST=kept.cost_label(),
                OTHER_COST=other.cost_label(),
                COST_CONFLICT=conflict,
            )
        )
    joins.sort(key=lambda r: (r["DECISION"] != "joined", r["PROJECT_ID"], r["OTHER"]))
    return Tables(projects=projects, joins=joins, ledger=ledger)


# --- coverage --------------------------------------------------------------------------


def coverage_markdown(projects: Sequence[dict[str, str]]) -> str:
    """Per-country counts: projects, with a cost, a volume, a depth, all three.

    A cost is a published cost in any currency. The document's coverage table
    is this text; a test keeps the two equal.
    """
    counts: dict[str, list[int]] = {}
    for row in projects:
        cost = bool(row["COST_PUBLISHED_MM"])
        volume = bool(row["RECOVERABLE_RESOURCE_MMBOE"])
        depth = bool(row["WATER_DEPTH_M"])
        entry = counts.setdefault(row["COUNTRY"], [0, 0, 0, 0, 0])
        for i, flag in enumerate(
            (True, cost, volume, depth, cost and volume and depth)
        ):
            entry[i] += flag
    lines = [
        "| Country | Projects | Cost | Volume | Depth | All three |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for country, entry in sorted(counts.items(), key=lambda kv: (-kv[1][0], kv[0])):
        lines.append(f"| {country} | " + " | ".join(map(str, entry)) + " |")
    total = [sum(entry[i] for entry in counts.values()) for i in range(5)]
    lines.append(
        f"| **All {len(counts)} countries** | "
        + " | ".join(f"**{n}**" for n in total)
        + " |"
    )
    return "\n".join(lines) + "\n"


# --- build and files -------------------------------------------------------------------


def read_ledger(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as handle:
        return {r["SOURCE_KEY"]: r["PROJECT_ID"] for r in csv.DictReader(handle)}


def build(root: Path | str = ".") -> Tables:
    root = Path(root)
    sources = register_sources(root)
    actuals = _staging_actuals(root)
    sources += [
        staging_source(row, actuals.get((row.tranche, row.project), ""))
        for row in load_register(root, TRANCHES)
    ]
    calculator = CostEscalator(read_timeseries_csv(root / INDICES_CSV))

    def escalate(usd: float, year: int) -> tuple[float, float, str]:
        result = calculator.factor(year)
        return usd * result.factor, result.factor, result.index_used

    return merge(
        sources, FxRates.from_csv(root / FX_CSV), read_ledger(root / IDS_CSV), escalate
    )


def _csv_text(rows: Iterable[dict[str, str]], columns: Sequence[str]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(columns), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def render(tables: Tables) -> dict[Path, str]:
    ledger_rows = [
        {"PROJECT_ID": pid, "SOURCE_KEY": key}
        for key, pid in sorted(tables.ledger.items(), key=lambda kv: (kv[1], kv[0]))
    ]
    return {
        PROJECTS_CSV: _csv_text(tables.projects, PROJECT_COLUMNS),
        JOINS_CSV: _csv_text(tables.joins, JOIN_COLUMNS),
        IDS_CSV: _csv_text(ledger_rows, ID_COLUMNS),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument(
        "--check", action="store_true", help="fail if the committed tables are stale"
    )
    args = parser.parse_args(argv)
    tables = build(args.root)
    stale = []
    for relative, text in render(tables).items():
        path = args.root / relative
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                stale.append(str(relative))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="")
    if stale:
        print(
            "stale: "
            + ", ".join(stale)
            + "; run python -m worldenergydata.cost.world_projects",
            file=sys.stderr,
        )
        return 1
    joined = sum(j["DECISION"] == "joined" for j in tables.joins)
    print(
        f"projects: {len(tables.projects)}; joined: {joined}; ids: {len(tables.ledger)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
