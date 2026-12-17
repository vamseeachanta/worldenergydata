"""Two worked examples for the open metocean catalogue (keyless, live data).

Example 1: one year of NOAA NDBC buoy 42001 (central Gulf of Mexico) records,
           summarised as monthly workability at two Hs limits.
Example 2: the WAVEWATCH III global model at the grid node nearest the buoy,
           compared hour by hour with the buoy for the same year.

Run from the repository root:

    PYTHONPATH=packages/worldenergydata-metocean/src:packages/worldenergydata-core/src \
        python examples/metocean/open_catalogue_tap_in.py --year 2025

Writes examples/metocean/open_catalogue_tap_in.json. No account or key is
needed. Screening only: one year at one buoy is not a design basis.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from worldenergydata.metocean.open_catalogue import (
    compare_series,
    fetch_ndbc_stdmet,
    fetch_ww3_point,
    get_source,
    monthly_workability,
)

STATION = "42001"
STATION_LAT, STATION_LON = 25.922, -89.638  # NDBC station page, checked 2026-12-17
LIMITS_M = (1.5, 2.5)


def _table(df):
    return {
        int(m): {k: (None if pd.isna(v) else round(float(v), 4)) for k, v in row.items()}
        for m, row in df.iterrows()
    }


def main(year: int, out: Path) -> dict:
    buoy = fetch_ndbc_stdmet(STATION, year)
    hs_buoy = buoy["hs"].dropna()
    ex1 = {
        "source": get_source("ndbc_stdmet").name,
        "station": STATION,
        "year": year,
        "records": len(buoy),
        "valid_hs_records": len(hs_buoy),
        "valid_hs_hours": hs_buoy.index.floor("h").nunique(),
        "first_valid_hs_time": hs_buoy.index[0].isoformat(),
        "hs_mean": round(float(hs_buoy.mean()), 3),
        "hs_max": round(float(hs_buoy.max()), 3),
        "hs_max_time": hs_buoy.idxmax().isoformat(),
        "monthly": {str(lim): _table(monthly_workability(hs_buoy, lim)) for lim in LIMITS_M},
    }

    ww3 = fetch_ww3_point(STATION_LAT, STATION_LON, f"{year}-01-01", f"{year}-12-31T23:00")
    node = {"lat": float(ww3["latitude"].iloc[0]), "lon": float(ww3["longitude"].iloc[0]) - 360.0}
    stats = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in compare_series(hs_buoy, ww3["hs"]).items()}

    def hourly(series):
        series = series.dropna()
        return series.groupby(series.index.floor("h")).first()

    pair = pd.concat([hourly(hs_buoy), hourly(ww3["hs"])], axis=1, join="inner",
                     keys=["buoy", "model"]).dropna()
    matched = {}
    for lim in LIMITS_M:
        below = (pair <= lim).groupby(pair.index.month).mean()
        matched[str(lim)] = {
            int(m): {"hours": int((pair.index.month == m).sum()),
                     "buoy_share_below": round(float(r["buoy"]), 4),
                     "model_share_below": round(float(r["model"]), 4)}
            for m, r in below.iterrows()
        }
    peak = hourly(hs_buoy).idxmax()
    ex2 = {
        "buoy_peak_hour": peak.isoformat(),
        "buoy_peak_hs": round(float(hourly(hs_buoy).max()), 3),
        "model_hs_at_buoy_peak": (round(float(hourly(ww3["hs"]).get(peak)), 3)
                                  if peak in hourly(ww3["hs"]).index else None),
        "model_max_hs": round(float(ww3["hs"].max()), 3),
        "model_max_time": ww3["hs"].idxmax().isoformat(),
        "monthly_matched": matched,
        "source": get_source("ww3_pacioos").name,
        "grid_node": node,
        "model_hours": int(ww3["hs"].notna().sum()),
        "hs_comparison": stats,
        "monthly_model": {str(lim): _table(monthly_workability(ww3["hs"], lim)) for lim in LIMITS_M},
    }
    result = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "example_1_buoy_workability": ex1,
        "example_2_model_vs_buoy": ex2,
    }
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--year", type=int, default=2025)
    parser.add_argument("--out", type=Path, default=Path(__file__).with_name("open_catalogue_tap_in.json"))
    args = parser.parse_args()
    res = main(args.year, args.out)
    e1, e2 = res["example_1_buoy_workability"], res["example_2_model_vs_buoy"]
    print(f"Buoy {e1['station']} {e1['year']}: {e1['valid_hs_records']} valid Hs records, "
          f"mean {e1['hs_mean']} m, max {e1['hs_max']} m at {e1['hs_max_time']}")
    print(f"WW3 node {e2['grid_node']}: {e2['hs_comparison']}")
