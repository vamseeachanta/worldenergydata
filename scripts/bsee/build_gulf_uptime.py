"""Build US Gulf uptime tables from annual OGOR-A and two BSEE well archives."""

from __future__ import annotations

import argparse
import hashlib
import time
from pathlib import Path

import pandas as pd

from worldenergydata.bsee.analysis.annual_duration_summary import _integer
from worldenergydata.bsee.analysis.completion_intervention.activity import read_archive
from worldenergydata.bsee.analysis.gulf_uptime import uptime_tables, well_months
from worldenergydata.bsee.borehole_status_fetch import fetch_file
from worldenergydata.bsee.data.refresh.url_registry import (
    BSEE_BASE_URL,
    get_ogor_a_specs,
    get_regular_specs,
)
from worldenergydata.lower_tertiary.v30_reproducer import load_ogor_files

YEARS = range(2005, 2027)
OUTPUT = Path("data/modules/bsee/gulf_uptime")


def _sources(years):
    urls = {Path(s.zip_url).name: s.zip_url for s in get_ogor_a_specs()}
    for year in years:
        name = f"ogora{year}delimit.zip"
        yield year, urls.get(name, urls["ogoradelimit.zip"])
    yield "mv_boreholes_all", next(
        s.zip_url for s in get_regular_specs() if s.bin_dir == "borehole"
    )
    yield "mv_eor_mainquery", f"{BSEE_BASE_URL}/Well/Files/eWellEORRawData.zip"


def _year(path, year):
    """Read one ZIP Path covering the requested integer production year."""
    year = _integer(year, "year")
    data = load_ogor_files([path], oil_policy="uptime")
    dates = data.date
    if dates.isna().any() or not dates.dt.year.eq(year).all():
        raise ValueError(f"{path.name} does not cover the expected year {year}")
    last = 12 if year < YEARS[-1] else dates.dt.month.max()
    if set(dates.dt.month) != set(range(1, last + 1)):
        raise ValueError(f"missing months in {path.name}")
    return well_months(data)


def build(raw_dir, output, *, years=YEARS, download=False):
    """Build from directory Paths, consecutive integer years and a bool download flag."""
    if not isinstance(raw_dir, Path) or not isinstance(output, Path):
        raise TypeError("raw_dir and output must be Paths")
    if not isinstance(download, bool):
        raise TypeError("download must be a boolean")
    years = [_integer(year, "year") for year in years]
    if (
        not years
        or years != list(range(years[0], years[0] + len(years)))
        or not set(years) <= set(YEARS)
    ):
        raise ValueError("expected consecutive years within the observation window")
    sources, chunks, tables = [], [], {}
    for key, url in _sources(years):
        path = raw_dir / Path(url).name
        if download:
            if sources:
                time.sleep(1)
            fetch_file(url, path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        sources.append({"source_url": url, "sha256": digest})
        if isinstance(key, int):
            chunks.append(_year(path, key))
        else:
            tables.update(read_archive(path, [key]))
    results = uptime_tables(
        pd.concat(chunks, ignore_index=True),
        tables["mv_boreholes_all"],
        tables["mv_eor_mainquery"],
    )
    output.mkdir(parents=True, exist_ok=True)
    results["sources"] = pd.DataFrame(sources)
    for name, table in results.items():
        table.to_csv(
            output / f"{name}.csv",
            index=False,
            float_format="%.6f",
            lineterminator="\n",
        )
    print(results["depth"].query("first_period == 'all'").to_string(index=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument(
        "--download", action="store_true", help="Use a new raw directory"
    )
    args = parser.parse_args()
    build(args.raw_dir, args.output, download=args.download)
