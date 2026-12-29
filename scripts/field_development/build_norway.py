"""Build the Norway field and annual investment tables from public exports."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen

import numpy as np
import pandas as pd

from worldenergydata.sodir.field_development import build_tables

OUTPUT = Path(__file__).resolve().parents[2] / "data/modules/field_development/norway"
FACTPAGES = (
    "https://factpages.sodir.no/public?/Factpages/external/tableview/{}"
    "&rs:Command=Render&rc:Toolbar=false&rc:Parameters=f&IpAddress=not_used"
    "&CultureCode=en&rs:Format=CSV&Top100=false"
)
CPI = (
    "https://data.ssb.no/api/pxwebapi/v2/tables/14711/data?lang=en"
    "&outputFormat=json-stat2&valueCodes%5BTid%5D=*&valueCodes%5BContentsCode%5D=KpiAar"
)


def parse_cpi(payload: dict) -> dict[int, float]:
    """Read SSB annual averages in JSON-stat position order, skipping nulls."""
    dimensions = payload["dimension"]
    years = dimensions["Tid"]["category"]["index"]
    if dimensions["ContentsCode"]["category"]["index"] != {"KpiAar": 0} or len(
        payload["value"]
    ) != len(years):
        raise ValueError("expected one annual CPI series")
    return {
        int(year): payload["value"][position]
        for year, position in years.items()
        if payload["value"][position] is not None
    }


def _export(table: str) -> pd.DataFrame:
    with urlopen(FACTPAGES.format(table), timeout=60) as response:
        return pd.read_csv(response, encoding="utf-8-sig")


def refresh(folder: Path) -> None:
    read_on = datetime.now(timezone.utc).date()
    with urlopen(CPI, timeout=60) as response:
        cpi = parse_cpi(json.load(response))
    fields, annual = build_tables(
        _export("field_investment_yearly"),
        _export("field_reserves"),
        _export("facility_fixed"),
        _export("field_production_yearly"),
        cpi,
        read_on=read_on,
    )
    folder.mkdir(parents=True, exist_ok=True)
    for frame, name in [(fields, "fields"), (annual, "investment_yearly")]:
        frame.round(6).to_csv(folder / f"{name}.csv", index=False, lineterminator="\n")


def held_out_errors(
    fields: pd.DataFrame, target: str = "through_plus3_real_mnok"
) -> pd.DataFrame:
    """Leave each field out of both fits. Return absolute errors as fractions."""
    columns = ["recoverable_mmboe_hindsight", "water_depth_m", target]
    values = fields.set_index("field_id", verify_integrity=True)[columns]
    values = values.loc[(values > 0).all(axis=1)]
    volume, depth, cost = values.to_numpy(dtype=float).T
    design = np.column_stack((np.ones(len(cost)), np.log(volume), np.log(depth)))
    errors = []
    for i in range(len(cost)):
        train = np.arange(len(cost)) != i
        beta = np.linalg.lstsq(design[train], np.log(cost[train]), rcond=None)[0]
        regression = np.exp(design[i] @ beta)
        per_boe = volume[i] * np.median(cost[train] / volume[train])
        errors.append((abs(regression / cost[i] - 1), abs(per_boe / cost[i] - 1)))
    return pd.DataFrame(errors, index=values.index, columns=["regression", "per_boe"])


def report(folder: Path) -> None:
    fields = pd.read_csv(folder / "fields.csv")
    annual = pd.read_csv(folder / "investment_yearly.csv")
    matched = fields.query("recoverable_mmboe_hindsight > 0 and water_depth_m > 0")
    producing = matched.dropna(subset=["first_production_year"])
    print(
        f"{len(annual)} investment rows, {len(fields)} fields, {len(matched)} "
        f"with volume and depth, {len(producing)} also with production"
    )
    # Sensitivity check only. Never put a partial subtotal in a full-window column.
    cutoff = producing.set_index("field_id").first_production_year + 3
    observed = annual.in_history & (annual.year <= annual.field_id.map(cutoff))
    subtotals = (
        annual.loc[observed]
        .groupby("field_id")
        .real_mnok.agg(lambda s: s.sum(skipna=False))
    )
    fields["available_real_mnok"] = fields.field_id.map(subtotals)
    for label, errors in (
        ("complete", held_out_errors(fields)),
        ("including incomplete", held_out_errors(fields, "available_real_mnok")),
    ):
        print(
            f"{len(errors)} {label} histories, held-out median absolute "
            f"percentage error {errors.regression.median():.1%} for log regression "
            f"and {errors.per_boe.median():.1%} for median cost per boe"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument(
        "--check", action="store_true", help="report on saved CSVs offline"
    )
    args = parser.parse_args()
    if not args.check:
        refresh(args.output)
    report(args.output)
