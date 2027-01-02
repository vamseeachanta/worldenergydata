# ABOUTME: Per-well economics engine (issue #849) — rig-day proxy construction
# ABOUTME: cost, benchmark revenue verbatim, coverage matrix with honest states.
"""Per-well economics for the well life-cycle timeline pages.

Turns observed well quantities into defensible proxy estimates:

- construction cost = rig-days x day-rate (``RegionalCostLoader``, the
  ``day_rates.yml`` database) — rig-days come SOLELY from the well facts
  record, never from benchmark calendar spans;
- revenue = the benchmark's ``est_revenue_mm`` verbatim (gross, BSEE monthly
  production x EIA WTI monthly) — never recomputed;
- gross-revenue coverage (indicative, upper bound) — degraded or suppressed
  per an explicit state matrix; no number is ever fabricated.

All monetary policy lives in ``config/well_economics.yml`` and
``config/analysis/cost_data/day_rates.yml``; this module holds no rates.
"""

from __future__ import annotations

import csv
import json
import math
from dataclasses import dataclass, field
from datetime import date
from numbers import Real
from pathlib import Path

import numpy as np
import yaml

from worldenergydata.bsee.analysis.cost.models import (
    ActivityType,
    WaterDepthBand,
    classify_water_depth_band,
)
from worldenergydata.field_development.phase_norms import BASIS_DAYS, load_config

SCHEMA_VERSION = "1.0"
FT_TO_M = 0.3048

USD_PER_MM = 1_000_000


@dataclass(frozen=True)
class RateCell:
    activity: str
    band: str
    year_requested: int
    year_used: int
    usd_per_day: float
    rate_status: str  # exact | clamped
    vintage_fallback: str  # spud_year | first_oil_year | td_year_early_biased
    hpht_applied: bool


@dataclass(frozen=True)
class WellEconomics:
    drill_cost_usd: float | None
    completion_cost_usd: float | None
    construction_cost_usd: float | None
    rate_cells: list[RateCell]
    revenue_mm_usd: float | None
    revenue_flag: str | None
    revenue_source: str
    coverage_ratio: float | None
    coverage_status: str  # indicative | degraded | suppressed
    coverage_reason: str | None
    status: str
    notes: list[str] = field(default_factory=list)

    def to_json(self) -> dict:
        def mm(v):
            return None if v is None else round(v / USD_PER_MM, 2)

        return {
            "schema_version": SCHEMA_VERSION,
            "drill_cost_mm_usd": mm(self.drill_cost_usd),
            "completion_cost_mm_usd": mm(self.completion_cost_usd),
            "construction_cost_mm_usd": mm(self.construction_cost_usd),
            "rate_cells": [
                {
                    "activity": c.activity,
                    "band": c.band,
                    "year_requested": c.year_requested,
                    "year_used": c.year_used,
                    "usd_per_day": c.usd_per_day,
                    "rate_status": c.rate_status,
                    "vintage_fallback": c.vintage_fallback,
                    "hpht_applied": c.hpht_applied,
                }
                for c in self.rate_cells
            ],
            "revenue_mm_usd": self.revenue_mm_usd,
            "revenue_flag": self.revenue_flag,
            "revenue_source": self.revenue_source,
            "coverage_ratio": (
                None if self.coverage_ratio is None else round(self.coverage_ratio, 1)
            ),
            "coverage_status": self.coverage_status,
            "coverage_reason": self.coverage_reason,
            "status": self.status,
            "notes": list(self.notes),
        }


REVENUE_SOURCE = "gross · BSEE monthly production × EIA WTI monthly (benchmark)"

NOMINAL_NOTE = (
    "Nominal-USD proxy: day rates are nominal per-vintage-year; revenue is "
    "nominal realized; the coverage ratio mixes vintages and excludes "
    "royalty (~18.75%), working interest, services, mob/demob, opex, "
    "facilities, P&A and discounting — an indicative upper bound only."
)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def water_depth_band_from_ft(depth_ft: float) -> WaterDepthBand:
    """Classify water depth given FEET (the classifier itself takes metres)."""
    return classify_water_depth_band(depth_ft * FT_TO_M)


def rate_db_year_range(rates_dir: str | Path) -> tuple[int, int]:
    """Derive the (min, max) indexed year across all cells of day_rates.yml.

    No hardcoded years: the range comes from the database itself so a future
    #844 refresh widens the clamp window automatically.
    """
    with open(Path(rates_dir) / "day_rates.yml") as fh:
        doc = yaml.safe_load(fh)
    years: set[int] = set()

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if isinstance(k, int) or (isinstance(k, str) and str(k).isdigit()):
                    years.add(int(k))
                else:
                    walk(v)

    walk(doc.get("regions", {}))
    if not years:
        raise ValueError(f"no year-indexed rates found under {rates_dir}")
    return min(years), max(years)


def _year_of(datestr) -> int | None:
    if not datestr:
        return None
    try:
        return int(str(datestr)[:4])
    except ValueError:
        return None


def _finite_number(value) -> bool:
    """True for a finite real number.

    Accepted: Python ``int`` and ``float``, NumPy integer and floating scalars
    (``np.int32`` included) and other ``numbers.Real`` values. Refused:
    booleans (NumPy included), ``np.timedelta64`` (NumPy registers it as an
    integer), NaN, infinity, None, masked entries, ``Decimal``, complex,
    date, time, timedelta and text values.
    """
    return (
        isinstance(value, Real)
        and not isinstance(value, (bool, np.bool_, np.timedelta64))
        and math.isfinite(value)
    )


def _rig_days(well: dict, key: str) -> float | None:
    """Rig-day count for one activity, or None when the count is unknown.

    A missing key or None (``build_wells_facts.py`` writes None for blank,
    NaN and infinite source cells) is unknown, not zero. An explicit 0 means
    the activity did not happen. Any other value must pass
    :func:`_finite_number` and be nonnegative, or ValueError is raised.
    """
    value = well.get(key)
    if value is None:
        return None
    if not _finite_number(value) or value < 0:
        raise ValueError(f"{key} must be a finite nonnegative number")
    return value


def load_revenue_map(csv_path: str | Path) -> dict[str, tuple[float, str]]:
    """api12 -> (est_revenue_mm, revenue_flag), string-keyed.

    Uses the csv module (strings in) so the api12 int64-dtype join hazard
    cannot occur.

    A blank revenue is left out (the well is reported as suppressed). A revenue
    that is present but not a number ("1,234", "n/a"), or a repeated api12 with
    a different value, raises: either would drop or replace a well silently.
    """
    out: dict[str, tuple[float, str]] = {}
    with open(csv_path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        missing = {"api12", "est_revenue_mm"} - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f"{csv_path}: missing column(s) {sorted(missing)}")
        for line, r in enumerate(reader, 2):
            if None in r:
                raise ValueError(f"{csv_path} line {line}: surplus CSV fields")
            api = (r.get("api12") or "").strip().zfill(12)
            raw = (r.get("est_revenue_mm") or "").strip()
            if not raw:
                continue
            if not api.strip("0"):
                raise ValueError(f"{csv_path} line {line}: revenue without an api12")
            try:
                mm = float(raw)
            except ValueError as exc:
                raise ValueError(
                    f"{csv_path} line {line}: est_revenue_mm {raw!r} is not a "
                    "number; text and thousands separators are not parsed"
                ) from exc
            if not math.isfinite(mm):
                raise ValueError(f"{csv_path} line {line}: nonfinite est_revenue_mm")
            entry = (mm, (r.get("revenue_flag") or "").strip())
            if out.get(api, entry) != entry:
                raise ValueError(
                    f"{csv_path} line {line}: api12 {api} repeats with a "
                    f"different revenue ({out[api]} vs {entry})"
                )
            out[api] = entry
    return out


NORM_DURATION_SOURCE = "td_minus_spud"
NORM_SUPPRESSED_REASON = (
    "norm medians are not on a TD-minus-spud calendar basis: the V30 "
    "DRILLING_DAYS column switches to WAR-union rig-days above 250 days (#1062)"
)


def norms_comparison(well: dict, field_id: str, norms_path: str | Path) -> dict:
    """Show #848 field and play drill-day medians; compare only like with like.

    The medians are always reported (``state`` ``ok``). A ``well_vs_*_pct``
    is added only when that median declares ``duration_source`` equal to
    :data:`NORM_DURATION_SOURCE`, the well's spud and TD dates are text that
    ``date.fromisoformat`` reads as a calendar date, and the positive span
    is at most the phase norm's ``max_days``. A median without that
    declaration (every median the current V30 build writes, see #1062) gets
    ``comparison_state`` ``suppressed`` and a reason instead of a percentage.

    Degrades to ``{"state": "pending"}`` on absent, malformed, or partial
    contract — never crashes, never fabricates. A median must pass
    :func:`_finite_number` and be positive; ``n`` must be a built-in
    positive ``int``.
    """
    p = Path(norms_path)
    if not p.exists():
        return {"state": "pending"}
    try:
        doc = json.loads(p.read_text())
        entry = next(
            e
            for e in doc["entries"]
            if e["field_id"] == field_id
            and e["metric_id"] == "drill_days_median"
            and e.get("field")
        )
        play = entry.get("play", {})
        metrics = {"field": entry["field"]}
        if play.get("status") == "ok":
            metrics["play"] = play["metric"]
        max_days = load_config()["max_days"]
        if not _finite_number(max_days) or max_days <= 0:
            return {"state": "pending"}
    except (
        ValueError,
        KeyError,
        StopIteration,
        TypeError,
        AttributeError,
        OSError,
        yaml.YAMLError,
    ):
        return {"state": "pending"}
    try:
        spud = date.fromisoformat(well.get("spud_date"))
        days = (date.fromisoformat(well.get("td_date")) - spud).days
    except (TypeError, ValueError):
        days = None

    out = {"state": "ok"}
    reason = None
    for side, metric in metrics.items():
        if not isinstance(metric, dict) or metric.get("basis") != BASIS_DAYS:
            return {"state": "pending"}
        median, n = metric.get("value"), metric.get("n")
        if not _finite_number(median) or median <= 0 or type(n) is not int or n <= 0:
            return {"state": "pending"}
        out[f"{side}_median"] = median
        out[f"{side}_n"] = n
        if days is not None and days > max_days:
            reason = f"well span exceeds the {max_days}-day phase norm limit"
        elif metric.get("duration_source") != NORM_DURATION_SOURCE:
            reason = NORM_SUPPRESSED_REASON
        elif days is not None and days > 0:
            out[f"well_vs_{side}_pct"] = round((days - median) / median * 100, 1)
    if reason:
        out["comparison_state"] = "suppressed"
        out["comparison_reason"] = reason
    return out


# ---------------------------------------------------------------------------
# core computation
# ---------------------------------------------------------------------------


def _rate_cell(
    loader,
    year_range: tuple[int, int],
    activity: ActivityType,
    band: WaterDepthBand,
    year_requested: int,
    vintage_fallback: str,
    hpht: bool,
    region: str,
) -> RateCell:
    lo, hi = year_range
    year_used = min(max(year_requested, lo), hi)
    usd = loader.get_day_rate(region, band, activity, year_used, hpht=hpht)
    return RateCell(
        activity=activity.value,
        band=band.value,
        year_requested=year_requested,
        year_used=year_used,
        usd_per_day=usd,
        rate_status="exact" if year_used == year_requested else "clamped",
        vintage_fallback=vintage_fallback,
        hpht_applied=hpht,
    )


def compute_well_economics(
    well: dict,
    field_ctx: dict,
    revenue: tuple[float, str] | None,
    loader,
    rates_dir: str | Path,
    cfg: dict,
) -> WellEconomics:
    """Compute the economics card payload for one well.

    ``revenue`` is a ``(est_revenue_mm, revenue_flag)`` tuple projected from
    the benchmark row — passing anything else raises (structural guard so
    benchmark calendar-day columns can never reach the cost path).
    """
    if revenue is not None and not (isinstance(revenue, tuple) and len(revenue) == 2):
        raise TypeError("revenue must be a (est_revenue_mm, revenue_flag) tuple")
    if revenue is not None and not _finite_number(revenue[0]):
        raise ValueError("revenue must be a finite number")

    region = cfg["region"]
    hpht = bool(cfg.get("hpht_fields", {}).get(field_ctx["id"], False))
    band = water_depth_band_from_ft(field_ctx["water_depth_ft"])
    year_range = rate_db_year_range(rates_dir)

    notes = [NOMINAL_NOTE]
    rate_cells: list[RateCell] = []

    drill_days = _rig_days(well, "drilling_rig_days")
    compl_days = _rig_days(well, "completion_rig_days")

    known = [d for d in (drill_days, compl_days) if d is not None]
    drill_cost = compl_cost = total_cost = None
    if any(d > 0 for d in known):
        spud_year = _year_of(well.get("spud_date"))
        if drill_days and spud_year:
            cell = _rate_cell(
                loader,
                year_range,
                ActivityType.DRILLING,
                band,
                spud_year,
                "spud_year",
                hpht,
                region,
            )
            rate_cells.append(cell)
            drill_cost = drill_days * cell.usd_per_day
        if compl_days:
            fo_year = _year_of(well.get("first_oil"))
            td_year = _year_of(well.get("td_date"))
            if fo_year:
                year, fb = fo_year, "first_oil_year"
            elif td_year:
                year, fb = td_year, "td_year_early_biased"
            else:
                year, fb = None, None
            if year:
                cell = _rate_cell(
                    loader,
                    year_range,
                    ActivityType.COMPLETION,
                    band,
                    year,
                    fb,
                    hpht,
                    region,
                )
                rate_cells.append(cell)
                compl_cost = compl_days * cell.usd_per_day
        # A total needs every activity known and, if it happened, priced.
        if (
            len(known) == 2
            and (not drill_days or drill_cost is not None)
            and (not compl_days or compl_cost is not None)
        ):
            total_cost = (drill_cost or 0) + (compl_cost or 0)

    rev_mm = rev_flag = None
    if revenue is not None:
        rev_mm, rev_flag = revenue

    # --- coverage matrix (plan r3) ---
    status = well.get("status") or "unknown"
    clean_flags = cfg.get("clean_revenue_flags", [""])
    producing = status in cfg.get("producing_statuses", ["producing"])
    clamped = any(c.rate_status == "clamped" for c in rate_cells)

    ratio = reason = None
    if total_cost is None:
        coverage = "suppressed"
        if not any(known):
            reason = "insufficient day data — no proxy cost"
        elif len(known) < 2:
            reason = "unknown rig-day count — incomplete proxy cost"
        else:
            reason = "missing activity vintage — incomplete proxy cost"
    elif rev_mm is None:
        coverage = "suppressed"
        reason = "no benchmark revenue row"
    elif not producing:
        coverage = "suppressed"
        reason = f"well status '{status}' — ratio not meaningful"
    else:
        ratio = rev_mm * USD_PER_MM / total_cost
        if clamped:
            coverage = "degraded"
            reason = "clamped-rate proxy (vintage outside rate DB range)"
        elif rev_flag not in clean_flags:
            coverage = "degraded"
            reason = f"revenue flagged '{rev_flag}'"
        else:
            coverage = "indicative"

    return WellEconomics(
        drill_cost_usd=drill_cost,
        completion_cost_usd=compl_cost,
        construction_cost_usd=total_cost,
        rate_cells=rate_cells,
        revenue_mm_usd=rev_mm,
        revenue_flag=rev_flag,
        revenue_source=REVENUE_SOURCE,
        coverage_ratio=ratio,
        coverage_status=coverage,
        coverage_reason=reason,
        status=status,
        notes=notes,
    )
