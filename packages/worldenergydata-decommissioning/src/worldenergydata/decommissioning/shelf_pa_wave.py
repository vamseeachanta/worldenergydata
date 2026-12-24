# ABOUTME: Older GoM shelf fields from the all-fields atlas, binned by late-life screen.
# ABOUTME: Prices each field's wells with the well_p_and_a cost model at its water depth.

"""Pure functions for the shelf P&A liability bins (issue #777); no file IO."""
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
    """Float column; NaN/None stay NaN; non-real, infinite or negative raise."""
    col = atlas[name]
    for value in col:
        if (
            value is None
            or value is pd.NA
            or (isinstance(value, float) and np.isnan(value))
        ):
            continue
        if isinstance(value, (bool, np.bool_)) or not isinstance(value, numbers.Real):
            raise TypeError(f"{name} must hold real numbers, got {value!r}")
    out = col.astype("float64")
    if np.isinf(out).any() or (out < 0).any():
        raise ValueError(f"{name} must be finite and not negative")
    return out


def select_older_shelf_fields(
    atlas: pd.DataFrame, *, first_production_before: int
) -> pd.DataFrame:
    """Atlas rows on the shelf (< 1,000 ft) whose first atlas year is before a year.

    Accepts FIELD_CODE plus WATER_DEPTH_AVG (ft), FIRST_PRODUCTION and WELL_COUNT
    as non-negative real numbers or NaN/None, and an int or NumPy integer cutoff.
    NaN depth or year drops the row.  The atlas starts at its first loaded year,
    so a field may have produced before its FIRST_PRODUCTION.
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
    _numeric_column(atlas, "WELL_COUNT")
    keep = (depth < SHELF_MAX_WATER_DEPTH_FT) & (first < int(first_production_before))
    return atlas.loc[keep].copy()


def bin_by_late_life(
    fields: pd.DataFrame, production: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """One row per field: LateLifeIdentifier bin plus well_p_and_a liability.

    ``production`` maps str(FIELD_CODE) to a year/month/oil_bbl DataFrame.  The
    bin is the screen trigger, or ``no_production_history``.  Liability is
    WELL_COUNT x cost at the field depth; a NaN count or depth gives NaN, not 0.
    """
    codes = [str(c) for c in fields["FIELD_CODE"]]
    if not all(isinstance(df, pd.DataFrame) for df in production.values()):
        raise TypeError("production values must be DataFrames")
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
