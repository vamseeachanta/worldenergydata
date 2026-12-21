# ABOUTME: Draws the six article charts as SVG from the saved study results.
# ABOUTME: Called by study.py; no data is created here.
"""Figures for the BP Gulf of America study.

Every chart is 360 points wide with 12 to 13 point text, so it stays readable
on a phone. Series differ in lightness, line style, hatch or marker shape, so
each chart also reads in black and white.
"""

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

INK, MUTED, GRID = "#191919", "#4d4d4d", "#dedede"
DARK, MID, LIGHT = "#173f56", "#5aa3ab", "#dfe8ec"
PRODUCING = OPERATED + NON_OPERATED
WIDTH = 5.0  # inches, 360 points

plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": ["Liberation Sans", "Arial", "DejaVu Sans"],
        "font.size": 12.5,
        "axes.edgecolor": MUTED,
        "axes.labelcolor": INK,
        "axes.labelsize": 12.5,
        "text.color": INK,
        "xtick.color": INK,
        "ytick.color": INK,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": GRID,
        "axes.axisbelow": True,
        "legend.frameon": False,
        "legend.fontsize": 12.5,
        "hatch.linewidth": 1.0,
        "svg.hashsalt": "bp-gulf",
        "svg.fonttype": "path",
    }
)


def one_decimal(value: float) -> float:
    """Round half away from zero, as the article tables do."""
    return float(np.sign(value) * np.floor(abs(value) * 10 + 0.5 + 1e-6) / 10)


def save(fig, name: str) -> None:
    folder = DATA / "figures"
    folder.mkdir(exist_ok=True)
    fig.savefig(folder / f"{name}.svg", metadata={"Date": None})
    plt.close(fig)


def hub_histories(decks) -> None:
    table = load_production()
    fig, axes = plt.subplots(3, 2, figsize=(WIDTH, 7.6), sharex=True)
    styles = (
        {"color": "#8a8a8a", "lw": 1.1},
        {"color": INK, "lw": 1.8, "ls": (0, (2, 1.4))},
        {"color": DARK, "lw": 2.8},
    )
    for ax, hub in zip(axes.flat, PRODUCING):
        rows = table[table.hub == hub]
        rate = (
            rows.groupby("date").oil_bbl.sum() / rows.groupby("date").days.first() / 1e3
        )
        rate = rate[rate.index.year >= 2005]
        ax.plot(rate.index.year + (rate.index.month - 0.5) / 12, rate, **styles[0])
        r = decks["mid"][hub]
        factor = r.net_boed / np.where(r.gross_oil_bopd > 0, r.gross_oil_bopd, 1)
        existing = r.existing_net_boed / np.where(factor > 0, factor, 1) / 1e3
        keep = (r.years <= 2045) & (r.gross_oil_bopd > 0)
        ax.plot(r.years[keep] + 0.5, r.gross_oil_bopd[keep] / 1e3, **styles[2])
        ax.plot(r.years[keep] + 0.5, existing[keep], **styles[1])
        ax.set_title(hub, loc="left", fontsize=13, fontweight="bold")
        ax.set_ylim(0)
        ax.set_xlim(2005, 2045)
        ax.set_xticks([2010, 2025, 2040])
    fig.legend(
        [plt.Line2D([], [], **style) for style in styles],
        [
            "BSEE history",
            "Forecast, wells on line today",
            "Forecast with infill wells",
        ],
        loc="upper left",
        bbox_to_anchor=(0.01, 0.965),
        borderaxespad=0,
    )
    fig.text(0.02, 0.973, "Gross oil, thousand bbl/d", fontweight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.865))
    save(fig, "hub-histories")


def net_outlook(results, decks) -> None:
    mid = decks["mid"]
    years = mid[PRODUCING[0]].years
    keep = years <= 2045
    existing = sum(mid[h].existing_net_boed for h in PRODUCING) / 1e3
    infill = sum(mid[h].net_boed for h in PRODUCING) / 1e3 - existing
    stack = [existing, infill] + [mid[h].net_boed / 1e3 for h in NEW_HUBS]
    labels = ["Wells on line today", "Infill wells", "Kaskida", "Tiber-Guadalupe"]
    styles = (
        {"facecolor": DARK},
        {"facecolor": MID},
        {"facecolor": "white", "hatch": "////"},
        {"facecolor": LIGHT},
    )
    fig, ax = plt.subplots(figsize=(WIDTH, 5.4))
    bottom = np.zeros(keep.sum())
    for values, label, style in zip(stack, labels, styles):
        ax.bar(
            years[keep],
            values[keep],
            bottom=bottom,
            width=0.86,
            label=label,
            edgecolor=INK,
            lw=0.5,
            **style,
        )
        bottom = bottom + values[keep]
    reported = load_yaml("disclosures.yml")["gulf_net_production"]["total_2025_mboed"]
    ax.plot([2025], [reported], "D", ms=8, color=INK)
    ax.text(2024.2, reported + 12, f"{reported}, BP 2025", ha="left")
    ax.axhline(400, color=INK, lw=1.2, ls=(0, (4, 3)))
    ax.text(2045.4, 407, "BP capacity aim for 2030: over 400", ha="right")
    ax.set_title("BP net, thousand boe/d", loc="left", fontsize=12.5, fontweight="bold")
    ax.set_ylim(0, 440)
    ax.set_xlim(2023.6, 2045.6)
    ax.set_xticks(range(2025, 2046, 5))
    ax.grid(axis="x", visible=False)
    fig.legend(
        *ax.get_legend_handles_labels(),
        ncol=2,
        loc="upper left",
        bbox_to_anchor=(0.01, 0.99),
        borderaxespad=0,
        columnspacing=1.2,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.87))
    save(fig, "net-outlook")


def npv_by_hub(results) -> None:
    names = PRODUCING + NEW_HUBS
    fig, ax = plt.subplots(figsize=(WIDTH, 6.0))
    markers = (
        {"marker": "o", "mfc": "white"},
        {"marker": "o", "mfc": DARK},
        {"marker": "s", "mfc": MID},
    )
    for i, hub in enumerate(names[::-1]):
        values = [
            results["decks"][d][hub]["npv10"] / 1e3 for d in ("low", "mid", "high")
        ]
        ax.plot(values[::2], [i, i], color="#9aa5ab", lw=3, zorder=1)
        for x, style in zip(values, markers):
            ax.plot(x, i, ls="", ms=9, mec=INK, mew=1.2, zorder=2, **style)
        ax.text(0.0, i + 0.3, hub, fontweight="bold")
        ax.text(9.9, i + 0.3, " / ".join(f"{v:.1f}" for v in values), ha="right")
    ax.set_yticks([])
    ax.spines["left"].set_visible(False)
    ax.set_xlabel("NPV10, BP net after tax, USD billion")
    ax.set_xlim(-0.2, 10)
    ax.set_ylim(-0.4, len(names) - 0.2)
    fig.legend(
        [plt.Line2D([], [], ls="", ms=9, mec=INK, mew=1.2, **m) for m in markers],
        ["$60", "$70", "$80 Brent"],
        ncol=3,
        loc="upper center",
        bbox_to_anchor=(0.5, 0.995),
        borderaxespad=0,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    save(fig, "npv-by-hub")


def tornado_chart(results) -> None:
    labels = {
        "price": "Brent, $10 either way, with gas",
        "decline": "Decline rate, 25% either way",
        "no_infill": "No infill drilling on existing hubs",
        "opex": "Operating cost, 25% either way",
        "capex": "Capital and abandonment, 25% either way",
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
    fig, ax = plt.subplots(figsize=(WIDTH, 6.0))
    for i, (label, low, high) in enumerate(rows):
        ax.text(
            -10.9,
            i + 0.3,
            label,
            bbox={"facecolor": "white", "edgecolor": "none", "pad": 1.5},
        )
        for value, color in ((low, DARK), (high, LIGHT)):
            if value is None:
                continue
            ax.barh(i, value, height=0.42, color=color, edgecolor=INK, lw=0.8)
            ax.text(
                value + (0.2 if value > 0 else -0.2),
                i,
                f"{one_decimal(value):+.1f}",
                va="center",
                ha="left" if value > 0 else "right",
                fontweight="bold",
            )
    ax.axvline(0, color=INK, lw=1.2, ymax=0.97)
    ax.set_yticks([])
    ax.spines["left"].set_visible(False)
    ax.set_xlabel(f"Change from the $70 case ({base:.1f}), USD billion")
    ax.set_xlim(-11, 9)
    ax.set_ylim(-0.45, len(rows) - 0.3)
    ax.grid(axis="y", visible=False)
    fig.legend(
        [
            plt.Rectangle((0, 0), 1, 1, facecolor=c, edgecolor=INK)
            for c in (DARK, LIGHT)
        ],
        ["Lowers the value", "Raises the value"],
        ncol=2,
        loc="upper center",
        bbox_to_anchor=(0.5, 0.995),
        borderaxespad=0,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    save(fig, "tornado")


def well_recovery(results) -> None:
    table = pd.read_csv(DATA / "paleogene_wells.csv", dtype={"api12": str})
    fig, ax = plt.subplots(figsize=(WIDTH, 5.2))
    ax.plot(
        table.producing_months / 12,
        table.cum_oil_bbl / 1e6,
        "o",
        ms=7,
        color=MID,
        mec=INK,
        mew=0.8,
    )
    need = results["analogues"]["required_mmboe_per_well"]
    for hub, ls in (("Kaskida", "-"), ("Tiber-Guadalupe", (0, (4, 1.5)))):
        label = f"Average needed at {hub}: {need[hub]:.0f} million boe"
        ax.axhline(need[hub], color=INK, lw=2, ls=ls, label=label)
    best = table.loc[table.cum_oil_bbl.idxmax()]
    ax.annotate(
        f"Best so far:\n{best['name']}, {best.cum_oil_bbl / 1e6:.0f}",
        (best.producing_months / 12, best.cum_oil_bbl / 1e6),
        textcoords="offset points",
        xytext=(8, -8),
        ha="left",
        va="center",
    )
    ax.set_xlabel("Years on production")
    ax.set_title(
        "Cumulative oil per well, million bbl",
        loc="left",
        fontsize=12.5,
        fontweight="bold",
    )
    ax.set_xlim(0, 16)
    ax.set_ylim(0, 51)
    fig.legend(
        *ax.get_legend_handles_labels(),
        loc="upper left",
        bbox_to_anchor=(0.01, 0.985),
        borderaxespad=0,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.88))
    save(fig, "paleogene-wells")


def boem_record(results) -> None:
    history = results["volume_evidence"]["history"]
    fig, ax = plt.subplots(figsize=(WIDTH, 4.4))
    for i, (_, row) in enumerate(history.items()):
        for dx, key, color in (
            (-0.21, "remaining_then", LIGHT),
            (0.21, "produced_since", DARK),
        ):
            ax.bar(i + dx, row[key], width=0.38, color=color, edgecolor=INK, lw=0.8)
            ax.text(i + dx, row[key] + 45, f"{row[key]:,.0f}", ha="center", fontsize=11)
    ax.set_xticks(range(len(history)), [f"End {year}" for year in history])
    ax.set_ylim(0, 3500)
    ax.grid(axis="x", visible=False)
    fig.text(0.02, 0.955, "Gross oil, six hubs, million bbl", fontweight="bold")
    fig.legend(
        [
            plt.Rectangle((0, 0), 1, 1, facecolor=c, edgecolor=INK)
            for c in (LIGHT, DARK)
        ],
        ["Remaining, as BOEM listed it then", "Produced since, to September 2026"],
        loc="upper left",
        bbox_to_anchor=(0.01, 0.94),
        borderaxespad=0,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.83))
    save(fig, "boem-remaining-record")


def draw_all(results, decks) -> None:
    hub_histories(decks)
    net_outlook(results, decks)
    npv_by_hub(results)
    tornado_chart(results)
    well_recovery(results)
    boem_record(results)
