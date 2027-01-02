"""Build the world projects table: project and programme records (#2954, step 1).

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

* ``world_projects.csv``: project and programme records, with a permanent id;
* ``world_project_joins.csv``: every duplicate joined, and every near match
  kept apart, with the reason;
* ``world_project_ids.csv``: the append-only id ledger, source row -> id.

Rules: phases of one field are separate projects. Two rows join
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
from dataclasses import dataclass, field, replace
from pathlib import Path

from worldenergydata.cost.escalation import CostEscalator, build_projects
from worldenergydata.cost.sanctioned_register import (
    QUANTITY_COLUMNS,
    STAGING_DIR,
    TRANCHES,
    RegisterRow,
    _float,
    _int,
    load_register,
)
from worldenergydata.cost.scope_crosscheck import _number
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
    "RECORD_SCOPE",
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
    "VALUE_CONFLICTS",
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
        """A positive, finite decimal quote for a currency and whole year."""
        _number(self.year, "FX year", integer=True)
        if not isinstance(self.currency, str) or not re.fullmatch(
            "[A-Z]{3}", self.currency
        ):
            raise ValueError("expected a three-letter currency")
        if not isinstance(self.rate, str) or not re.fullmatch(
            r"[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?", self.rate
        ):
            raise ValueError(
                f"{self.currency} {self.year}: expected a finite decimal rate"
            )
        value = _number(float(self.rate), "FX rate")
        if value <= 0:
            raise ValueError(f"{self.currency} {self.year}: rate must be positive")
        if self.quote == "USD_PER_UNIT":
            return value
        if self.quote == "UNITS_PER_USD":
            return _number(1.0 / value, "inverse FX rate")
        raise ValueError(f"{self.currency} {self.year}: unknown quote {self.quote!r}")


@dataclass(frozen=True)
class FxRates:
    rates: dict[tuple[str, int], FxRate]

    @classmethod
    def from_csv(cls, path: Path | str) -> FxRates:
        """Load a CSV path and validate every quote, including unused years."""
        rates: dict[tuple[str, int], FxRate] = {}
        with Path(path).open(encoding="utf-8", newline="") as handle:
            for record in csv.DictReader(handle):
                year = _year(record["YEAR"])
                if year is None:
                    raise ValueError("missing FX year")
                rate = FxRate(
                    currency=record["CURRENCY"],
                    year=year,
                    rate=record["RATE"],
                    quote=record["QUOTE"],
                    series_id=record["SERIES_ID"],
                    source_url=record["SOURCE_URL"],
                    accessed_date=record["ACCESSED_DATE"],
                )
                _ = rate.usd_per_unit
                key = (rate.currency, rate.year)
                if key in rates:
                    raise ValueError(f"duplicate FX rate {key}")
                rates[key] = rate
        return cls(rates)

    def usd_per_unit(self, currency: str, year: int):
        """Look up a three-letter currency and whole year. Return None if unavailable."""
        if not isinstance(currency, str) or not re.fullmatch("[A-Z]{3}", currency):
            raise ValueError("expected a three-letter currency")
        _number(year, "FX year", integer=True)
        if currency == "USD":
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
        year = self.cost_statement_year or ""
        return f"{self.cost_published} {self.cost_currency} {year}".strip()


def _fmt(value: float | int) -> str:
    """Format a finite nonnegative real scalar, including NumPy numbers."""
    number = _number(value, "quantity")
    return str(int(number)) if number == int(number) else repr(number)


def _num_text(value: str) -> str:
    """Parse a decimal CSV cell, with blanks and 'not public' denoting absence."""
    number = _float(value)
    return "" if number is None else _fmt(number)


def _year(value: str) -> int | None:
    """Read a whole year or a blank CSV cell."""
    return _int(_num_text(value))


def _basis_from_note(note: str) -> str:
    if note.startswith("Explicit statement year"):
        return "stated"
    if note.startswith("Held statement year decision"):
        return "held_decision"
    if note.startswith("FID year fallback"):
        return "fid_year_fallback"
    return ""


def register_sources(root: Path) -> list[Source]:
    """Read the register under a repository Path with years from the escalation build."""
    path = root / REGISTER_CSV
    sidecar = root / STATEMENT_YEARS_CSV
    try:
        escalated = build_projects(
            path, root / INDICES_CSV, sidecar if sidecar.exists() else None
        )
    except KeyError as exc:
        raise ValueError(f"{path}: missing register field {exc}") from exc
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
            source = Source(
                table="register",
                project=record["PROJECT"].strip(),
                operator=record["OPERATOR"].strip(),
                region=record["REGION"].strip(),
                country=record["COUNTRY"].strip(),
                fid_year=_year(record["FID_YEAR"]),
                values={
                    column: (
                        _num_text(record.get(column, ""))
                        if column not in {"DEVELOPMENT_TYPE", "HOST_TYPE", "RISER_TYPE"}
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
            # The register has no separate well component columns. Read only
            # explicit breakdowns in the held evidence that reconcile to its total.
            values = source.values
            split = re.search(
                r"well_count = (\d+) producers \+ (\d+) water injector", source.notes
            )
            if split and values["WELL_COUNT"]:
                if sum(map(int, split.groups())) != int(values["WELL_COUNT"]):
                    raise ValueError(f"{source.key}: inconsistent well breakdown")
                values["PRODUCER_WELLS"], values["INJECTOR_WELLS"] = split.groups()
            out.append(source)
    return out


def _staging_actuals(root: Path) -> dict[tuple[str, str], str]:
    """Read actuals from staging CSVs under root and check raw number formats."""
    out: dict[tuple[str, str], str] = {}
    for tranche, name in TRANCHES.items():
        with (root / STAGING_DIR / name).open(encoding="utf-8-sig", newline="") as h:
            for record in csv.DictReader(h):
                # Validate even fields that a joined row might not use.
                for column in (
                    *QUANTITY_COLUMNS,
                    "FIRST_OIL_YEAR",
                    "FID_YEAR",
                    "CAPEX_LOCAL",
                    "SANCTIONED_CAPEX_USD_MM",
                    "CAPEX_STATEMENT_YEAR",
                ):
                    _num_text(record.get(column, ""))
                out[(tranche, record["PROJECT"].strip())] = _num_text(
                    record.get("ACTUAL_COST_USD_MM", "")
                )
    return out


def staging_source(row: RegisterRow, actual_cost_usd_mm: str = "") -> Source:
    """Map a loaded RegisterRow and an optional decimal actual-cost cell."""
    if not isinstance(row, RegisterRow):
        raise TypeError("expected a staging RegisterRow")
    actual_cost_usd_mm = _num_text(actual_cost_usd_mm)
    by_attr = {attr: column for column, attr in QUANTITY_COLUMNS.items()}
    values = {column: "" for column in VALUE_COLUMNS}
    for attr, number in row.quantities.items():
        if number is not None:
            values[by_attr[attr]] = _fmt(number)
    values.update(
        FIRST_OIL_YEAR=(
            _fmt(row.first_oil_year) if row.first_oil_year is not None else ""
        ),
        DEVELOPMENT_TYPE=row.development_type,
        HOST_TYPE=row.host_type,
        RISER_TYPE=row.riser_type,
    )
    stated_usd = (
        _fmt(row.capex_usd_mm)
        if row.capex_usd_mm is not None and row.has_capex and row.currency != "USD"
        else ""
    )
    return Source(
        table=f"staging:{row.tranche}",
        project=row.project,
        operator=row.operator,
        region=row.region,
        country=row.country,
        fid_year=row.fid_year,
        values=values,
        cost_published=_fmt(row.capex_announced) if row.has_capex else "",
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

# Ownership percentages qualify a basis but cannot establish one.
_PERCENT = r"\b\d+(?:\.\d+)?\s*(?:%|per\s*cent\b)"
_PERCENTAGE = re.compile(rf"\(\s*{_PERCENT}\s*\)|{_PERCENT}", re.IGNORECASE)
_GROSS = re.compile(r"\bgross\b", re.IGNORECASE)
_NET = re.compile(r"\bnet\b(?![- ]zero)", re.IGNORECASE)
_LNG_PLANT = re.compile(
    r"liquefaction|\bflng\b|\blng (?:plant|train|facilit|terminal)|pluto train|"
    r"\bmtpa\b|upgrad\w*\s+(?:the\s+)?\w+\s+lng\b",
    re.IGNORECASE,
)
# Negative wording. ``No.`` before a number is an abbreviation of number.
_NEGATIVE = re.compile(
    r"\bexcl|\bnot\b|\bno\b(?!\.\s*\d)|\bnon\b|n't\b|\bwithout\b|\bexcept|"
    r"\boutside\b",
    re.IGNORECASE,
)
# Negative wording that opens a list: the comma parts after it stay excluded.
_EXCLUSION_LIST = re.compile(
    r"\bexcl|\bwithout\b|\bexcept|\bother than\b|\bnot\s+(?:incl|cover)|"
    r"\b(?:does|do|did)\s*n[o']t\s+(?:incl|cover)",
    re.IGNORECASE,
)
_INCLUSION = re.compile(r"\s*(?:and\s+)?(?:incl|plus\b|with\b)", re.IGNORECASE)
_BASIS_WORD = r"\b(?:gross|net)\b(?![- ]zero)"
_UNSTATED = (
    r"un(?:available|disclosed|known|stated|reported|specified|published|"
    r"confirmed|established)\b"
)
# Only a negative that governs a basis word denies it: ``gross cost not public``,
# ``net basis unknown``, ``not a gross cost``, ``gross = net``. A negative about
# another noun (``gross cost not including the FPSO``) leaves the basis standing.
_NEGATED_BASIS = re.compile(
    r"\b(?:not|no|never|" + _UNSTATED + r")\s+(?:(?:a|an|the)\s+)?"
    r"(?:(?!incl)[\w-]+\s+)?" + _BASIS_WORD,
    re.IGNORECASE,
)
_BASIS_NEGATED = (
    rf"{_BASIS_WORD}(?:\s+(?!{_BASIS_WORD})[^\s;,|()]+){{0,3}}?\s+"
    r"(?:(?:is|are|was|were|has|have|been)\s+)*"
    r"(?:not\b(?!\s+incl)|never\b|\w*n't\b|" + _UNSTATED + r")"
)
_BASIS_DENIAL = re.compile(
    r"gross\s*[/=]\s*net|gross-up|" + _BASIS_NEGATED,
    re.IGNORECASE,
)
# A contrast starts another clause unless it supplies the plant's predicate.
_PREDICATE = r"\b(?:included|excluded|covered)\b"
_CLAUSE_END = re.compile(
    rf"[;|]|\bbut\b(?!\s+(?:not\s+)?{_PREDICATE})|"
    r"(?<!\bexcl)(?<!\bincl)(?<!\bapprox)(?!(?<=\bno)\.\s*\d)\.(?!\d)",
    re.IGNORECASE,
)
_ASIDE = re.compile(r"\([^()]*\)")
_PLANT_DETAIL = re.compile(rf"{_LNG_PLANT.pattern}|{_PREDICATE}", re.IGNORECASE)


def _basis(text: str) -> str:
    gross, net = bool(_GROSS.search(text)), bool(_NET.search(text))
    if gross == net:
        return ""
    return "gross" if gross else "net"


def gross_or_net(text: str, basis: str = "") -> str:
    """``gross``, ``net`` or blank when the scope text does not say, or says both.

    Both inputs accept NUL-free UTF-8 text, including blanks.
    ``text`` is the scope (the staging ``CAPEX_SCOPE`` column, which exists to
    say gross or net); ``basis`` is read only when the scope is silent.

    Percentages alone give no basis. Discard denied alternatives such as
    ``gross (100%) cost not public`` before reading any affirmative basis.
    A negative about another noun (``gross cost not including the FPSO``,
    ``gross cost with no FX``) leaves the basis standing. Text outside
    brackets decides; a leading ``X share`` (not ``no share``) means net;
    bracketed asides decide only when the main text is silent.
    """
    if any(not isinstance(t, str) or b"\x00" in t.encode() for t in (text, basis)):
        raise ValueError("expected scope and basis text")
    for part in (text, basis):
        # Read "not 100% gross" as "not gross" and "gross (100%)" as "gross".
        part = _PERCENTAGE.sub(" ", part)
        # Remove "not net" before a trailing denial can consume "gross cost not".
        part = _NEGATED_BASIS.sub(" ", part)
        part = _BASIS_DENIAL.sub(" ", part)
        main = re.sub(r"\([^)]*\)", " ", part)
        if _GROSS.search(main) or _NET.search(main):
            return _basis(main)
        if re.match(
            r"^\s*(?!(?:no|not|non|un\w+)[- ])[\w’']+[- ]+share\b", main, re.IGNORECASE
        ):
            return "net"
        if _GROSS.search(part) or _NET.search(part):
            return _basis(part)
    return ""


def includes_lng_plant(text: str) -> bool:
    """Read NUL-free UTF-8 text, either a scope or ``project | scope | basis``.

    A plant mention in the cost fields takes precedence over the name.
    Read the whole expression around a parenthetical capacity. A contrast
    with another asset starts a separate clause. Blank text returns False.
    """
    if not isinstance(text, str) or b"\x00" in text.encode():
        raise ValueError("expected scope text")
    name, _, cost = text.partition("|")
    evidence = cost if _LNG_PLANT.search(cost) else name
    # Keep bracketed plant details in the same expression, ignoring unrelated
    # asides and punctuation that would split a capacity from its predicate.
    evidence = _ASIDE.sub(
        lambda m: re.sub(r"[,;.]", " ", m[0]) if _PLANT_DETAIL.search(m[0]) else " ",
        evidence,
    )
    for clause in _CLAUSE_END.split(evidence):
        in_exclusion_list = False
        for part in re.split(r",(?!\d)", clause):
            if _INCLUSION.match(part):
                in_exclusion_list = False
            if _EXCLUSION_LIST.search(part):
                in_exclusion_list = True
            if in_exclusion_list or _NEGATIVE.search(part):
                continue
            if _LNG_PLANT.search(part):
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
    anywhere in the name, or a standalone suffix (``Mero 3``). Hyphenated
    identifiers and numeric block codes stay in the nonempty name.
    """
    if not isinstance(name, str) or not name.strip() or "\x00" in name:
        raise ValueError("expected a nonempty project name")
    text = _fold(_UPDATE_TAG.sub(" ", name))
    phases: list[str] = []
    for word, number in _PHASE.findall(text):
        kind = word if word in {"stage", "step"} else "phase"
        number = "".join(number.split())
        phases.append(f"{kind} {number}")
    main = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", text)
    main = re.split(r"\bincl\b", main)[0]
    main = _PHASE.sub(" ", main)
    aliases: set[str] = set()
    # A slash between digits belongs to a block code, as in KG-DWN-98/2.
    for part in re.split(r"(?<![0-9])/|/(?![0-9])", main):
        tokens = [
            t
            for t in re.findall(r"[a-z0-9]+(?:[-/][a-z0-9]+)*", part)
            if t not in _STOPWORDS
        ]
        if (
            len(tokens) > 1
            and tokens[-2]
            not in {"area", "block", "cluster", "licence", "license", "pod"}
            and re.search(r"\s[0-9]+[a-z]?\s*$", part)
            and re.fullmatch(r"[0-9]+[a-z]?", tokens[-1])
        ):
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
    """Price one Source with a rate table and optional escalation callback."""
    if (
        not isinstance(source, Source)
        or not isinstance(fx, FxRates)
        or (escalate is not None and not callable(escalate))
    ):
        raise TypeError("expected a Source, FX table and optional escalation function")
    if source.cost_statement_year is not None:
        _number(source.cost_statement_year, "statement year", integer=True)
    amount = _num_text(source.cost_published)
    out = {
        column: ""
        for column in PROJECT_COLUMNS
        if column.startswith(("COST_", "FX_", "ESCALATION_"))
    }
    out["COST_USD_MM_2026"] = ""
    if not amount:
        return out
    text = " | ".join(t for t in (source.cost_scope, source.cost_basis) if t)
    out.update(
        COST_PUBLISHED_MM=amount,
        COST_CURRENCY=source.cost_currency,
        COST_STATEMENT_YEAR=(
            _fmt(source.cost_statement_year)
            if source.cost_statement_year is not None
            else ""
        ),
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
        usd = float(amount)
        out.update(COST_USD_MM=amount, COST_USD_METHOD="published_usd")
    else:
        found = (
            fx.usd_per_unit(source.cost_currency, source.cost_statement_year)
            if source.cost_statement_year is not None
            else None
        )
        if found is None:
            out["COST_USD_NOTE"] = (
                f"no annual {source.cost_currency} rate for "
                f"{source.cost_statement_year or 'an unknown year'} in the FX table; "
                "USD left blank"
            )
        else:
            per_unit, rate = found
            usd = _number(float(amount) * per_unit, "converted USD")
            out.update(
                COST_USD_MM=repr(usd),
                COST_USD_METHOD="fx_annual_average",
                COST_USD_NOTE=(
                    f"{amount} {source.cost_currency} x "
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
                COST_USD_MM_2026=repr(_number(value, "escalated cost")),
                ESCALATION_FACTOR=repr(_number(factor, "escalation factor")),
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
    """Merge ordered Source rows, a rate table and a source-key to WP id ledger.

    Years are whole numbers or absent. Numeric cells are decimal text or blank.
    An optional escalation callback returns a finite cost, factor and index name.
    """
    if (
        not isinstance(sources, Sequence)
        or isinstance(sources, (str, bytes))
        or not isinstance(fx, FxRates)
        or not isinstance(ledger, dict)
        or (escalate is not None and not callable(escalate))
    ):
        raise TypeError("expected FX table, id ledger and optional escalation function")
    if any(
        not isinstance(k, str)
        or not k.strip()
        or not isinstance(v, str)
        or not re.fullmatch(r"WP-[0-9]{5,}", v)
        for k, v in ledger.items()
    ):
        raise ValueError("invalid source key or permanent project id")
    checked = []
    for source in sources:
        if not isinstance(source, Source):
            raise TypeError("expected Source rows")
        if any(
            not isinstance(t, str) or "\x00" in t
            for t in (
                source.table,
                source.project,
                source.country,
                source.cost_currency,
                source.cost_scope,
                source.cost_basis,
                source.notes,
            )
        ):
            raise ValueError("expected text source fields")
        for year in (source.fid_year, source.cost_statement_year):
            if year is not None:
                _number(year, "year", integer=True)
        values = dict(source.values)
        for column in (*QUANTITY_COLUMNS, "FIRST_OIL_YEAR"):
            if column in values:
                values[column] = _num_text(values[column])
        checked.append(
            replace(
                source,
                values=values,
                cost_published=_num_text(source.cost_published),
                cost_usd_stated=_num_text(source.cost_usd_stated),
                actual_cost_usd_mm=_num_text(source.actual_cost_usd_mm),
            )
        )
    sources = checked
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
    owners: dict[str, str] = {}
    for root in sorted(groups, key=lambda r: min(groups[r])):
        members = groups[root]
        known = {ledger[keys[m]] for m in members if keys[m] in ledger}
        if len(known) > 1:
            raise ValueError(
                f"rows {[keys[m] for m in members]} hold different ids {sorted(known)}"
            )
        pid = known.pop() if known else take()
        if pid in owners:
            raise ValueError(
                f"ledger split {pid}: {owners[pid]} and {keys[members[0]]} require distinct ids"
            )
        owners[pid] = keys[members[0]]
        group_id[root] = pid
        for m in members:
            ledger[keys[m]] = pid

    projects: list[dict[str, str]] = []
    for root, members in groups.items():
        members = sorted(members)
        primary = sources[members[0]]
        others = [sources[m] for m in members[1:]]
        phases = name_key(primary.project)[1]
        programme = re.search(
            r"\bprogramme\b|\bboth phases\b",
            primary.project + " " + primary.cost_scope,
            re.I,
        ) or re.match(
            r"combined investment across \w+ FIDs\b|programme total\b",
            primary.cost_basis,
            re.I,
        )
        row = {column: "" for column in PROJECT_COLUMNS}
        row.update(
            PROJECT_ID=group_id[root],
            PROJECT=primary.project,
            OTHER_NAMES="; ".join(o.project for o in others),
            OPERATOR=primary.operator,
            COUNTRY=primary.country,
            REGION=primary.region,
            RECORD_SCOPE=(
                "programme" if programme else ("phase" if phases else "project")
            ),
            PHASE="; ".join(phases),
            FID_YEAR=_fmt(primary.fid_year) if primary.fid_year is not None else "",
            SOURCE_TABLE=primary.table,
            SOURCE_PROJECT=primary.project,
            SOURCE_TITLE=primary.source_title,
            SOURCE_URL=primary.source_url,
            PAGE_REFERENCE=primary.page_reference,
            QUOTED_TEXT=primary.quoted_text,
            ACCESSED_DATE=primary.accessed_date,
            CONFIDENCE=primary.confidence,
            SOURCE_PRIORITY=primary.source_priority,
            ACTUAL_COST_USD_MM=primary.actual_cost_usd_mm,
        )
        filled: list[str] = []
        # Treat the total and its breakdown as one plan. A more complete
        # source may supply the whole group only if it agrees on every held value.
        wells = ("WELL_COUNT", "PRODUCER_WELLS", "INJECTOR_WELLS")
        plan = primary
        for other in others:
            if all(
                not plan.values.get(k) or plan.values[k] == other.values.get(k)
                for k in wells
            ) and any(other.values.get(k) and not plan.values.get(k) for k in wells):
                plan = other
        for column in VALUE_COLUMNS:
            if column in wells:
                row[column] = plan.values.get(column, "")
                if plan is not primary and row[column]:
                    filled.append(f"{column}={plan.key}")
                continue
            row[column] = primary.values.get(column, "")
            if column == "FIRST_OIL_YEAR" and row[column]:
                for other in others:
                    if (
                        other.values.get(column)
                        and f"{row[column]} start-up guidance is superseded"
                        in other.notes
                        and f"FIRST_OIL_YEAR={other.values[column]}: operator confirms"
                        in other.notes
                    ):
                        row[column] = other.values[column]
                        filled.append(f"{column}={other.key}")
                        break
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
            if "upper end of range recorded" in other.cost_basis.lower():
                reason += f" Other cost is the upper end ({other.cost_scope})."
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
                VALUE_CONFLICTS=(
                    "; ".join(
                        f"{k}={kept.values[k]} vs {other.values[k]}"
                        for k in VALUE_COLUMNS
                        if kept.values.get(k)
                        and other.values.get(k)
                        and kept.values[k] != other.values[k]
                    )
                    if decision == "joined"
                    else ""
                ),
            )
        )
    joins.sort(key=lambda r: (r["DECISION"] != "joined", r["PROJECT_ID"], r["OTHER"]))
    return Tables(projects=projects, joins=joins, ledger=ledger)


# --- coverage --------------------------------------------------------------------------


def coverage_markdown(projects: Sequence[dict[str, str]]) -> str:
    """Per-country counts: projects, with a cost, a volume, a depth, all three.

    Rows carry country text and decimal or blank cells. Missing columns count as blank.
    A cost is a published cost in any currency. The document's coverage table
    is this text; a test keeps the two equal.
    """
    if not isinstance(projects, Sequence) or isinstance(projects, (str, bytes)):
        raise TypeError("expected a sequence of project rows")
    counts: dict[str, list[int]] = {}
    for row in projects:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("COUNTRY"), str)
            or not row["COUNTRY"].strip()
        ):
            raise ValueError("expected a project row with a country")
        cost, volume, depth = (
            bool(_num_text(row.get(key, "")))
            for key in (
                "COST_PUBLISHED_MM",
                "RECOVERABLE_RESOURCE_MMBOE",
                "WATER_DEPTH_M",
            )
        )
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
    """Read a ledger Path with at most one permanent ID per source key."""
    if not isinstance(path, Path) or "\x00" in str(path):
        raise TypeError("expected a ledger Path")
    ledger: dict[str, str] = {}
    if not path.exists():
        return ledger
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = csv.DictReader(handle)
        if rows.fieldnames is not None and rows.fieldnames != list(ID_COLUMNS):
            raise ValueError(f"{path}: invalid ledger header")
        for row in rows:
            key, pid = row["SOURCE_KEY"], row["PROJECT_ID"]
            if None in row or not key or not key.strip() or "\x00" in key or not pid:
                raise ValueError(f"{path}:{rows.line_num}: invalid ledger entry")
            if key in ledger and ledger[key] != pid:
                raise ValueError(
                    f"conflicting ledger IDs for {key}: {ledger[key]} and {pid}"
                )
            ledger[key] = pid
    return ledger


def build(root: Path | str = ".") -> Tables:
    """Build from a nonblank, NUL-free repository path (Path or str), without writing.

    Every assignment in either existing output must agree with the ID ledger.
    """
    if (
        not isinstance(root, (Path, str))
        or not str(root).strip()
        or "\x00" in str(root)
    ):
        raise ValueError("expected a repository path")
    root = Path(root)
    ledger = read_ledger(root / IDS_CSV)
    # Check the previous build before allocating any IDs. Joined sources can
    # appear only in the audit table, and input order may have changed.
    for output in (PROJECTS_CSV, JOINS_CSV):
        path = root / output
        if not path.exists():
            continue
        if not ledger:
            raise ValueError(f"missing or empty ledger: restore {root / IDS_CSV}")
        with path.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                if output == PROJECTS_CSV:
                    key = f"{row.get('SOURCE_TABLE')}:{row.get('SOURCE_PROJECT')}"
                    assignments = [(key, row.get("PROJECT_ID"))]
                else:
                    assignments = [
                        (row.get("KEPT"), row.get("PROJECT_ID")),
                        (row.get("OTHER"), row.get("OTHER_PROJECT_ID")),
                    ]
                for key, pid in assignments:
                    if not key or not pid or ledger.get(key) != pid:
                        raise ValueError(
                            f"{path}: ledger must map {key!r} to {pid!r}. "
                            f"Restore {root / IDS_CSV} before rebuilding."
                        )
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

    return merge(sources, FxRates.from_csv(root / FX_CSV), ledger, escalate)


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
