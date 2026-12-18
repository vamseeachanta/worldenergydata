# ABOUTME: BP Gulf of America valuation model: hub profiles, cash flows, cases.
# ABOUTME: Reads only files under data/economics/bp_gulf/ plus the ABEX table.
"""Hub-by-hub valuation of BP's Gulf of America business from public data."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from scipy.optimize import brentq

from worldenergydata.economics.field_valuation import (
    CashFlow,
    after_tax_cash_flow,
    annual_average_rates,
    decline_offset_programme,
    economic_life,
    fit_normalised_decline,
    internal_rate_of_return,
    mid_year_npv,
    programme_rate,
    ramp_plateau_decline,
    single_well_response,
)

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data" / "economics" / "bp_gulf"
OPERATED = ["Thunder Horse", "Mad Dog + Argos", "Atlantis", "Na Kika"]
NON_OPERATED = ["Mars-Ursa", "Great White"]
NEW_HUBS = ["Kaskida", "Tiber-Guadalupe"]
FIRST_YEAR = 2027
MMBBL = 1e6


def load_yaml(name: str) -> dict:
    return yaml.safe_load((DATA / name).read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def load_leases() -> pd.DataFrame:
    table = pd.read_csv(DATA / "leases.csv", dtype={"lease": str})
    table["wi"] = table.bp_wi_pct / 100.0
    table["nri"] = table.wi * (1.0 - table.royalty_pct / 100.0)
    return table.set_index("lease")


@lru_cache(maxsize=1)
def load_production() -> pd.DataFrame:
    table = pd.read_csv(
        DATA / "well_month.csv.gz", dtype={"month": str, "api12": str, "lease": str}
    )
    leases = load_leases()
    table["wi"] = table.lease.map(leases.wi)
    table["nri"] = table.lease.map(leases.nri)
    table["date"] = pd.to_datetime(table.month, format="%Y%m")
    table["days"] = table.date.dt.days_in_month
    return table


def annual_net(year: int) -> pd.DataFrame:
    """BP net-of-royalty oil (mb/d) and wet gas (MMcf/d) by hub for a calendar year."""
    table = load_production()
    rows = table[table.date.dt.year == year]
    days = rows.drop_duplicates("month").days.sum()
    out = pd.DataFrame(
        {
            "oil_mbd": (rows.oil_bbl * rows.nri).groupby(rows.hub).sum() / days / 1e3,
            "wet_gas_mmcfd": (rows.gas_mcf * rows.nri).groupby(rows.hub).sum()
            / days
            / 1e3,
        }
    )
    return out


def first_oil(table: pd.DataFrame) -> pd.Series:
    return table[table.oil_bbl > 0].groupby("api12").date.min()


def cohort_points(
    hub: str, cohort_years, last_year: int | None = None
) -> tuple[np.ndarray, np.ndarray]:
    """Monthly (time, ratio) points for wells already on line at each cohort year.

    Ratio is the cohort's rate over its average in the cohort year; time runs
    from the middle of that year, so every point lies at least six months on.
    Data after *last_year* are ignored, which is what a hindcast needs.
    """
    table = load_production()
    table = table[table.hub == hub]
    if last_year is not None:
        table = table[table.date.dt.year <= last_year]
    start = first_oil(table)
    times, ratios = [], []
    for year in cohort_years:
        wells = start.index[start < pd.Timestamp(year, 1, 1)]
        rows = table[table.api12.isin(wells)]
        rate = rows.groupby("date").oil_bbl.sum() / rows.groupby("date").days.first()
        base = rate[rate.index.year == year].mean()
        later = rate[rate.index.year > year]
        if not (base > 0) or not len(later):
            continue
        times.append(
            (
                later.index.year + (later.index.month - 0.5) / 12.0 - (year + 0.5)
            ).to_numpy()
        )
        ratios.append((later / base).to_numpy())
    if not times:
        raise ValueError(f"{hub}: no cohort with later production")
    return np.concatenate(times), np.concatenate(ratios)


def rate_on_line(
    rows: pd.DataFrame, start: pd.Series, first: pd.Timestamp, last: pd.Timestamp
) -> float:
    """Sum of each well's average rate since the later of *first* and its first oil.

    A plain period average counts a well that started in the last month at a
    twelfth of its rate; this counts it at the rate it is actually making.
    Shut-in time after first oil stays in, so normal downtime is kept.
    """
    window = rows[(rows.date >= first) & (rows.date <= last)]
    volume = window.groupby("api12").oil_bbl.sum()
    end = last + pd.offsets.MonthEnd(0) + pd.Timedelta(days=1)
    begin = start.reindex(volume.index).clip(lower=first)
    days = (end - begin).dt.days
    return float((volume / days).where(volume > 0, 0.0).sum())


def current_rate(hub: str) -> float:
    """Gross bbl/d of wells on line over the last twelve months of data."""
    rows = load_production()
    rows = rows[rows.hub == hub]
    last = rows.date.max()
    return rate_on_line(rows, first_oil(rows), last - pd.DateOffset(months=11), last)


def hindcast(split: int, factor: float = 1.0) -> dict[str, tuple[float, float]]:
    """Forecast against actual oil (MMbbl) after *split* for wells on line by then.

    Only data to the end of *split* enter the fit: cohorts of the preceding
    eight years, exponential decline, started from the split-year rate.
    """
    table = load_production()
    last = table.date.max()
    out = {}
    for hub in OPERATED + NON_OPERATED:
        fit = fit_normalised_decline(
            *cohort_points(hub, range(split - 8, split - 1), split), b=0.0
        )
        rows = table[table.hub == hub]
        start = first_oil(rows)
        rows = rows[rows.api12.isin(start.index[start < pd.Timestamp(split + 1, 1, 1)])]
        rate = rate_on_line(
            rows, start, pd.Timestamp(split, 1, 1), pd.Timestamp(split, 12, 1)
        )
        years = last.year - split
        days = np.full(years, 365.0)
        days[-1] = (
            rows[rows.date.dt.year == last.year].drop_duplicates("month").days.sum()
        )
        forecast = annual_average_rates(
            rate, fit.nominal_decline * factor, 0.0, 0.5, years
        )
        out[hub] = (
            float((forecast * days).sum() / MMBBL),
            float(rows[rows.date.dt.year > split].oil_bbl.sum() / MMBBL),
        )
    return out


@lru_cache(maxsize=1)
def hindcast_factor() -> float:
    """Single multiplier on Di that makes pooled hindcast volume match actual."""
    splits = load_yaml("assumptions.yml")["decline"]["hindcast_splits"]

    def error(factor: float) -> float:
        pairs = [v for s in splits for v in hindcast(s, factor).values()]
        return sum(p[0] for p in pairs) / sum(p[1] for p in pairs) - 1.0

    return float(brentq(error, 0.25, 5.0))


@lru_cache(maxsize=1)
def boem_reserves() -> pd.DataFrame:
    """BOEM oil estimates by hub and vintage, MMbbl gross."""
    table = pd.read_csv(DATA / "boem_field_reserves.csv")
    columns = ["original_oil_bbl", "cum_oil_bbl", "remaining_oil_bbl"]
    return table.groupby(["hub", "year"])[columns].sum() / MMBBL


def boem_remaining_now(hub: str) -> float:
    """Latest BOEM remaining oil less production since, MMbbl gross at the last data month."""
    table = load_production()
    vintage = boem_reserves().loc[hub]
    year = int(vintage.index.max())
    since = (
        table[(table.hub == hub) & (table.date.dt.year > year)].oil_bbl.sum() / MMBBL
    )
    return float(vintage.loc[year, "remaining_oil_bbl"] - since)


def new_well_points(window) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray]]:
    """Pooled decline of wells started in *window*, and first-year rates by hub."""
    table = load_production()
    last = table.date.max()
    low, high = pd.Timestamp(window[0]), pd.Timestamp(window[1])
    times, ratios, first_year = [], [], {}
    cohort_sum: dict[int, list[float]] = {}
    for hub in OPERATED + NON_OPERATED:
        rows = table[table.hub == hub]
        start = first_oil(rows)
        rates = []
        for api, begin in start[(start >= low) & (start <= high)].items():
            well = rows[rows.api12 == api].groupby("date").oil_bbl.sum()
            month = (well.index.year - begin.year) * 12 + well.index.month - begin.month
            span = (last.year - begin.year) * 12 + last.month - begin.month
            series = np.zeros(span + 1)
            series[month] = well.to_numpy()
            if span < 12:
                continue
            base = series[1:13].sum() / 365.0  # skip the part month of start-up
            rates.append(base)
            for year in range(1, (span - 1) // 12 + 1):
                block = series[1 + 12 * (year - 1) : 13 + 12 * (year - 1)]
                if len(block) == 12:
                    cohort_sum.setdefault(year, []).append(
                        (block.sum() / 365.0, base, api)
                    )
        first_year[hub] = np.array(rates)
    # Ratio of sums at each age, over the wells old enough to have that age.
    for year, values in cohort_sum.items():
        if len(values) >= 10:
            times.append(year - 1.0)
            ratios.append(sum(v[0] for v in values) / sum(v[1] for v in values))
    return np.array(times), np.array(ratios), first_year


@lru_cache(maxsize=1)
def fits() -> dict:
    """Decline of existing wells by hub (one shared b) and of new wells."""
    settings = load_yaml("assumptions.yml")
    years = settings["decline"]["cohort_years"]
    hubs = OPERATED + NON_OPERATED
    points = {hub: cohort_points(hub, years) for hub in hubs}

    def total_error(b: float) -> float:
        return sum(fit_normalised_decline(*points[h], b=b).robust_cost for h in hubs)

    grid = np.arange(0.0, 1.01, 0.05)
    shared_b = float(grid[int(np.argmin([total_error(b) for b in grid]))])
    hyperbolic = {h: fit_normalised_decline(*points[h], b=shared_b) for h in hubs}
    middle_b = settings["decline"]["b_mid_case"]
    existing = {h: fit_normalised_decline(*points[h], b=middle_b) for h in hubs}

    age, ratio, first_year = new_well_points(settings["decline"]["new_well_window"])
    new_wells = fit_normalised_decline(age, ratio, b=middle_b)
    new_wells_hyperbolic = fit_normalised_decline(age, ratio)
    # Cohort spread: the same fit on each cohort year alone, b held.
    spread = {
        h: [
            fit_normalised_decline(*cohort_points(h, [y]), b=middle_b).nominal_decline
            for y in years
        ]
        for h in hubs
    }
    table = load_production()
    low, high = (pd.Timestamp(x) for x in settings["drilling"]["pace_window"])
    pace = {}
    for hub in hubs:
        start = first_oil(table[table.hub == hub])
        months = (high.year - low.year) * 12 + high.month - low.month + 1
        pace[hub] = float(((start >= low) & (start <= high)).sum() / (months / 12.0))
    return {
        "shared_b": shared_b,
        "existing": existing,
        "hyperbolic": hyperbolic,
        "new_wells_hyperbolic": new_wells_hyperbolic,
        "points": points,
        "new_wells": new_wells,
        "new_well_age": age,
        "new_well_ratio": ratio,
        "first_year_rate": {h: float(np.mean(v)) for h, v in first_year.items()},
        "first_year_count": {h: len(v) for h, v in first_year.items()},
        "pace": pace,
        "spread": spread,
    }


@lru_cache(maxsize=1)
def abandonment_gross() -> dict[str, float]:
    """BSEE P50 lease estimates (installed, proposed and clearance) by hub, USD million."""
    settings = load_yaml("assumptions.yml")["abandonment"]
    table = pd.read_csv(ROOT / settings["source_file"], low_memory=False)
    table = table[table.PERCENTILE == settings["percentile"]]
    leases = load_leases()
    estimate = table.groupby("ASSET_OR_LEASE").ESTIMATE_USD_MM.sum()
    shares = leases[leases.hub.isin(OPERATED + NON_OPERATED)]
    return {
        h: float(estimate.reindex(g.index).fillna(0).sum())
        for h, g in shares.groupby("hub")
    }


@dataclass
class Case:
    """Switches a sensitivity can change; defaults are the mid case."""

    brent: float = 70.0
    henry_hub: float = 3.5
    decline_factor: float = 1.0
    opex_factor: float = 1.0
    capex_factor: float = 1.0
    recoverable_factor: float = 1.0
    delay_years: int = 0
    other_cash_cost: float | None = None
    drilling: bool = True
    volumes: str = (
        "mid"  # "mid", "booked" (BOEM remaining, no drilling) or "high" (hyperbolic)
    )
    full_cycle: bool = False
    tax_rate: float | None = None
    settings: dict = field(
        default_factory=lambda: deepcopy(load_yaml("assumptions.yml"))
    )


@dataclass
class HubResult:
    name: str
    years: np.ndarray
    gross_oil_bopd: np.ndarray
    net_oil_bopd: np.ndarray
    net_boed: np.ndarray
    cash: CashFlow
    wells: np.ndarray
    existing_net_boed: np.ndarray
    life: int

    @property
    def net_mmboe(self) -> float:
        return float(self.net_boed.sum() * 365.0 / MMBBL)

    def npv(self, rate: float) -> float:
        return mid_year_npv(self.cash.net, rate, self.years[0] - FIRST_YEAR)


def realised(case: Case) -> tuple[float, float, float]:
    """Crude USD/bbl, wet-gas USD/Mcf (with its liquids) and boe per wet Mcf."""
    r = case.settings["realisation"]
    crude = case.brent + r["crude_less_brent"]
    gas = (
        r["sales_fraction_wet_gas"] * r["gas_to_henry_hub"] * case.henry_hub
        + r["ngl_bbl_per_wet_mcf"] * r["ngl_to_brent"] * case.brent
    )
    boe = (
        r["sales_fraction_wet_gas"] * r["boe_per_mcf_sales"] + r["ngl_bbl_per_wet_mcf"]
    )
    return crude, gas, boe


def unit_cash_cost(case: Case) -> float:
    o = case.settings["operating_cost"]
    other = (
        o["other_cash_cost_usd_per_boe"]
        if case.other_cash_cost is None
        else case.other_cash_cost
    )
    return (o["unit_cost_usd_per_boe"] + other) * case.opex_factor


def finish(
    name,
    years,
    gross,
    wells,
    existing_boed,
    net_oil,
    net_gas,
    capex,
    abandonment,
    case,
    base_boed,
    tariff=0.0,
    sustaining=0.0,
    host_cost=None,
) -> HubResult:
    """Costs, economic cut-off, abandonment and tax common to every hub."""
    crude, gas, boe = realised(case)
    boed = net_oil + net_gas * boe
    annual = 365.0 / MMBBL
    revenue = (net_oil * (crude - tariff) + net_gas * gas) * annual
    fixed = case.settings["operating_cost"]["fixed_fraction"]
    unit = unit_cash_cost(case)
    if host_cost is None:
        host_cost = fixed * unit * base_boed * annual
    opex = np.where(boed > 0, host_cost, 0.0) + (1 - fixed) * unit * boed * annual
    capex = (capex + sustaining * boed * annual) * case.capex_factor
    life = economic_life(revenue, opex)
    mask = np.arange(len(years)) < life
    plug = np.zeros(len(years))
    spread = case.settings["abandonment"]["years"]
    for k in range(spread):
        plug[min(life + k, len(years) - 1)] += abandonment * case.capex_factor / spread
    tax = case.settings["tax"]
    rate = tax["federal_rate"] if case.tax_rate is None else case.tax_rate
    cash = after_tax_cash_flow(
        revenue * mask,
        opex * mask,
        capex * mask,
        plug,
        rate,
        tax["expensed_fraction"],
        tax["amortisation_years"],
    )
    return HubResult(
        name,
        years,
        gross * mask,
        net_oil * mask,
        boed * mask,
        cash,
        wells * mask,
        existing_boed * mask,
        life,
    )


def booked_decline(gross: float, remaining_mmbbl: float) -> float:
    """Exponential decline that produces exactly *remaining_mmbbl* from *gross* bbl/d."""
    return gross * 365.0 / (remaining_mmbbl * MMBBL)


def producing_hub(hub: str, case: Case) -> HubResult:
    """Existing wells on their fitted decline plus infill wells that offset it."""
    s = case.settings
    n = s["valuation"]["horizon_years"]
    years = FIRST_YEAR + np.arange(n)
    table = load_production()
    table = table[table.hub == hub]
    last = table.date.max()
    trailing = table[table.date > last - pd.DateOffset(months=12)]
    gross = current_rate(hub)
    nri = float((trailing.oil_bbl * trailing.nri).sum() / trailing.oil_bbl.sum())
    wi = float((trailing.oil_bbl * trailing.wi).sum() / trailing.oil_bbl.sum())
    gas_ratio = float(
        (trailing.gas_mcf * trailing.nri).sum()
        / (trailing.oil_bbl * trailing.nri).sum()
    )

    # The starting rate sits at the middle of the twelve months to the last month.
    data_end = last.year + last.month / 12.0
    start = FIRST_YEAR - (data_end - 0.5)
    f = fits()
    d = s["drilling"]
    hold, stop = d["hold_until"], d["taper_to_zero"]
    weight = np.clip((stop - years) / (stop - hold), 0.0, 1.0)
    floor = 0.0
    if case.volumes == "booked":
        rate = booked_decline(gross, boem_remaining_now(hub)) * case.decline_factor
        existing = annual_average_rates(gross, rate, 0.0, FIRST_YEAR - data_end, n)
        response, limit = np.zeros(n), np.zeros(n)
    else:
        if case.volumes == "high":
            fit, well = f["hyperbolic"][hub], f["new_wells_hyperbolic"]
            scale = case.decline_factor
            floor = s["decline"]["terminal_decline_high_case"] * scale
        elif case.volumes == "mid":
            fit, well = f["existing"][hub], f["new_wells"]
            scale = case.decline_factor * hindcast_factor()
        else:
            raise ValueError(f"unknown volume case {case.volumes!r}")
        existing = annual_average_rates(
            gross, fit.nominal_decline * scale, fit.b, start, n, floor
        )
        # New wells are measured directly, so the hindcast factor does not apply.
        response = single_well_response(
            f["first_year_rate"][hub],
            well.nominal_decline * case.decline_factor,
            well.b,
            n,
            floor,
        )
        limit = f["pace"][hub] * weight if case.drilling else np.zeros(n)
    wells = (
        decline_offset_programme(existing, gross, limit, response)
        if limit.any()
        else np.zeros(n)
    )
    total = existing + programme_rate(wells, response)
    _, _, boe = realised(case)
    factor = nri * (1 + gas_ratio * boe)
    return finish(
        hub,
        years,
        total,
        wells,
        existing * factor,
        total * nri,
        total * nri * gas_ratio,
        wells * d["well_cost_musd"] * wi,
        abandonment_gross()[hub] * wi,
        case,
        gross * factor,
    )


def new_hub(hub: str, case: Case) -> HubResult:
    """Sanctioned phase-one development; point-forward unless ``full_cycle``.

    The recoverable volume is an input here, so ``decline_factor`` is not used.
    """
    s = case.settings
    h, c = s["new_hubs"][hub], s["new_hubs"]["common"]
    n = s["valuation"]["horizon_years"]
    phasing = {int(k): v for k, v in h["capex_phasing"].items()}
    begin = min(phasing) if case.full_cycle else FIRST_YEAR
    years = np.arange(begin, FIRST_YEAR + n)
    _, _, boe_factor = realised(case)
    gas_mcf_per_bbl = c["gas_scf_per_bbl"] / 1000.0
    boe_per_bbl = 1 + gas_mcf_per_bbl * boe_factor
    oil = h["recoverable_mmboe"] * case.recoverable_factor * MMBBL / boe_per_bbl
    start = h["first_oil"] + case.delay_years
    offset = int(start) - begin
    profile = ramp_plateau_decline(
        oil,
        c["oil_capacity_bopd"] * c["uptime"],
        c["first_year_fraction"],
        c["ramp_fraction"],
        c["decline"],
        36,
    )
    gross = np.zeros(len(years))
    keep = min(len(profile), len(years) - offset)
    gross[offset : offset + keep] = profile[:keep]
    # A delay moves oil only: the money is still spent on the original schedule.
    capex = np.array([phasing.get(int(y), 0.0) for y in years]) * h["capex_musd"]
    net_share = c["bp_interest"] * (1 - c["royalty"])
    net_oil = gross * net_share
    peak = c["oil_capacity_bopd"] * c["uptime"] * net_share * boe_per_bbl
    return finish(
        hub,
        years,
        gross,
        np.zeros(len(years)),
        np.zeros(len(years)),
        net_oil,
        net_oil * gas_mcf_per_bbl,
        capex * c["bp_interest"],
        s["abandonment"]["new_hub_musd"],
        case,
        peak,
        c["export_tariff_usd_per_bbl"],
        c["sustaining_capex_usd_per_boe"],
        c["fixed_cost_musd_per_year"] * case.opex_factor,
    )


def run(case: Case) -> dict[str, HubResult]:
    out = {h: producing_hub(h, case) for h in OPERATED + NON_OPERATED}
    out.update({h: new_hub(h, case) for h in NEW_HUBS})
    return out


def group_npv(results: dict[str, HubResult], names, rate: float = 0.10) -> float:
    return sum(results[n].npv(rate) for n in names)


def breakeven_brent(hub: str, target_rate: float, **changes) -> float:
    """Flat Brent at which the hub's NPV at *target_rate* is zero (gas at 5% of Brent)."""

    def value(brent: float) -> float:
        case = Case(brent=brent, henry_hub=brent / 20.0, **changes)
        result = new_hub(hub, case) if hub in NEW_HUBS else producing_hub(hub, case)
        return mid_year_npv(result.cash.net, target_rate)

    return float(brentq(value, 10.0, 300.0))


def full_cycle_irr(hub: str, **changes) -> float | None:
    return internal_rate_of_return(
        new_hub(hub, Case(full_cycle=True, **changes)).cash.net
    )


def follow_on_phase(hub: str, case: Case) -> tuple[float, float]:
    """NPV10 (valuation date) and net MMboe of one further phase through the same host.

    Illustration only: variable cost, tariff and sustaining capex apply, host
    fixed cost does not.
    """
    s = case.settings
    f, c = s["follow_on_phase"], s["new_hubs"]["common"]
    h = s["new_hubs"][hub]
    crude, gas, boe = realised(case)
    ratio = c["gas_scf_per_bbl"] / 1000.0
    boe_per_bbl = 1 + ratio * boe
    oil = (
        h["recoverable_mmboe"] * f["volume_fraction_of_phase_one"] * MMBBL / boe_per_bbl
    )
    start = int(h["first_oil"] + f["years_after_first_oil"])
    gross = ramp_plateau_decline(
        oil, f["peak_oil_bopd"], 1.0, c["ramp_fraction"], c["decline"], 35
    )
    years = np.arange(start - 3, start + 35)
    net = np.concatenate([np.zeros(3), gross]) * c["bp_interest"] * (1 - c["royalty"])
    annual = 365.0 / MMBBL
    boed = net * boe_per_bbl
    revenue = net * (crude - c["export_tariff_usd_per_bbl"] + ratio * gas) * annual
    unit = (1 - s["operating_cost"]["fixed_fraction"]) * unit_cash_cost(case)
    capex = boed * annual * c["sustaining_capex_usd_per_boe"]
    capex[:3] += h["capex_musd"] * f["capex_fraction_of_phase_one"] / 3.0
    tax = s["tax"]
    cash = after_tax_cash_flow(
        revenue,
        unit * boed * annual,
        capex,
        np.zeros(len(years)),
        tax["federal_rate"],
        tax["expensed_fraction"],
        tax["amortisation_years"],
    )
    return mid_year_npv(cash.net, 0.10, years[0] - FIRST_YEAR), float(
        boed.sum() * annual
    )
