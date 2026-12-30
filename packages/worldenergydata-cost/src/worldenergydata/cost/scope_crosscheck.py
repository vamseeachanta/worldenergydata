"""Cross-check a scope's quantities and quoted costs against held industry ranges (#1900).

This module adds no cost model. It reads what the repository already holds and
reports, element by element, the span of published figures with the rows that
make it up:

* element unit costs: ``data/modules/cost/curated/unit_rates.csv`` (#1922),
  restated to USD 2026 with :class:`worldenergydata.cost.escalation.CostEscalator`
  (``public_only=True``);
* project CAPEX per well and project quantities: the sanctioned-project register
  ``data/modules/cost/staging/*-2016-2026.csv`` (#1897), restated the same way;
* field OPEX per boe: ``data/modules/cost/curated/field_opex_observations.csv``
  (#1923), kept in each row's own money year.

Where a dataset holds fewer than ``MIN_SOURCES`` independent valued rows for an
element, the element says ``no reference range`` and names the pending
candidate rows instead of inventing one. Method and limits:
``docs/modules/cost/SCOPE_CROSSCHECK.md``.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from math import isfinite
from numbers import Integral, Real
from pathlib import Path
from statistics import quantiles

import numpy as np

from . import field_opex
from . import sanctioned_register as sr
from . import unit_rates as ur
from .escalation import TARGET_YEAR, CostEscalator

__all__ = [
    "NO_RANGE",
    "RANGE",
    "Reference",
    "cross_check",
    "load_reference",
]

SCHEMA_VERSION = "1"
RANGE = "range"
NO_RANGE = "no reference range"
#: Independent sources (distinct source URL or register project) for a range.
MIN_SOURCES = 2
#: Point values needed before P10/P50/P90 are computed.
MIN_FOR_PERCENTILES = 5

INDICES = Path("data/modules/cost/curated/cost_component_timeseries.csv")
CURATED = Path("data/modules/cost/curated")

#: Scope quantity -> unit-rate selection. ``item`` filters ITEM (case-insensitive);
#: ``per`` names one unit of the quantity; ``divisor`` turns the rate into USD MM.
UNIT_RATE_ELEMENTS: dict[str, dict] = {
    "surf_km": {
        "category": "installation",
        "unit": "mm_per_km",
        "scope": "epci_line",
        "item": None,
        "per": "km",
        "divisor": 1.0,
        "basis": "Lump-sum SURF EPCI award divided by stated line length; carries "
        "engineering, risers and umbilicals of the same award.",
    },
    "trees": {
        "category": "subsea_hardware",
        "unit": "mm_each",
        "scope": "sps_package",
        "item": r"subsea tree",
        "per": "tree",
        "divisor": 1.0,
        "basis": "Subsea production system award divided by tree count; carries the "
        "manifolds and controls of the same award.",
    },
    "manifolds": {
        "category": "subsea_hardware",
        "unit": "mm_each",
        "scope": "supply_only",
        "item": r"manifold",
        "per": "manifold",
        "divisor": 1.0,
        "basis": "Manifold priced apart from trees, supply only.",
    },
    "umbilical_km": {
        "category": "subsea_hardware",
        "unit": "mm_per_km",
        "scope": "supply_only",
        "item": r"umbilical",
        "per": "km",
        "divisor": 1.0,
        "basis": "Control umbilical per km, supply only.",
    },
    "risers": {
        "category": "subsea_hardware",
        "unit": "mm_each",
        "scope": "unstated",
        "item": r"\briser\b",
        "per": "riser",
        "divisor": 1.0,
        "basis": "Riser award divided by riser count; installation inclusion unstated.",
    },
    "host_tonnes": {
        "category": "floater",
        "unit": "per_tonne",
        "scope": "fabrication",
        "item": None,
        "per": "tonne",
        "divisor": 1_000_000.0,
        "basis": "Hull and topsides EPC award divided by stated weight; the weight "
        "basis (topsides, hull or displacement) differs between rows.",
    },
}

#: Scope quantity -> register quantity attribute.
REGISTER_QUANTITIES: dict[str, str] = {
    "wells": "well_count",
    "trees": "subsea_trees",
    "manifolds": "manifolds",
    "surf_km": "surf_km",
    "umbilical_km": "umbilical_km",
    "risers": "riser_count",
    "tieback_km": "tieback_km",
}
QUANTITIES = tuple(dict.fromkeys((*UNIT_RATE_ELEMENTS, *REGISTER_QUANTITIES)))
COUNTS = ("wells", "trees", "manifolds", "risers")
QUOTES = (*UNIT_RATE_ELEMENTS, "project_capex", "opex_per_boe")
CONTEXT_KEYS = ("name", "region", "host_type", "development_type")

#: A register CAPEX row is used only if CAPEX_SCOPE says gross and neither
#: CAPEX_SCOPE nor CAPEX_BASIS contains one of these terms.
REGISTER_EXCLUDE_TERMS = (
    "excluded",
    "unqualified",
    "net ",
    "net,",
    "net;",
    "net%",
    "gross/net",
    "range",
    "floor",
    "lower bound",
    "upper bound",
    "no sanction",
    "dated cost observation",
)


@dataclass
class Reference:
    """The loaded reference data, with each dataset's status and file digests."""

    rates: list[dict[str, str]] | None = None
    register: list[sr.RegisterRow] | None = None
    opex: list[dict[str, str]] | None = None
    escalator: CostEscalator | None = None
    datasets: dict[str, dict] = field(default_factory=dict)


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _label(path: Path) -> str:
    """A path under ``data/`` without the local prefix, so no local path is echoed."""
    parts = Path(path).parts
    return (
        "/".join(parts[parts.index("data") :]) if "data" in parts else Path(path).name
    )


def _load(reference: Reference, name: str, paths: list[Path], loader) -> object:
    try:
        value = loader()
    except OSError as error:
        where = _label(Path(error.filename)) if error.filename else "an input file"
        reference.datasets[name] = {
            "status": "unavailable",
            "reason": f"{type(error).__name__}: {where}",
        }
        return None
    except (ValueError, KeyError) as error:
        reason = str(error).splitlines()[0] if str(error) else type(error).__name__
        for path in paths:
            reason = reason.replace(str(Path(path).parent), "").lstrip("/:")
        reference.datasets[name] = {"status": "unavailable", "reason": reason}
        return None
    reference.datasets[name] = {
        "status": "loaded",
        "files": {_label(p): _sha256(p) for p in paths if Path(p).is_file()},
    }
    return value


def load_reference(
    root: Path | str = ".",
    *,
    rates_path: Path | None = None,
    register_root: Path | str | None = None,
    tranches: list[str] | None = None,
    opex_path: Path | None = None,
) -> Reference:
    """Load every reference dataset; a dataset that fails to load is marked unavailable."""
    from .timeseries.dataset import read_timeseries_csv

    root = Path(root)
    reference = Reference()
    curated = root / CURATED
    reference.rates = _load(
        reference,
        "unit_rates",
        [rates_path or curated / ur.RATES_CSV],
        lambda: ur.load_rates(root, path=rates_path),
    )
    register_base = Path(register_root) if register_root is not None else root
    names = list(tranches) if tranches is not None else list(sr.TRANCHES)
    reference.register = _load(
        reference,
        "sanctioned_register",
        [
            register_base / sr.STAGING_DIR / sr.TRANCHES[n]
            for n in names
            if n in sr.TRANCHES
        ],
        lambda: sr.load_register(register_base, names),
    )
    reference.opex = _load(
        reference,
        "field_opex",
        [opex_path or curated / field_opex.OBSERVATIONS_CSV],
        lambda: field_opex.load_observations(root, path=opex_path),
    )
    reference.escalator = _load(
        reference,
        "cost_indices",
        [root / INDICES],
        lambda: CostEscalator(read_timeseries_csv(root / INDICES)),
    )
    return reference


# --------------------------------------------------------------------------- input


def _number(value, name: str, *, integer: bool = False) -> int | float:
    """Check a finite nonnegative real (NumPy scalars too); return it as int/float.

    Booleans, ``timedelta64``, complex values, masked entries and text are refused.
    """
    if isinstance(value, (bool, np.timedelta64)) or not isinstance(value, Real):
        raise ValueError(f"{name} must be a finite number")
    try:  # a huge int or Fraction overflows float conversion: refuse it
        finite = isfinite(value)
    except OverflowError:
        finite = False
    if not finite:
        raise ValueError(f"{name} must be a finite number")
    if value < 0:
        raise ValueError(f"{name} must be nonnegative")
    if integer and value != int(value):
        raise ValueError(f"{name} must be a whole number")
    if type(value) in (int, float):
        return value
    return int(value) if isinstance(value, Integral) else float(value)


def _validate(scope) -> dict:
    """Check ``scope``; return a copy whose numbers are plain ``int``/``float``."""
    if not isinstance(scope, dict):
        raise ValueError("scope must be a JSON object")
    scope = dict(scope)
    allowed = {*CONTEXT_KEYS, "water_depth_m", "fid_year", "award_year", "invented"}
    allowed |= {"quantities", "quotes"}
    unknown = sorted(set(scope) - allowed)
    if unknown:
        raise ValueError(f"scope has unsupported keys: {unknown}")
    for key in CONTEXT_KEYS:
        if key in scope and (not isinstance(scope[key], str) or not scope[key].strip()):
            raise ValueError(f"{key} must be a nonempty string")
    if "water_depth_m" in scope:
        scope["water_depth_m"] = _number(scope["water_depth_m"], "water_depth_m")
    for key in ("fid_year", "award_year"):
        if key in scope:
            scope[key] = _number(scope[key], key, integer=True)
            if not 1900 <= scope[key] <= 2200:
                raise ValueError(f"{key} must be between 1900 and 2200")
    if "invented" in scope and not isinstance(scope["invented"], bool):
        raise ValueError("invented must be true or false")
    quantities = scope.get("quantities", {})
    if not isinstance(quantities, dict):
        raise ValueError("quantities must be a JSON object")
    unknown = sorted(set(quantities) - set(QUANTITIES))
    if unknown:
        raise ValueError(f"unsupported quantities: {unknown}")
    quantities = {
        key: _number(value, f"quantities.{key}", integer=key in COUNTS)
        for key, value in quantities.items()
    }
    if "quantities" in scope:
        scope["quantities"] = quantities
    quotes = scope.get("quotes", {})
    if not isinstance(quotes, dict):
        raise ValueError("quotes must be a JSON object")
    unknown = sorted(set(quotes) - set(QUOTES))
    if unknown:
        raise ValueError(f"unsupported quotes: {unknown}")
    quotes = dict(quotes)
    if "quotes" in scope:
        scope["quotes"] = quotes
    for key, quote in quotes.items():
        if not isinstance(quote, dict):
            raise ValueError(f"quotes.{key} must be a JSON object")
        fields = {"value", "currency", "money_year"} | (
            {"cost_scope"} if key == "opex_per_boe" else set()
        )
        if set(quote) != fields:
            raise ValueError(f"quotes.{key} needs exactly {sorted(fields)}")
        quote = quotes[key] = dict(quote)
        quote["value"] = _number(quote["value"], f"quotes.{key}.value")
        if not isinstance(quote["currency"], str) or not re.fullmatch(
            r"[A-Z]{3}", quote["currency"]
        ):
            raise ValueError(f"quotes.{key}.currency must be an ISO 4217 code")
        quote["money_year"] = _number(
            quote["money_year"], f"quotes.{key}.money_year", integer=True
        )
        if key == "opex_per_boe" and quote["cost_scope"] not in field_opex.COST_SCOPES:
            raise ValueError(
                f"quotes.opex_per_boe.cost_scope must be one of {field_opex.COST_SCOPES}"
            )
        if key in UNIT_RATE_ELEMENTS and not quantities.get(key):
            raise ValueError(f"quotes.{key} needs a positive quantities.{key}")
        if key == "project_capex" and not quantities.get("wells"):
            raise ValueError("quotes.project_capex needs a positive quantities.wells")
    if not quantities and not quotes:
        raise ValueError("scope needs at least one quantity or quote")
    return scope


def load_scope_json(payload: bytes | str) -> dict:
    """Decode JSON, rejecting duplicate keys and non-finite numbers."""

    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"duplicate JSON key {key!r}")
            result[key] = value
        return result

    def constant(_value):
        raise ValueError("JSON numbers must be finite")

    try:
        return json.loads(payload, object_pairs_hook=pairs, parse_constant=constant)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ValueError("scope must contain valid JSON") from error


# --------------------------------------------------------------------------- ranges


class _Restater:
    """Money year -> USD 2026 factor with its index path, cached per year."""

    def __init__(self, escalator: CostEscalator | None):
        self.escalator = escalator
        self.cache: dict[int, dict] = {}

    def __call__(self, year: int) -> dict:
        if year not in self.cache:
            if self.escalator is None:
                raise LookupError("cost index table unavailable")
            result = self.escalator.factor(year, TARGET_YEAR, public_only=True)
            self.cache[year] = {
                "from_money_year": year,
                "to_money_year": TARGET_YEAR,
                "factor": round(result.factor, 6),
                "index_used": result.index_used,
            }
        return self.cache[year]


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 4)


def _span(
    intervals: list[tuple[float | None, float | None]], points: list[float]
) -> dict:
    """Envelope of published figures and bounds, plus percentiles over points only."""
    lows = [lo for lo, _hi in intervals if lo is not None]
    highs = [hi for _lo, hi in intervals if hi is not None]
    result = {
        "low": _round(min(lows)) if lows else None,
        "high": _round(max(highs)) if highs else None,
        "open_ended_rows": sum(lo is None or hi is None for lo, hi in intervals),
        "point_rows": len(points),
        "p10": None,
        "p50": None,
        "p90": None,
    }
    if len(points) >= MIN_FOR_PERCENTILES:
        cuts = quantiles(sorted(points), n=10, method="inclusive")
        result.update(p10=_round(cuts[0]), p50=_round(cuts[4]), p90=_round(cuts[8]))
        result["percentile_basis"] = (
            f"{len(points)} point values, inclusive linear interpolation"
        )
    else:
        result["percentile_basis"] = (
            f"not computed: {len(points)} point value(s), {MIN_FOR_PERCENTILES} needed; "
            "ranges and one-sided bounds are never collapsed to a midpoint"
        )
    return result


def _position(value: float, span: dict, intervals) -> dict:
    low, high = span["low"], span["high"]
    if low is not None and value < low:
        where = "below span"
    elif high is not None and value > high:
        where = "above span"
    else:
        where = "within span"
    counts = {"below": 0, "within": 0, "above": 0}
    for lo, hi in intervals:
        if lo is not None and value < lo - 1e-9:
            counts["below"] += 1
        elif hi is not None and value > hi + 1e-9:
            counts["above"] += 1
        else:
            counts["within"] += 1
    result = {
        "unit_value": _round(value),
        "span_position": where,
        "row_positions": counts,
    }
    if span["p10"] is not None:
        result["percentile_position"] = (
            "below p10"
            if value < span["p10"]
            else "p10-p50"
            if value < span["p50"]
            else "p50-p90"
            if value <= span["p90"]
            else "above p90"
        )
    return result


def _no_range(element: dict, reason: str, pending: list[str] | None = None) -> dict:
    element.update(status=NO_RANGE, reason=reason, range=None, scaled_range=None)
    if pending:
        element["pending_sources"] = pending
    if "quote" in element:
        element["quote"]["position"] = None
    return element


def _scaled(span: dict, quantity: float | None, divisor: float) -> dict | None:
    if not quantity:
        return None
    return {
        key: (None if span[key] is None else _round(span[key] * quantity / divisor))
        for key in ("low", "high", "p10", "p50", "p90")
    } | {"unit": f"USD_MM_{TARGET_YEAR}", "quantity": quantity}


def _quote(
    scope: dict, key: str, restate: _Restater
) -> tuple[dict | None, float | None, str | None]:
    """The quote as given, and its USD 2026 value, or the reason it cannot be compared."""
    quote = scope.get("quotes", {}).get(key)
    if quote is None:
        return None, None, None
    shown = dict(quote)
    if quote["currency"] != "USD":
        return shown, None, "quote is not in USD; no exchange rate is applied"
    try:
        step = restate(int(quote["money_year"]))
    except (LookupError, ValueError) as error:
        return shown, None, f"quote money year cannot be restated: {error}"
    shown["escalation"] = step
    shown["value_usd_mm_2026"] = _round(quote["value"] * step["factor"])
    return shown, quote["value"] * step["factor"], None


def _rate_row(row: dict[str, str], step: dict) -> dict:
    published = {
        "value": row["RATE_VALUE"] or None,
        "low": row["RATE_LOW"] or None,
        "high": row["RATE_HIGH"] or None,
        "currency": row["CURRENCY"],
        "money_year": int(row["MONEY_YEAR"]),
        "unit": row["UNIT"],
    }
    restated = {
        k: _round(float(row[c]) * step["factor"]) if row[c] else None
        for k, c in (
            ("value", "RATE_VALUE"),
            ("low", "RATE_LOW"),
            ("high", "RATE_HIGH"),
        )
    }
    return {
        "dataset": "unit_rates",
        "id": row["RATE_ID"],
        "source_context": row["SOURCE_CONTEXT"],
        "region": row["REGION"],
        "value_kind": row["VALUE_KIND"],
        "scope": row["SCOPE"],
        "scope_note": row["SCOPE_NOTE"],
        "published": published,
        "restated_usd_2026": restated,
        "escalation": step,
        "derivation": row["DERIVATION"],
        "source_title": row["SOURCE_TITLE"],
        "source_url": row["SOURCE_URL"],
        "page_reference": row["PAGE_REFERENCE"],
        "confidence": row["CONFIDENCE"],
        "notes": row["NOTES"],
    }


def _interval(restated: dict) -> tuple[float | None, float | None]:
    if restated["value"] is not None:
        return restated["value"], restated["value"]
    return restated["low"], restated["high"]


def _unit_rate_element(
    key: str, scope: dict, reference: Reference, restate: _Restater
) -> dict:
    spec = UNIT_RATE_ELEMENTS[key]
    quantity = scope.get("quantities", {}).get(key)
    unit = "USD_MM" if spec["divisor"] == 1.0 else "USD"
    element = {
        "element": key,
        "dataset": "unit_rates",
        "quantity": quantity,
        "rate_unit": f"{unit}_{TARGET_YEAR}/{spec['per']}",
        "selection": {k: spec[k] for k in ("category", "unit", "scope", "item")}
        | {"currency": "USD"},
        "basis": spec["basis"],
    }
    quote, quote_2026, quote_reason = _quote(scope, key, restate)
    if quote is not None:
        element["quote"] = quote
    if reference.rates is None:
        return _no_range(
            element,
            "unit-rate dataset unavailable: "
            + reference.datasets["unit_rates"]["reason"],
        )
    pattern = re.compile(spec["item"], re.IGNORECASE) if spec["item"] else None

    def item_ok(row):
        return pattern is None or bool(pattern.search(row["ITEM"]))

    rows = [
        r
        for r in ur.select(
            reference.rates,
            category=spec["category"],
            unit=spec["unit"],
            currency="USD",
            scope=spec["scope"],
        )
        if item_ok(r)
    ]
    pending = [
        r["RATE_ID"]
        for r in reference.rates
        if r["PROVENANCE"] == "todo"
        and r["CATEGORY"] == spec["category"]
        and r["UNIT"] == spec["unit"]
        and item_ok(r)
    ]
    sources = {r["SOURCE_URL"] for r in rows}
    if len(sources) < MIN_SOURCES:
        reason = (
            f"{len(rows)} valued row(s) from {len(sources)} source(s); "
            f"{MIN_SOURCES} independent sources needed"
        )
        element["candidate_rows"] = [r["RATE_ID"] for r in rows]
        return _no_range(element, reason, pending)
    try:
        source_rows = [_rate_row(r, restate(int(r["MONEY_YEAR"]))) for r in rows]
    except (LookupError, ValueError) as error:
        return _no_range(
            element, f"source rows cannot be restated to {TARGET_YEAR}: {error}"
        )
    intervals = [_interval(r["restated_usd_2026"]) for r in source_rows]
    points = [
        r["restated_usd_2026"]["value"]
        for r in source_rows
        if r["value_kind"] == "point"
    ]
    span = _span(intervals, points)
    element.update(
        status=RANGE,
        range=span
        | {
            "unit": element["rate_unit"],
            "n_rows": len(rows),
            "n_sources": len(sources),
        },
        scaled_range=_scaled(span, quantity, spec["divisor"]),
        source_rows=source_rows,
    )
    if pending:
        element["pending_sources"] = pending
    if quote is not None:
        if quote_2026 is None:
            quote["position"] = None
            quote["not_compared"] = quote_reason
        else:
            per_unit = quote_2026 / quantity * spec["divisor"]
            quote["position"] = _position(per_unit, span, intervals)
    return element


def _register_source(
    row: sr.RegisterRow, value: float, extra: dict | None = None
) -> dict:
    return {
        "dataset": "sanctioned_register",
        "id": row.project,
        "tranche": row.tranche,
        "region": row.region,
        "development_type": row.development_type,
        "value": value,
        **(extra or {}),
        "source_title": row.source_title,
        "source_url": row.source_url,
        "page_reference": row.page_reference,
        "confidence": row.confidence,
    }


def _register_usable_capex(row: sr.RegisterRow) -> bool:
    text = f"{row.capex_scope} | {row.capex_basis}".lower()
    return (
        row.capex_usd_mm is not None
        and row.money_year is not None
        and "gross" in row.capex_scope.lower()
        and not any(term in text for term in REGISTER_EXCLUDE_TERMS)
    )


def _register_rows(
    scope: dict, reference: Reference
) -> tuple[list[sr.RegisterRow] | None, str | None]:
    if reference.register is None:
        return None, "register unavailable: " + reference.datasets[
            "sanctioned_register"
        ]["reason"]
    development = scope.get("development_type")
    if development is None:
        return None, "development_type not given; register rows are matched on it"
    rows = [r for r in reference.register if r.development_type == development]
    if not rows:
        return None, f"no register rows with development_type {development!r}"
    return rows, None


def _project_capex_element(
    scope: dict, reference: Reference, restate: _Restater
) -> dict:
    wells = scope.get("quantities", {}).get("wells")
    element = {
        "element": "project_capex",
        "dataset": "sanctioned_register",
        "quantity": wells,
        "rate_unit": f"USD_MM_{TARGET_YEAR}/well",
        "selection": {
            "development_type": scope.get("development_type"),
            "capex": "SANCTIONED_CAPEX_USD_MM with CAPEX_STATEMENT_YEAR; CAPEX_SCOPE "
            "says gross; rows whose scope or basis text contains an excluded term are "
            "left out",
            "excluded_terms": list(REGISTER_EXCLUDE_TERMS),
        },
        "basis": "Whole-project sanctioned CAPEX divided by the register WELL_COUNT.",
    }
    quote, quote_2026, quote_reason = _quote(scope, "project_capex", restate)
    if quote is not None:
        element["quote"] = quote
    rows, reason = _register_rows(scope, reference)
    if rows is None:
        return _no_range(element, reason)
    usable = [
        r for r in rows if _register_usable_capex(r) and r.quantities.get("well_count")
    ]
    element["rows_with_capex_left_out"] = sum(r.has_capex for r in rows) - len(usable)
    if len(usable) < MIN_SOURCES:
        return _no_range(
            element,
            f"{len(usable)} register project(s) with gross USD CAPEX, money year and "
            f"well count; {MIN_SOURCES} needed",
        )
    try:
        source_rows = []
        for r in usable:
            step = restate(r.money_year)
            per_well = r.capex_usd_mm * step["factor"] / r.quantities["well_count"]
            source_rows.append(
                _register_source(
                    r,
                    _round(per_well),
                    {
                        "published": {
                            "capex_usd_mm": r.capex_usd_mm,
                            "money_year": r.money_year,
                            "well_count": r.quantities["well_count"],
                            "capex_scope": r.capex_scope,
                        },
                        "escalation": step,
                    },
                )
            )
    except (LookupError, ValueError) as error:
        return _no_range(
            element, f"register rows cannot be restated to {TARGET_YEAR}: {error}"
        )
    values = [r["value"] for r in source_rows]
    intervals = [(v, v) for v in values]
    span = _span(intervals, values)
    element.update(
        status=RANGE,
        range=span
        | {
            "unit": element["rate_unit"],
            "n_rows": len(values),
            "n_sources": len(values),
        },
        scaled_range=_scaled(span, wells, 1.0),
        source_rows=source_rows,
    )
    if quote is not None:
        if quote_2026 is None:
            quote["position"] = None
            quote["not_compared"] = quote_reason
        else:
            quote["position"] = _position(quote_2026 / wells, span, intervals)
    return element


def _opex_element(scope: dict, reference: Reference) -> dict:
    quote = dict(scope["quotes"]["opex_per_boe"])
    element = {
        "element": "opex_per_boe",
        "dataset": "field_opex",
        "rate_unit": f"{quote['currency']}/boe (each row in its own money year)",
        "selection": {
            "unit": "per_boe",
            "currency": quote["currency"],
            "cost_scope": quote["cost_scope"],
            "price_basis": "nominal",
        },
        "basis": "Published field, hub or basin operating cost per boe; not restated, "
        "because no operating-cost index is held.",
        "quote": quote,
    }
    if reference.opex is None:
        return _no_range(
            element,
            "OPEX dataset unavailable: " + reference.datasets["field_opex"]["reason"],
        )
    rows = field_opex.select(
        reference.opex,
        unit="per_boe",
        currency=quote["currency"],
        cost_scope=quote["cost_scope"],
        price_basis="nominal",
    )
    pending = [
        r["OBSERVATION_ID"]
        for r in reference.opex
        if r["PROVENANCE"] == "todo" and r["UNIT"] == "per_boe"
    ]
    sources = {r["SOURCE_URL"] for r in rows}
    if len(sources) < MIN_SOURCES:
        return _no_range(
            element,
            f"{len(rows)} valued OPEX row(s) from {len(sources)} source(s); "
            f"{MIN_SOURCES} independent sources needed",
            pending,
        )
    source_rows, intervals, points = [], [], []
    for r in rows:
        value = float(r["OPEX_VALUE"]) if r["OPEX_VALUE"] else None
        low = float(r["OPEX_LOW"]) if r["OPEX_LOW"] else None
        high = float(r["OPEX_HIGH"]) if r["OPEX_HIGH"] else None
        if value is not None and low is None:
            intervals.append((value, value))
            points.append(value)
        else:
            intervals.append((low, high))
        source_rows.append(
            {
                "dataset": "field_opex",
                "id": r["OBSERVATION_ID"],
                "field": r["FIELD"],
                "region": r["REGION"],
                "year": int(r["YEAR"]),
                "published": {
                    "value": value,
                    "low": low,
                    "high": high,
                    "currency": r["CURRENCY"],
                    "money_year": int(r["MONEY_YEAR"]),
                },
                "asset_scope": r["ASSET_SCOPE"],
                "cost_scope": r["COST_SCOPE"],
                "source_title": r["SOURCE_TITLE"],
                "source_url": r["SOURCE_URL"],
                "page_reference": r["PAGE_REFERENCE"],
                "confidence": r["CONFIDENCE"],
                "notes": r["NOTES"],
            }
        )
    span = _span(intervals, points)
    years = sorted({r["published"]["money_year"] for r in source_rows})
    element.update(
        status=RANGE,
        range=span
        | {
            "unit": element["rate_unit"],
            "n_rows": len(rows),
            "n_sources": len(sources),
            "money_years": years,
        },
        scaled_range=None,
        source_rows=source_rows,
    )
    if pending:
        element["pending_sources"] = pending
    quote["position"] = _position(quote["value"], span, intervals)
    if years != [quote["money_year"]]:
        quote["caveat"] = "quote and rows are in different money years; not restated"
    return element


def _quantity_check(key: str, scope: dict, reference: Reference) -> dict:
    attr = REGISTER_QUANTITIES[key]
    value = scope["quantities"][key]
    check = {
        "quantity": key,
        "value": value,
        "dataset": "sanctioned_register",
        "register_column": attr,
        "selection": {"development_type": scope.get("development_type")},
    }
    rows, reason = _register_rows(scope, reference)
    if rows is None:
        return check | {
            "status": NO_RANGE,
            "reason": reason,
            "range": None,
            "position": None,
        }
    held = [r for r in rows if r.quantities.get(attr) is not None]
    if len(held) < MIN_SOURCES:
        return check | {
            "status": NO_RANGE,
            "reason": f"{len(held)} register project(s) state {attr}; {MIN_SOURCES} needed",
            "range": None,
            "position": None,
        }
    values = [r.quantities[attr] for r in held]
    intervals = [(v, v) for v in values]
    span = _span(intervals, values)
    return check | {
        "status": RANGE,
        "range": span | {"n_rows": len(values)},
        "position": _position(value, span, intervals),
        "source_rows": [_register_source(r, r.quantities[attr]) for r in held],
    }


def cross_check(
    scope: dict, reference: Reference | None = None, *, root: Path | str = "."
) -> dict:
    """Compare a scope's quantities and quotes with the held reference ranges.

    Every range lists its source rows. An element without enough independent
    valued rows returns ``status: "no reference range"`` with the reason; no
    value is estimated. Element ranges overlap (a SURF EPCI rate carries risers
    and umbilicals; a tree rate carries manifolds) and are never summed.
    """
    scope = _validate(scope)
    if reference is None:
        reference = load_reference(root)
    restate = _Restater(reference.escalator)
    quantities = scope.get("quantities", {})
    quotes = scope.get("quotes", {})
    elements = [
        _unit_rate_element(key, scope, reference, restate)
        for key in UNIT_RATE_ELEMENTS
        if quantities.get(key) or key in quotes
    ]
    if "wells" in quantities or "project_capex" in quotes:
        elements.append(_project_capex_element(scope, reference, restate))
    if "opex_per_boe" in quotes:
        elements.append(_opex_element(scope, reference))
    checks = [
        _quantity_check(key, scope, reference)
        for key in REGISTER_QUANTITIES
        if key in quantities
    ]
    return {
        "schema_version": SCHEMA_VERSION,
        "scope": {
            k: scope[k]
            for k in (
                *CONTEXT_KEYS,
                "water_depth_m",
                "fid_year",
                "award_year",
                "invented",
            )
            if k in scope
        },
        "money_basis": {
            "currency": "USD",
            "money_year": TARGET_YEAR,
            "method": "worldenergydata.cost.escalation.CostEscalator.factor(public_only=True)",
            "index_table": str(INDICES),
            "note": "Each source row is restated from its own money year; the factor "
            "and index path are on the row. OPEX rows are not restated.",
        },
        "elements": elements,
        "quantity_checks": checks,
        "summary": {
            "with_range": [e["element"] for e in elements if e["status"] == RANGE],
            "no_reference_range": [
                e["element"] for e in elements if e["status"] == NO_RANGE
            ],
            "quantities_with_range": [
                c["quantity"] for c in checks if c["status"] == RANGE
            ],
            "quantities_without_range": [
                c["quantity"] for c in checks if c["status"] == NO_RANGE
            ],
        },
        "datasets": reference.datasets,
        "limitations": [
            (
                "Element ranges overlap and are never summed: a SURF EPCI per-km rate "
                "carries risers and umbilicals, a tree rate carries manifolds and controls."
            ),
            (
                "Ranges are spans of published figures and bounds; P10/P50/P90 are given "
                f"only where at least {MIN_FOR_PERCENTILES} point values exist."
            ),
            (
                "Region, water depth and host type are recorded but are not matching keys; "
                "each source row carries its region for the reader to judge."
            ),
            "Register rows are matched on development_type only.",
            "No exchange rate is applied; non-USD rows and quotes are not compared.",
        ],
    }
