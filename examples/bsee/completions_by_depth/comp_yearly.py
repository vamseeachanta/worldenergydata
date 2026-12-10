"""Build the COMP article's annual table from its verified count outputs.

The original count run supplies complete year by depth grids. Its separate
permit-kind count also retains unmatched water depths for the all-depth view.
The bar figures read count views that restate counts already in the table.
Run this file to refresh those views in a saved table without the archives.
"""

import argparse
import csv
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[2] / "packages/worldenergydata-bsee/src"))
from worldenergydata.bsee.series import BANDS, with_trends  # noqa: E402

TOTAL = "All water depths"
BAND_LABEL = {name.lower().replace(",", ""): name for name in BANDS}
KINDS = {"initial completion": "initial", "other completion work": "other"}
WORK = {
    "Recompletion": "recompletion",
    "Modify Perforations": "modify_perforations",
    "Reperforation": "reperforation",
}
COHORT = {
    "Exploratory wells": "exploratory_share",
    "Development wells": "development_share",
}
FLAGS = ("modify_perforations", "reperforation")
# Count views for the bar figures, each derived from counts in the same table.
VIEWS = {
    *(
        (f"{cohort}_{part}", TOTAL)
        for cohort in ("exploratory", "development")
        for part in ("with_initial", "without_initial")
    ),
    *(("completion_approvals", band) for band in BANDS),
    *((flag, TOTAL) for flag in FLAGS),
}


def rows(directory, stem):
    with (directory / f"{stem}.csv").open(encoding="utf-8", newline="") as stream:
        yield from csv.DictReader(stream)


def annual_series(directory, drilled):
    """Return value, five-year mean and underlying counts for each date and series."""
    summary = json.loads((directory / "summary.json").read_text(encoding="utf-8"))
    partial = summary["partial_year"]
    years = range(
        summary["first_full_year"], (partial or summary["last_full_year"]) + 1
    )
    series = defaultdict(dict)

    def add(metric, band, year, events, denominator=None, multiplier=1):
        year = int(year)
        if year not in years or year in series[metric, band]:
            raise ValueError(f"unexpected or duplicate year: {metric}, {band}, {year}")
        if events < 0 or (denominator is not None and denominator < 0):
            raise ValueError("negative count in annual series")
        value = (
            (multiplier * events / denominator if denominator else None)
            if denominator is not None
            else events
        )
        series[metric, band][year] = dict(
            group=f"{metric}|{band}",
            metric=metric,
            band=band,
            year=year,
            partial=int(year == partial),
            events=events,
            denominator=denominator,
            availability="unavailable" if value is None else "verified",
            value=value,
        )

    totals = defaultdict(dict)
    for row in rows(directory, "completion_approvals_by_year_band"):
        year, metric = int(row["year"]), KINDS[row["kind"]]
        band = row["band"]
        n = int(row["approvals"])
        by_band = totals[year, metric]
        if band in by_band or n < 0:
            raise ValueError("duplicate or negative completion approval cell")
        by_band[band] = n
        if band != "no depth":
            add(metric, BAND_LABEL[band], year, n)
    for (year, metric), counts in totals.items():
        if counts.keys() != {*BAND_LABEL, "no depth"}:
            raise ValueError("incomplete water-depth coverage for all-depth count")
        add(metric, TOTAL, year, sum(counts.values()))

    for row in rows(directory, "02_recompletion_by_period"):
        add(WORK[row["group"]], row["band"], row["year"], int(row["count"]))
    for row in rows(directory, "03_approvals_per_well"):
        add(
            "approvals_per_well",
            row["band"],
            row["year"],
            int(row["completion_approvals"]),
            int(row["january_well_years"]),
        )
    for row in rows(directory, "04_drilled_to_completed"):
        add(
            COHORT[row["group"]],
            row["band"],
            row["year"],
            int(row["with_initial_completion_approval"]),
            int(row["wells_first_drilled"]),
            100,
        )

    for year in years:
        # write_trend_tables rejects a recompletion with unresolved depth.
        add(
            "recompletion",
            TOTAL,
            year,
            sum(series["recompletion", b][year]["events"] for b in BANDS),
        )
    for group, observations in drilled.items():
        # Include wells without a depth; pool numerators and denominators by first spud.
        approved, wells = Counter(), Counter()
        for observation in observations:
            year = observation["year"]
            approved[year] += observation["count"]
            wells[year] += observation["exposure"]
        for year in years:
            add(COHORT[group], TOTAL, year, approved[year], wells[year], 100)

    expected = {
        (m, b)
        for m in (
            *KINDS.values(),
            *WORK.values(),
            *COHORT.values(),
            "approvals_per_well",
        )
        for b in BANDS
    }
    expected.update(
        (m, TOTAL) for m in (*KINDS.values(), "recompletion", *COHORT.values())
    )
    if set(series) != expected:
        raise ValueError("unexpected annual measure or water-depth coverage")
    result = []
    for key, cells in sorted(series.items()):
        if set(cells) != set(years):
            raise ValueError(f"incomplete calendar for {key}")
        result.extend(cells[y] for y in years)
    _add_means(result, partial)
    return with_views(result, partial)


def _add_means(rows, partial):
    # Keep integer counts, denominators and raw annual values in their native types.
    # Only the rolling mean comes from the kit's numeric table.
    by_key = {(row["group"], int(row["year"])): row for row in rows}
    for trend in with_trends(rows, partial_year=partial).itertuples(index=False):
        by_key[trend.group, trend.year]["moving_average"] = (
            None if math.isnan(trend.moving_average) else trend.moving_average
        )


def count_views(rows):
    """Restate counts behind the rates as plain annual counts for the bar figures.

    Drilled wells split into those with and without an initial completion
    approval. The standing-well rate numerator is restated by band. Perforation
    flags sum over the four bands; the count run rejects a flagged permit
    without a band, so that sum is the all-depth count.
    """
    cells = {(r["metric"], r["band"], int(r["year"])): r for r in rows}
    years = sorted({y for (m, b, y) in cells if (m, b) == ("initial", TOTAL)})
    views = []

    def view(metric, band, year, events):
        if events < 0:
            raise ValueError(f"negative count view: {metric}, {band}, {year}")
        views.append(
            dict(
                group=f"{metric}|{band}",
                metric=metric,
                band=band,
                year=year,
                partial=int(cells["initial", TOTAL, year]["partial"]),
                events=events,
                denominator=None,
                availability="verified",
                value=events,
            )
        )

    for year in years:
        for cohort in ("exploratory", "development"):
            share = cells[f"{cohort}_share", TOTAL, year]
            approved, wells = int(share["events"]), int(share["denominator"])
            view(f"{cohort}_with_initial", TOTAL, year, approved)
            view(f"{cohort}_without_initial", TOTAL, year, wells - approved)
        for band in BANDS:
            events = int(cells["approvals_per_well", band, year]["events"])
            view("completion_approvals", band, year, events)
        for flag in FLAGS:
            events = sum(int(cells[flag, band, year]["events"]) for band in BANDS)
            view(flag, TOTAL, year, events)
    return views


def with_views(rows, partial):
    """Replace any count views with fresh ones and keep the table's sort order."""
    base = [r for r in rows if (r["metric"], r["band"]) not in VIEWS]
    views = count_views(base)
    if {(v["metric"], v["band"]) for v in views} != VIEWS:
        raise ValueError("incomplete count views")
    _add_means(views, partial)
    return sorted(base + views, key=lambda r: (r["metric"], r["band"], int(r["year"])))


def _write(path, results):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, results[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)


def write_annual_trends(directory, drilled):
    results = annual_series(directory, drilled)
    yearly = directory / "yearly"
    yearly.mkdir(exist_ok=True)
    _write(yearly / "annual_trends.csv", results)


def refresh_views(path):
    """Rebuild the count views of a saved annual table; other rows keep their text."""
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    (partial,) = {int(r["year"]) for r in rows if r["partial"] == "1"} or {None}
    _write(path, with_views(rows, partial))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=refresh_views.__doc__)
    parser.add_argument(
        "--csv", type=Path, default=ROOT / "output/yearly/annual_trends.csv"
    )
    refresh_views(parser.parse_args().csv)
