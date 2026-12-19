"""Leave-one-out back-test of the concept estimate against stated sanction costs (#1925).

Each project is held out of its own comparables. Its scope comes from the
sanctioned register; the estimate is stated in the project's FID year so it can
be set beside the stated (nominal, FID-year) sanction cost.

Run from the repository root:
    uv run python scripts/cost/concept_estimate_backtest.py
Prints a Markdown table. Reads local files only.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

from worldenergydata.cost.concept_estimate import (
    DEFAULT_BENCHMARKS,
    DEFAULT_INDICES,
    ConceptScope,
    estimate_concept,
)

REGISTER = Path("data/modules/cost/curated/sanctioned_projects.csv")
PROJECTS = ("Anchor", "Shenandoah", "Mad Dog Phase 2 (Argos)", "Stampede", "Ballymore")


def _number(text: str) -> float:
    return float(text) if text.strip() else 0.0


def scope_for(row: dict) -> ConceptScope:
    return ConceptScope(
        region=row["REGION"],
        water_depth_m=_number(row["WATER_DEPTH_M"]),
        development_type=row["DEVELOPMENT_TYPE"],
        host_type=row["HOST_TYPE"],
        wells=int(_number(row["WELL_COUNT"])),
        surf_km=_number(row["SURF_KM"]),
        peak_boepd=_number(row["PEAK_PRODUCTION_BOEPD"]),
        recoverable_resource_boe=_number(row["RECOVERABLE_RESOURCE_MMBOE"]) * 1e6,
    )


def _range(capex: dict) -> str:
    if capex["status"] != "EVALUATED":
        return f"{capex['status']}: {capex.get('reason', '')}"
    return "; ".join(
        f"{metric} {values['p10']:,.0f} / {values['p50']:,.0f} / {values['p90']:,.0f}"
        f" (n={values['n']})"
        for metric, values in capex["range"].items()
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--register", type=Path, default=REGISTER)
    parser.add_argument("--benchmarks", type=Path, default=DEFAULT_BENCHMARKS)
    parser.add_argument("--indices", type=Path, default=DEFAULT_INDICES)
    args = parser.parse_args(argv)
    with args.register.open(encoding="utf-8", newline="") as handle:
        rows = {row["PROJECT"]: row for row in csv.DictReader(handle)}
    print(
        "| Project | FID year | Stated sanction cost, USD MM (nominal) "
        "| Estimate held out, P10 / P50 / P90 USD MM in FID-year money |"
    )
    print("|---|---|---:|---|")
    for name in PROJECTS:
        row = rows[name]
        result = estimate_concept(
            scope_for(row),
            int(row["FID_YEAR"]),
            benchmark_path=args.benchmarks,
            indices_path=args.indices,
            held_out_projects=[f"PROJECT:{name}"],
        )
        print(
            f"| {name} | {row['FID_YEAR']} | {float(row['SANCTIONED_CAPEX_USD_MM']):,.0f} "
            f"| {_range(result.capex)} |"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
