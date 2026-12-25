#!/usr/bin/env python
"""ABOUTME: Bin older GoM shelf fields from the all-fields atlas by late-life screen (#777).
ABOUTME: Reads the atlas CSV and OGOR-A bins; writes one priced row per field to CSV.

Usage::

    python scripts/bsee/generate_all_fields_atlas.py --out reports/bsee/all_fields
    python scripts/decommissioning/build_shelf_pa_bins.py

Inputs are BSEE public data that is not in git (run
``scripts/refresh_bsee_all.py`` first).  Fields come from
``select_older_shelf_fields`` (water depth < 1,000 ft and first atlas year
before ``--first-production-before``; default 1997, i.e. already producing in
1996, the atlas's first year).  Monthly oil per field is summed from the raw
OGOR-A rows and screened by ``LateLifeIdentifier.screen_portfolio`` inside
``bin_by_late_life``, which also prices each field's wells with the
``well_p_and_a`` cost model.  Nothing is filled in: a field with no OGOR-A
rows is binned ``no_production_history``.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from worldenergydata.bsee.data.sources.bin.ogor_production_loader import (
    load_ogor_bin,
    parse_ogor_numeric,
)
from worldenergydata.common.data_resolver import get_module_data_safe
from worldenergydata.decommissioning.shelf_pa_wave import (
    _numeric_column,
    bin_by_late_life,
    select_older_shelf_fields,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ATLAS = PROJECT_ROOT / "reports/bsee/all_fields/gom_all_fields_atlas.csv"
DEFAULT_OUT = PROJECT_ROOT / "reports/decommissioning/shelf_pa_bins.csv"
_OGOR_COLUMNS = ("BOEM_FIELD", "PRODUCTION_DATE", "MON_O_PROD_VOL")


def _ogor_number(raw: pd.DataFrame, name: str) -> pd.Series:
    """Parse an OGOR-A column: text or real numbers, finite and not negative.

    Non-text cells go through ``_numeric_column`` (refuses booleans, complex,
    datetime, timedelta, masked, infinite and negative values); text goes
    through ``parse_ogor_numeric``, and unparseable text is refused.
    """
    col = raw[name]
    is_text = col.map(lambda v: isinstance(v, str)).astype(bool)
    _numeric_column(raw.loc[~is_text, [name]], name)
    values, unparsed = parse_ogor_numeric(col.astype(object))
    if unparsed:
        raise ValueError(f"{name} has {unparsed} unparseable values")
    values = values.astype("float64")
    if np.isinf(values).any() or (values < 0).any():
        raise ValueError(f"{name} must be finite and not negative")
    return values


def monthly_oil_by_field(raw: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Map BOEM field code -> year/month/oil_bbl, summed over completions.

    Accepts raw OGOR-A rows with BOEM_FIELD (text; blank or None rows are
    dropped, as they belong to no field), PRODUCTION_DATE (YYYYMM, month 1-12,
    required) and MON_O_PROD_VOL (bbl; blank stays NaN, never 0).
    """
    missing = [c for c in _OGOR_COLUMNS if c not in raw.columns]
    if missing:
        raise KeyError(f"OGOR-A rows are missing columns: {missing}")
    field = raw["BOEM_FIELD"]
    bad = field.map(lambda v: not (isinstance(v, str) or v is None or v is np.nan))
    if bad.any():
        raise TypeError(f"BOEM_FIELD must be text, got {field[bad].iloc[0]!r}")
    code = field.map(lambda v: v.replace('"', "").strip() if isinstance(v, str) else "")
    date = _ogor_number(raw, "PRODUCTION_DATE")
    month = date % 100
    if date.isna().any() or not month.between(1, 12).all():
        raise ValueError("PRODUCTION_DATE must be YYYYMM with a month 1-12")
    oil = _ogor_number(raw, "MON_O_PROD_VOL")
    frame = pd.DataFrame(
        {
            "field": code,
            "year": (date // 100).astype(int),
            "month": month.astype(int),
            "oil_bbl": oil,
        }
    )
    frame = frame[frame["field"] != ""]
    summed = (
        frame.groupby(["field", "year", "month"])["oil_bbl"]
        .sum(min_count=1)
        .reset_index()
    )
    return {
        f: g.drop(columns="field").reset_index(drop=True)
        for f, g in summed.groupby("field")
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--atlas-csv", type=Path, default=DEFAULT_ATLAS)
    p.add_argument("--data-dir", type=Path, default=None)
    p.add_argument("--start-year", type=int, default=1996)
    p.add_argument("--end-year", type=int, default=2025)
    p.add_argument("--first-production-before", type=int, default=1997)
    p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = p.parse_args(argv)

    data_dir = args.data_dir or (
        get_module_data_safe("bsee") / "bin" / "historical_production_yearly"
    )
    frames = [
        load_ogor_bin(data_dir / f"ogora{y}delimit.bin")
        for y in range(args.start_year, args.end_year + 1)
    ]
    frames = [f for f in frames if not f.empty]
    if not frames:
        raise SystemExit(f"no OGOR-A bins loaded from {data_dir}")
    production = monthly_oil_by_field(pd.concat(frames, ignore_index=True))

    atlas = pd.read_csv(args.atlas_csv, dtype={"FIELD_CODE": str})
    fields = select_older_shelf_fields(
        atlas, first_production_before=args.first_production_before
    )
    binned = bin_by_late_life(fields, production)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="") as fh:
        fh.write(
            f"# Older GoM shelf fields by late-life bin (issue #777); "
            f"atlas first year < {args.first_production_before}, depth < 1,000 ft; "
            f"OGOR-A {args.start_year}-{args.end_year}, {len(frames)} bins loaded\n"
        )
    binned.to_csv(args.out, mode="a", index=False)
    summary = binned.groupby("bin")["liability_musd"].agg(["size", "sum"])
    print(summary.to_string())
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
