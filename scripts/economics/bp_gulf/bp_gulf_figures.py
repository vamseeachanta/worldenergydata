# ABOUTME: Draws the five article figures as SVG from the saved study results.
# ABOUTME: Called by study.py; no data is created here.
"""Figures for the BP Gulf of America study."""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from bp_gulf_model import (
    DATA,
    NEW_HUBS,
    NON_OPERATED,
    OPERATED,
    load_production,
    load_yaml,
)

INK, MUTED, GRID = "#191919", "#5c5c5c", "#e3e3e3"
BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"
PRODUCING = OPERATED + NON_OPERATED

plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": ["Liberation Sans", "Arial", "DejaVu Sans"],
        "font.size": 11,
        "axes.edgecolor": MUTED,
        "axes.labelcolor": MUTED,
        "text.color": INK,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": GRID,
        "axes.axisbelow": True,
        "svg.hashsalt": "bp-gulf",
        "svg.fonttype": "path",
    }
)


def save(fig, name: str) -> None:
    folder = DATA / "figures"
    folder.mkdir(exist_ok=True)
    fig.savefig(folder / f"{name}.svg", metadata={"Date": None}, bbox_inches="tight")
    plt.close(fig)


def hub_histories(decks) -> None:
    table = load_production()
    fig, axes = plt.subplots(2, 3, figsize=(10.5, 6), sharex=True)
    for ax, hub in zip(axes.flat, PRODUCING):
        rows = table[table.hub == hub]
        rate = (
            rows.groupby("date").oil_bbl.sum() / rows.groupby("date").days.first() / 1e3
        )
        rate = rate[rate.index.year >= 2005]
        ax.plot(
            rate.index.year + (rate.index.month - 0.5) / 12, rate, color=MUTED, lw=1
        )
        r = decks["mid"][hub]
        factor = r.net_boed / np.where(r.gross_oil_bopd > 0, r.gross_oil_bopd, 1)
        existing = r.existing_net_boed / np.where(factor > 0, factor, 1) / 1e3
        keep = (r.years <= 2045) & (r.gross_oil_bopd > 0)
        ax.plot(r.years[keep] + 0.5, existing[keep], color=ORANGE, lw=2)
        ax.plot(r.years[keep] + 0.5, r.gross_oil_bopd[keep] / 1e3, color=BLUE, lw=2)
        ax.set_title(hub, loc="left", fontsize=11, fontweight="bold")
        ax.set_ylim(0)
        ax.set_xlim(2005, 2045)
    for ax in axes[:, 0]:
        ax.set_ylabel("Gross oil, thousand bbl/d")
    handles = [plt.Line2D([], [], color=c, lw=2) for c in (MUTED, ORANGE, BLUE)]
    fig.legend(
        handles,
        ["BSEE history", "Wells on line today", "With infill wells"],
        loc="upper center",
        ncol=3,
        frameon=False,
        bbox_to_anchor=(0.5, 1.03),
    )
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    save(fig, "fig1-hub-histories")


def net_outlook(results, decks) -> None:
    mid = decks["mid"]
    years = mid[PRODUCING[0]].years
    keep = years <= 2045
    existing = sum(mid[h].existing_net_boed for h in PRODUCING) / 1e3
    infill = sum(mid[h].net_boed for h in PRODUCING) / 1e3 - existing
    stack = [existing, infill] + [mid[h].net_boed / 1e3 for h in NEW_HUBS]
    labels = [
        "Wells on line today",
        "Infill wells on existing hubs",
        "Kaskida",
        "Tiber-Guadalupe",
    ]
    fig, ax = plt.subplots(figsize=(10, 5))
    bottom = np.zeros(keep.sum())
    for values, label, color in zip(stack, labels, (BLUE, ORANGE, AQUA, YELLOW)):
        ax.bar(
            years[keep],
            values[keep],
            bottom=bottom,
            width=0.8,
            color=color,
            label=label,
            edgecolor="white",
            lw=1,
        )
        bottom = bottom + values[keep]
    reported = load_yaml("disclosures.yml")["gulf_net_production"]["total_2025_mboed"]
    ax.plot([2025], [reported], "o", ms=9, color=INK)
    ax.annotate(
        f"BP reported\n{reported} in 2025",
        (2025, reported),
        textcoords="offset points",
        xytext=(0, -38),
        ha="center",
    )
    ax.axhline(400, color=INK, lw=1, ls=(0, (4, 3)))
    ax.text(
        2045.4, 406, "BP capacity aim for 2030: more than 400", ha="right", color=INK
    )
    ax.set_ylabel("BP net, thousand boe/d")
    ax.set_ylim(0, 480)
    ax.set_xlim(2023.5, 2045.6)
    ax.set_xticks(range(2025, 2046, 5))
    ax.grid(axis="x", visible=False)
    ax.legend(frameon=False, ncol=4, loc="upper center", bbox_to_anchor=(0.5, 1.12))
    save(fig, "fig2-net-outlook")


def npv_by_hub(results) -> None:
    names = PRODUCING + NEW_HUBS
    fig, ax = plt.subplots(figsize=(10, 4.8))
    for i, hub in enumerate(names[::-1]):
        low, mid, high = (
            results["decks"][d][hub]["npv10"] / 1e3 for d in ("low", "mid", "high")
        )
        ax.plot([low, high], [i, i], color=GRID, lw=8, solid_capstyle="round", zorder=1)
        for x, color in ((low, AQUA), (mid, BLUE), (high, ORANGE)):
            ax.plot(x, i, "o", ms=10, color=color, mec="white", mew=2, zorder=2)
        ax.text(high + 0.25, i, f"{low:.1f} / {mid:.1f} / {high:.1f}", va="center")
    ax.set_yticks(range(len(names)), names[::-1], color=INK)
    ax.set_xlabel("NPV10, BP net after tax, USD billion")
    ax.set_xlim(0, 12.5)
    ax.grid(axis="y", visible=False)
    handles = [
        plt.Line2D([], [], marker="o", ls="", ms=9, color=c)
        for c in (AQUA, BLUE, ORANGE)
    ]
    ax.legend(
        handles,
        ["$60 Brent", "$70 Brent", "$80 Brent"],
        frameon=False,
        ncol=3,
        loc="upper center",
        bbox_to_anchor=(0.5, 1.13),
    )
    save(fig, "fig3-npv-by-hub")


def tornado_chart(results) -> None:
    labels = {
        "price": "Brent and gas price, $10/bbl either way",
        "decline": "Decline rate, 25% either way",
        "no_infill": "No infill drilling on existing hubs",
        "opex": "Operating cost, 25% either way",
        "capex": "Capital and abandonment cost, 25% either way",
        "recoverable": "New-hub recovery, 25% either way",
        "delay": "Both new hubs one year late",
    }
    base = results["decks"]["mid"]["total"]["npv10"] / 1e3
    rows = []
    for key, label in labels.items():
        item = results["tornado"][key]
        low = item["low"]["total"] / 1e3 - base
        high = item["high"]["total"] / 1e3 - base if item["high"] else None
        rows.append((label, low, high))
    rows.sort(key=lambda r: max(abs(r[1]), abs(r[2] or 0)))
    fig, ax = plt.subplots(figsize=(10, 4.6))
    for i, (_, low, high) in enumerate(rows):
        for value, color in ((low, ORANGE), (high, BLUE)):
            if value is None:
                continue
            ax.barh(i, value, height=0.55, color=color)
            ax.text(
                value + (0.12 if value > 0 else -0.12),
                i,
                f"{value:+.1f}",
                va="center",
                ha="left" if value > 0 else "right",
            )
    ax.axvline(0, color=INK, lw=1)
    ax.set_yticks(range(len(rows)), [r[0] for r in rows], color=INK)
    ax.set_xlabel(
        f"Change in total NPV10 from the $70 case (USD {base:.1f} billion), USD billion"
    )
    ax.margins(x=0.12)
    ax.grid(axis="y", visible=False)
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in (ORANGE, BLUE)]
    ax.legend(handles, ["Unfavourable", "Favourable"], frameon=False, loc="lower right")
    save(fig, "fig4-tornado")


def well_recovery(results) -> None:
    table = pd.read_csv(DATA / "paleogene_wells.csv", dtype={"api12": str})
    fig, ax = plt.subplots(figsize=(10, 4.8))
    ax.plot(
        table.producing_months / 12,
        table.cum_oil_bbl / 1e6,
        "o",
        ms=8,
        color=BLUE,
        mec="white",
        mew=1.5,
    )
    need = results["analogues"]["required_mmboe_per_well"]
    for hub, offset in (("Kaskida", 0.8), ("Tiber-Guadalupe", -2.6)):
        ax.axhline(need[hub], color=ORANGE, lw=2)
        ax.text(
            0.1,
            need[hub] + offset,
            f"{hub}: {need[hub]:.0f} MMboe per well needed",
            color=INK,
        )
    best = table.loc[table.cum_oil_bbl.idxmax()]
    ax.annotate(
        f"Best well so far: {best['name']}, {best.cum_oil_bbl / 1e6:.0f}",
        (best.producing_months / 12, best.cum_oil_bbl / 1e6),
        textcoords="offset points",
        xytext=(10, -3),
        ha="left",
    )
    ax.set_xlabel("Years on production")
    ax.set_ylabel("Cumulative oil per well, million bbl")
    ax.set_xlim(0, 15)
    ax.set_ylim(0, 50)
    save(fig, "fig5-paleogene-wells")


def draw_all(results, decks) -> None:
    hub_histories(decks)
    net_outlook(results, decks)
    npv_by_hub(results)
    tornado_chart(results)
    well_recovery(results)
