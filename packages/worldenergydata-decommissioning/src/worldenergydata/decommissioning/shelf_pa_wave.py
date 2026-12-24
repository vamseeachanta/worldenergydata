# ABOUTME: Older GoM shelf fields from the all-fields atlas, binned by late-life screen.
# ABOUTME: Prices each field's wells with the well_p_and_a cost model at its water depth.

"""Shelf P&A liability bins for the GoM all-fields atlas (issue #777).

``select_older_shelf_fields`` keeps atlas rows in water shallower than the BOEM
deepwater line (1,000 ft) whose first atlas production year is before a cutoff.
``bin_by_late_life`` runs ``LateLifeIdentifier.screen_portfolio`` on each kept
field's monthly history and prices its wells with ``well_p_and_a`` (region gom)
at the field's average water depth.  Pure functions: no file IO.
"""

from __future__ import annotations

import numbers

import numpy as np
import pandas as pd

from worldenergydata.decommissioning.cost_model import DecommissioningCostEstimator
from worldenergydata.decommissioning.late_life import LateLifeIdentifier

SHELF_MAX_WATER_DEPTH_FT = 1000.0  # BOEM deepwater begins at 1,000 ft
FT_PER_M = 3.280839895
NO_HISTORY_BIN = "no_production_history"
_ATLAS_COLUMNS = ("FIELD_CODE", "WATER_DEPTH_AVG", "FIRST_PRODUCTION", "WELL_COUNT")


def _numeric_column(atlas: pd.DataFrame, name: str) -> pd.Series:
    """Return a float column; NaN/None stay NaN, other non-real values raise."""
    col = atlas[name]
    if (
        pd.api.types.is_bool_dtype(col)
        or pd.api.types.is_complex_dtype(col)
        or pd.api.types.is_datetime64_any_dtype(col)
        or pd.api.types.is_timedelta64_dtype(col)
    ):
        raise TypeError(f"{name} must hold real numbers, got dtype {col.dtype}")
    for value in col:
        if value is None or value is pd.NA or (isinstance(value, float) and np.isnan(value)):
            continue
        if isinstance(value, (bool, np.bool_)) or not isinstance(value, numbers.Real):
            raise TypeError(f"{name} must hold real numbers, got {value!r}")
    out = col.astype("float64")
    if np.isinf(out).any():
        raise ValueError(f"{name} must be finite")
    return out


def select_older_shelf_fields(
    atlas: pd.DataFrame, *, first_production_before: int
) -> pd.DataFrame:
    """Return atlas rows on the shelf (< 1,000 ft) first producing before a year.

    Accepted input: a DataFrame with FIELD_CODE, WATER_DEPTH_AVG (ft),
    FIRST_PRODUCTION (year) and WELL_COUNT holding real numbers or NaN/None;
    ``first_production_before`` a Python or NumPy integer (not a boolean).
    Rows with NaN depth or year are dropped (not guessed).  The atlas starts in
    its first loaded year, so a field there may have produced earlier.
    """
    if isinstance(first_production_before, (bool, np.bool_)) or not isinstance(
        first_production_before, numbers.Integral
    ):
        raise TypeError("first_production_before must be an integer year")
    missing = [c for c in _ATLAS_COLUMNS if c not in atlas.columns]
    if missing:
        raise KeyError(f"atlas is missing columns: {missing}")
    depth = _numeric_column(atlas, "WATER_DEPTH_AVG")
    first = _numeric_column(atlas, "FIRST_PRODUCTION")
    wells = _numeric_column(atlas, "WELL_COUNT")
    if (wells < 0).any():
        raise ValueError("WELL_COUNT must not be negative")
    keep = (
        (depth >= 0)
        & (depth < SHELF_MAX_WATER_DEPTH_FT)
        & (first < int(first_production_before))
    )
    return atlas.loc[keep].copy()


def bin_by_late_life(
    fields: pd.DataFrame, production: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Screen and price each selected field; one row per field.

    ``production`` maps str(FIELD_CODE) to monthly year/month/oil_bbl history.
    The bin is the screen's trigger (none, decline_>80pct, idle_>12mo, both),
    or ``no_production_history`` when no history is given.  Liability is
    WELL_COUNT x well_p_and_a cost at the field depth; a missing WELL_COUNT
    gives NaN liability, never zero.
    """
    codes = [str(c) for c in fields["FIELD_CODE"]]
    screened = {c: production[c] for c in codes if c in production}
    results = {
        a.field_name: a
        for a in LateLifeIdentifier().screen_portfolio(screened, region="gom")
    }
    est = DecommissioningCostEstimator()
    depth = _numeric_column(fields, "WATER_DEPTH_AVG")
    wells = _numeric_column(fields, "WELL_COUNT")
    rows = []
    for code, wd_ft, n_wells in zip(codes, depth, wells):
        cost = est.estimate(
            "well_p_and_a", water_depth_m=wd_ft / FT_PER_M, region="gom"
        ).estimated_cost_musd
        a = results.get(code)
        rows.append(
            {
                "field_code": code,
                "water_depth_ft": wd_ft,
                "well_count": n_wells,
                "bin": a.trigger if a else NO_HISTORY_BIN,
                "late_life_flag": bool(a.late_life_flag) if a else None,
                "cost_per_well_musd": cost,
                "liability_musd": n_wells * cost,
            }
        )
    return pd.DataFrame(rows)


def summarize_bins(binned: pd.DataFrame) -> pd.DataFrame:
    """Roll field rows up by bin: fields, wells and liability (sums skip NaN)."""
    return (
        binned.groupby("bin", sort=True)
        .agg(
            fields=("field_code", "count"),
            wells=("well_count", "sum"),
            liability_musd=("liability_musd", "sum"),
            fields_unpriced=("liability_musd", lambda s: int(s.isna().sum())),
        )
        .reset_index()
    )
