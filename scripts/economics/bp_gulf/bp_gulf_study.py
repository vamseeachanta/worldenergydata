#!/usr/bin/env python3
# ABOUTME: Runs the BP Gulf valuation and writes results.json, RESULTS.md and
# ABOUTME: the article figures. Offline; use --check to compare without writing.
"""Run every case of the BP Gulf of America study.

python scripts/economics/bp_gulf/bp_gulf_study.py            # write outputs
python scripts/economics/bp_gulf/bp_gulf_study.py --check    # fail if results drifted
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from bp_gulf_model import (  # noqa: E402
    DATA,
    FIRST_YEAR,
    NEW_HUBS,
    NON_OPERATED,
    OPERATED,
    Case,
    abandonment_gross,
    annual_net,
    boem_remaining_now,
    boem_reserves,
    breakeven_brent,
    current_rate,
    fits,
    follow_on_phase,
    full_cycle_irr,
    group_npv,
    hindcast,
    hindcast_factor,
    load_leases,
    load_production,
    load_yaml,
    new_hub,
    realised,
    run,
)

from worldenergydata.economics.field_valuation import mid_year_npv  # noqa: E402

ALL = OPERATED + NON_OPERATED + NEW_HUBS
GROUPS = {
    "operated base": OPERATED,
    "non-operated": NON_OPERATED,
    "new hubs": NEW_HUBS,
    "total": ALL,
}


def deck(name: str, **changes) -> Case:
    d = load_yaml("assumptions.yml")["price_decks"][name]
    return Case(brent=d["brent"], henry_hub=d["henry_hub"], **changes)


def summarise(results) -> dict:
    out = {}
    for hub in ALL:
        r = results[hub]
        n10 = r.npv(0.10)
        out[hub] = {
            "npv10": n10,
            "npv8": r.npv(0.08),
            "net_mmboe": r.net_mmboe,
            "npv10_per_boe": n10 / r.net_mmboe,
        }
    for name, hubs in GROUPS.items():
        boe = sum(out[h]["net_mmboe"] for h in hubs)
        n10, n8 = (sum(out[h][k] for h in hubs) for k in ("npv10", "npv8"))
        out[name] = {
            "npv10": n10,
            "npv8": n8,
            "net_mmboe": boe,
            "npv10_per_boe": n10 / boe,
        }
    return out


def tornado() -> dict:
    s = load_yaml("assumptions.yml")["sensitivity"]
    base = Case()
    d, o, c, v = (
        s[k]
        for k in (
            "decline_relative",
            "opex_relative",
            "capex_relative",
            "recoverable_relative",
        )
    )
    gas = base.henry_hub / base.brent
    p = s["price_usd_per_bbl"]
    cases = {
        "price": (
            Case(brent=70 - p, henry_hub=(70 - p) * gas),
            Case(brent=70 + p, henry_hub=(70 + p) * gas),
        ),
        "decline": (Case(decline_factor=1 + d), Case(decline_factor=1 - d)),
        "opex": (Case(opex_factor=1 + o), Case(opex_factor=1 - o)),
        "capex": (Case(capex_factor=1 + c), Case(capex_factor=1 - c)),
        "recoverable": (Case(recoverable_factor=1 - v), Case(recoverable_factor=1 + v)),
        "delay": (Case(delay_years=s["delay_years"]), None),
        "no_infill": (Case(drilling=False), None),
    }
    out = {}
    for name, pair in cases.items():
        rows = []
        for case in pair:
            if case is None:
                rows.append(None)
                continue
            r = run(case)
            rows.append({g: group_npv(r, hubs) for g, hubs in GROUPS.items()})
        out[name] = {"low": rows[0], "high": rows[1]}
    return out


def cross_checks(mid) -> dict:
    d = load_yaml("disclosures.yml")
    reported, us, sm, strat = (
        d[k]
        for k in (
            "gulf_net_production",
            "us_upstream_2025",
            "us_standardized_measure_2025",
            "strategy_2026",
        )
    )
    volumes = {}
    for year in (2023, 2024, 2025):
        built = float(annual_net(year).oil_mbd.sum())
        volumes[year] = {
            "built_mbd": built,
            "reported_mbd": reported["crude_mbd"][year],
            "difference": built / reported["crude_mbd"][year] - 1,
        }

    # 2025 backcast of Gulf cash margin at BP's own realisations.
    case = Case(brent=us["dated_brent"], henry_hub=us["henry_hub"])
    crude, gas, boe = realised(case)
    made = annual_net(2025)
    gulf_boe = float((made.oil_mbd + made.wet_gas_mmcfd * boe).sum())
    gulf_revenue = float(
        (made.oil_mbd * crude + made.wet_gas_mmcfd * gas).sum() * 365 / 1000
    )
    gulf_margin = (
        gulf_revenue
        - gulf_boe * 365 / 1000 * us["production_cost_usd_per_boe"]
        - gulf_boe * 365 / 1000 * 3.0
    )
    us_margin = (
        us["revenue_musd"]
        - us["production_costs_musd"]
        - us["production_taxes_musd"]
        - us["other_costs_musd"]
    )

    # SEC-price run: wells on production only, the closest public analogue to proved developed.
    sec = {"brent": sm["brent"], "henry_hub": sm["henry_hub"]}
    existing = run(Case(drilling=False, **sec))
    full = run(Case(**sec))
    producing = OPERATED + NON_OPERATED
    oil_share = {
        name: float(sum(r[h].net_oil_bopd.sum() for h in hubs) * 365 / 1e6)
        for name, r, hubs in (("existing", existing, producing), ("all", full, ALL))
    }
    pre_tax = sm["future_net_cash_flows_musd"] + sm["future_tax_musd"]
    proved = sm["proved_mmboe"]

    hubs = {}
    for hub in NEW_HUBS:
        cyc = new_hub(hub, Case(full_cycle=True))
        capex = float(cyc.cash.capex.sum())
        after_tax = float(
            (
                cyc.cash.revenue - cyc.cash.opex - cyc.cash.capex - cyc.cash.abandonment
            ).sum()
            * 0.79
        )
        hubs[hub] = {
            "full_cycle_irr": {
                b: full_cycle_irr(hub, brent=b, henry_hub=b / 20) for b in (60, 70, 80)
            },
            "breakeven_forward_10": breakeven_brent(hub, 0.10),
            "breakeven_full_cycle_10": breakeven_brent(hub, 0.10, full_cycle=True),
            "breakeven_full_cycle_15": breakeven_brent(hub, 0.15, full_cycle=True),
            "irr_recovery_plus_50pct": full_cycle_irr(hub, recoverable_factor=1.5),
            "irr_capex_minus_25pct": full_cycle_irr(hub, capex_factor=0.75),
            "irr_delay_1yr": full_cycle_irr(hub, delay_years=1),
            "irr_opex_minus_25pct": full_cycle_irr(hub, opex_factor=0.75),
            "earnings_per_boe": after_tax / cyc.net_mmboe,
            "total_capex_per_net_boe": capex / cyc.net_mmboe,
            "follow_on_npv10": follow_on_phase(hub, Case())[0],
            "follow_on_mmboe": follow_on_phase(hub, Case())[1],
            "spent_before_2027": float(cyc.cash.capex[cyc.years < FIRST_YEAR].sum()),
        }

    # Value of the remaining cash flows seen from 1 January 2031.
    later = {
        g: sum(mid_year_npv(mid[h].cash.net[mid[h].years >= 2031], 0.10) for h in hubs_)
        for g, hubs_ in GROUPS.items()
    }
    total_boed = sum(mid[h].net_boed for h in ALL)
    years = mid[ALL[0]].years
    return {
        "volumes": volumes,
        "gulf_2025_mboed": gulf_boe,
        "gulf_2025_revenue": gulf_revenue,
        "gulf_2025_cash_margin": gulf_margin,
        "us_2025_cash_margin": us_margin,
        "implied_onshore_margin_per_boe": (us_margin - gulf_margin)
        / (us["production_mmboe"] - gulf_boe * 0.365),
        "sec_price": {
            "existing_npv10": group_npv(existing, producing),
            "existing_pre_tax_npv10": sum(
                mid_year_npv((existing[h].cash.net + existing[h].cash.tax), 0.10)
                for h in producing
            ),
            "existing_mmboe": sum(existing[h].net_mmboe for h in producing),
            "all_npv10": group_npv(full, ALL),
            "all_mmboe": sum(full[h].net_mmboe for h in ALL),
            "existing_net_oil_mmbbl": oil_share["existing"],
            "all_net_oil_mmbbl": oil_share["all"],
            "us_standardized_measure": sm["standardized_measure_musd"],
            "us_standardized_per_boe": sm["standardized_measure_musd"] / proved,
            "us_future_production_cost_per_boe": sm["future_production_costs_musd"]
            / proved,
            "us_future_development_cost_per_boe": sm["future_development_costs_musd"]
            / proved,
            "us_effective_future_tax_rate": sm["future_tax_musd"] / pre_tax,
            "implied_unused_deductions": pre_tax - sm["future_tax_musd"] / 0.21,
            "us_proved_crude_mmbbl": sm["proved_crude_mmbbl"],
        },
        "model_opex_per_boe": float(
            sum(mid[h].cash.opex.sum() for h in producing)
            / sum(mid[h].net_mmboe for h in producing)
        ),
        "strategy_deck_npv10": {
            g: v["npv10"]
            for g, v in summarise(
                run(Case(brent=strat["brent"], henry_hub=strat["henry_hub"]))
            ).items()
        },
        "new_hubs": hubs,
        "npv10_at_2031": later,
        "net_mboed_by_year": {
            int(y): float(b / 1000) for y, b in zip(years, total_boed) if y <= 2040
        },
        "infill_capex_2027": float(sum(mid[h].cash.capex[0] for h in producing)),
        "new_hub_capex_2027": float(sum(mid[h].cash.capex[0] for h in NEW_HUBS)),
    }


def volume_evidence(decks) -> dict:
    """BOEM's remaining estimates against what followed, and against this model."""
    reserves = boem_reserves()
    table = load_production()
    latest = int(reserves.index.get_level_values("year").max())
    since_latest = table[table.date.dt.year > latest].oil_bbl.sum() / 1e6
    history = {}
    for vintage in (2009, 2012, 2015, 2019):
        then, now = (reserves.xs(y, level="year").sum() for y in (vintage, latest))
        produced = float(now.cum_oil_bbl - then.cum_oil_bbl + since_latest)
        history[vintage] = {
            "remaining_then": float(then.remaining_oil_bbl),
            "produced_since": produced,
            "ratio": produced / float(then.remaining_oil_bbl),
        }
    producing = OPERATED + NON_OPERATED
    hubs = {
        h: {
            "boem_remaining_sep_2026": boem_remaining_now(h),
            "model_gross_oil_mmbbl": float(
                decks["mid"][h].gross_oil_bopd.sum() * 365 / 1e6
            ),
        }
        for h in producing
    }
    return {
        "history": history,
        "hubs": hubs,
        "boem_total": sum(v["boem_remaining_sep_2026"] for v in hubs.values()),
        "model_total": sum(v["model_gross_oil_mmbbl"] for v in hubs.values()),
        "hindcast_factor": hindcast_factor(),
        "hindcasts": {
            y: {h: {"forecast": f, "actual": a} for h, (f, a) in hindcast(y).items()}
            for y in load_yaml("assumptions.yml")["decline"]["hindcast_splits"]
        },
    }


def analogue_wells() -> dict:
    table = pd.read_csv(DATA / "paleogene_wells.csv", dtype={"api12": str})
    settings = load_yaml("assumptions.yml")["new_hubs"]
    cum = table.cum_oil_bbl / 1e6
    return {
        "wells": len(table),
        "median_cum_mmbbl": float(cum.median()),
        "best_cum_mmbbl": float(cum.max()),
        "best_well_years": float(table.producing_months[cum.idxmax()] / 12),
        "wells_with_60_months": int((table.producing_months >= 60).sum()),
        "median_cum_60_months_plus": float(cum[table.producing_months >= 60].median()),
        "gas_scf_per_bbl": float(
            1000 * table.cum_gas_mcf.sum() / table.cum_oil_bbl.sum()
        ),
        "required_mmboe_per_well": {
            h: settings[h]["recoverable_mmboe"] / settings[h]["wells"] for h in NEW_HUBS
        },
    }


def build() -> tuple[dict, dict]:
    decks = {name: run(deck(name)) for name in ("low", "mid", "high")}
    f = fits()
    leases = load_leases()
    results = {
        "units": "USD million, BP net after tax at 1 January 2027; MMboe net of royalty; rates bbl/d gross",
        "decks": {name: summarise(r) for name, r in decks.items()},
        "volume_cases": {
            v: summarise(run(Case(volumes=v))) for v in ("booked", "high")
        },
        "volume_evidence": volume_evidence(decks),
        "decline": {
            "best_fit_b": f["shared_b"],
            "best_fit_Di": {h: x.nominal_decline for h, x in f["hyperbolic"].items()},
            "mid_case_b": load_yaml("assumptions.yml")["decline"]["b_mid_case"],
            "hubs": {
                h: {
                    "Di_fitted": f["existing"][h].nominal_decline,
                    "Di_per_year": f["existing"][h].nominal_decline * hindcast_factor(),
                    "cohort_low": min(f["spread"][h]),
                    "cohort_high": max(f["spread"][h]),
                    "months_fitted": f["existing"][h].n_points,
                    "wells_per_year": f["pace"][h],
                    "first_year_bopd": f["first_year_rate"][h],
                    "wells_in_first_year_average": f["first_year_count"][h],
                    "current_gross_bopd": current_rate(h),
                    "wi_pct": sorted(
                        leases[leases.hub == h].bp_wi_pct.unique().tolist()
                    ),
                }
                for h in OPERATED + NON_OPERATED
            },
            "new_well": {
                "Di_per_year": f["new_wells"].nominal_decline,
                "b": f["new_wells"].b,
            },
        },
        "abandonment_gross_p50": abandonment_gross(),
        "tornado": tornado(),
        "analogues": analogue_wells(),
        "checks": cross_checks(decks["mid"]),
    }
    return rounded(results), decks


def rounded(value):
    """Four significant figures is already more than the inputs support."""
    if isinstance(value, dict):
        return {str(k): rounded(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [rounded(v) for v in value]
    if isinstance(value, (float, np.floating)):
        return float(f"{float(value):.4g}")
    return value


def markdown(r: dict) -> str:
    lines = [
        "# BP Gulf of America valuation: results",
        "",
        "Generated by `scripts/economics/bp_gulf/bp_gulf_study.py`. "
        + r["units"]
        + ".",
        "",
        "| Asset | NPV10 $60 | NPV10 $70 | NPV10 $80 | NPV8 $70 | Net MMboe | NPV10 per boe, $70 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name in ALL + list(GROUPS):
        low, mid, high = (r["decks"][d][name] for d in ("low", "mid", "high"))
        lines.append(
            f"| {name} | {low['npv10']:,.0f} | {mid['npv10']:,.0f} | {high['npv10']:,.0f} | {mid['npv8']:,.0f} | "
            f"{mid['net_mmboe']:,.0f} | {mid['npv10_per_boe']:.1f} |"
        )
    lines += [
        "",
        "Other volume cases at $70 Brent, NPV10:",
        "",
        "| Case | Producing hubs | New hubs | Total | Net MMboe |",
        "|---|---:|---:|---:|---:|",
    ]
    for name, label in (
        ("booked", "Booked: BOEM remaining oil, no more drilling"),
        ("high", "High: best-fit hyperbolic decline"),
    ):
        v = r["volume_cases"][name]
        lines.append(
            f"| {label} | {v['operated base']['npv10'] + v['non-operated']['npv10']:,.0f} | "
            f"{v['new hubs']['npv10']:,.0f} | {v['total']['npv10']:,.0f} | {v['total']['net_mmboe']:,.0f} |"
        )
    lines += [
        "",
        "| Hub | Di used | Cohort range (fitted) | b | Wells/year (max) | First-year bbl/d per well |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for h, v in r["decline"]["hubs"].items():
        lines.append(
            f"| {h} | {v['Di_per_year']:.3f} | {v['cohort_low']:.2f} to {v['cohort_high']:.2f} | "
            f"{r['decline']['mid_case_b']:.2f} | {v['wells_per_year']:.1f} | {v['first_year_bopd']:,.0f} |"
        )
    lines += [
        "",
        "Cohort values of zero mean that cohort did not decline: workovers or injection offset it.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results, decks = build()
    path = DATA / "results.json"
    if args.check:
        saved = json.loads(path.read_text(encoding="utf-8"))
        drift = [k for k in results if not close(saved.get(k), results[k])]
        print("drift: " + ", ".join(drift) if drift else "results.json matches")
        return 1 if drift else 0
    path.write_text(json.dumps(results, indent=1) + "\n", encoding="utf-8")
    (DATA / "RESULTS.md").write_text(markdown(results), encoding="utf-8")
    from bp_gulf_figures import draw_all

    draw_all(results, decks)
    return 0


def close(a, b, tolerance: float = 5e-3) -> bool:
    if isinstance(b, dict):
        return (
            isinstance(a, dict)
            and a.keys() == b.keys()
            and all(close(a[k], b[k]) for k in b)
        )
    if isinstance(b, list):
        return (
            isinstance(a, list)
            and len(a) == len(b)
            and all(close(x, y) for x, y in zip(a, b))
        )
    if isinstance(b, float) or isinstance(a, float):
        return a is not None and abs(a - b) <= tolerance * max(abs(b), 1e-2)
    return a == b


if __name__ == "__main__":
    raise SystemExit(main())
