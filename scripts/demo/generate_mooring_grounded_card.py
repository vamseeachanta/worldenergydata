#!/usr/bin/env python3
# ABOUTME: Generates the first published mooring-fatigue grounded card (demo, #490).
# ABOUTME: Pairs the live BSEE grounding with a mooring_fatigue analysis result -> HTML.

"""Generate the mooring-fatigue grounded card.

Tracer artifact for the grounded-analysis demo stream (#486, demo slice #490):
runs the real BSEE grounding for mooring fatigue and pairs it with a
representative mooring_fatigue engineering result (from the parametric pilot,
dm#796), rendering one self-contained HTML card.

Usage::

    python scripts/demo/generate_mooring_grounded_card.py \
        [--out reports/hse/mooring-fatigue-grounded-card.html]

The grounding numbers are 100% real public BSEE records; the engineering panel is a
live digitalmodel run. If that run fails, or no incident record is found, the script
exits with an error and the existing card is left as it is. ``--illustrative`` writes
a placeholder panel, and only to another ``--out``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

from _card_output import MOORING_CARD as PUBLISHED
from _card_output import REPO, failure_text, is_published, write_card
from _mooring_live import build_live_analysis

from worldenergydata.hse.grounding_card import AnalysisSummary, render_html
from worldenergydata.hse.grounding_demand import ground_and_log

# Placeholder mooring_fatigue panel (illustrative; from the workflow pilot). Used only
# with --illustrative, never after a failed live run.
ANALYSIS = AnalysisSummary(
    title="Mooring Fatigue — Deepwater Semi, 8-line Chain-Polyester",
    headline="Minimum fatigue life 18.4 yr at the fairlead chain — below the 25-yr design basis.",
    metrics=[
        ("18.4 yr", "Min fatigue life (fairlead)"),
        ("0.74", "Max annual damage / line"),
        ("Line 3", "Governing line"),
        ("25 yr", "Design basis"),
    ],
    method="T-N curve screening (DNV-OS-E301), spectral fatigue across the scatter diagram",
    basis="Illustrative result from the mooring_fatigue workflow (parametric pilot, dm#796); "
    "replace with a live run when wired.",
)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=REPO / PUBLISHED)
    ap.add_argument(
        "--illustrative",
        action="store_true",
        help=(
            "Use the placeholder panel instead of a live digitalmodel run. "
            "Needs --out; refused for either published card."
        ),
    )
    a = ap.parse_args(argv)
    if a.illustrative and is_published(a.out):
        ap.error(
            "--illustrative cannot replace either published card. Choose another --out"
        )

    # Engineering panel: a LIVE digitalmodel mooring_fatigue run (#768), or the
    # placeholder when it is asked for. A failed live run writes nothing.
    if a.illustrative:
        analysis = ANALYSIS
        print("  engineering  : illustrative (--illustrative)")
    else:
        try:
            analysis = build_live_analysis()
            print("  engineering  : LIVE digitalmodel mooring_fatigue run")
        except Exception as exc:  # noqa: BLE001 — any failure must leave the card as it is
            print(
                f"error: live run failed ({failure_text(exc)}); {a.out} not written",
                file=sys.stderr,
            )
            return 1

    # ground_and_log: produce the grounding AND record the request in the demand
    # signal (#491), so this live demo path feeds the coverage-gap rollup.
    g = ground_and_log("mooring_fatigue")
    if not (g.latest or g.most_severe):
        print(
            "error: no BSEE incident records found; set WED_HSE_DATA_ROOT. "
            f"{a.out} not written",
            file=sys.stderr,
        )
        return 1
    generated_on = dt.date.today().isoformat()
    html_doc = render_html(g.to_dict(), analysis, generated_on)

    out = a.out
    write_card(out, html_doc)

    counts = g.source_counts
    print(f"wrote {out} ({len(html_doc):,} bytes)")
    print(f"  failure mode : {g.failure_mode}")
    print(f"  latest       : {[i.date for i in g.latest]}")
    print(f"  most severe  : {[(i.date, i.severity) for i in g.most_severe]}")
    print(f"  sources      : {counts}")
    print(f"  vintage      : {g.vintage_note}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
