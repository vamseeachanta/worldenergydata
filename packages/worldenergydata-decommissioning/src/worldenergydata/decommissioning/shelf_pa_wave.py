# ABOUTME: Older GoM shelf fields from the all-fields atlas, binned by late-life screen.
# ABOUTME: Prices each field's wells with the well_p_and_a cost model at its water depth.

"""Pure functions for the shelf P&A liability bins (issue #777); no file IO."""
from __future__ import annotations

import numbers

import numpy as np
import pandas as pd

from worldenergydata.decommissioning.cost_model import DecommissioningCostEstimator
from worldenergydata.decommissioning.late_life import LateLifeIdentifier

# MMS 2002-021, p. 1 defines deepwater as >= 1,000 ft. This screen uses
# shallower fields as a shelf proxy. Both sources retrieved 2027-01-01.
# https://www.boem.gov/sites/default/files/boem-newsroom/Library/Publications/2002/2002-021.pdf#page=13
SHELF_MAX_WATER_DEPTH_FT = 1000.0
# NIST defines one international foot as exactly 0.3048 m.
# https://www.nist.gov/pml/us-surveyfoot/revised-unit-conversion-factors
FT_PER_M = 3.280839895
NO_HISTORY_BIN = "no_production_history"
UNKNOWN_FINAL_MONTH_BIN = "unknown_final_month"
_ATLAS_COLUMNS = ("FIELD_CODE", "WATER_DEPTH_AVG", "FIRST_PRODUCTION", "WELL_COUNT")
_PRODUCTION_COLUMNS = ("year", "month", "oil_bbl")


def _numeric_column(atlas: pd.DataFrame, name: str) -> pd.Series:
    """Float column; NaN/None/pd.NA stay NaN; non-real, infinite or negative raise.

    Refused: booleans (also NumPy), timedelta (np.timedelta64 is a NumPy
    integer, so it is named here), datetime, complex, masked and text values.
    """
    col = atlas[name]
    for value in col:
        if (
            value is None
            or value is pd.NA
            or (isinstance(value, float) and np.isnan(value))
        ):
            continue
        if isinstance(value, (bool, np.bool_, np.timedelta64)) or not isinstance(
            value, numbers.Real
        ):
            raise TypeError(f"{name} must hold real numbers, got {value!r}")
    out = pd.Series(
        [np.nan if v is None or v is pd.NA else v for v in col],
        index=col.index,
        dtype="float64",
        name=name,
    )
    if np.isinf(out).any() or (out < 0).any():
        raise ValueError(f"{name} must be finite and not negative")
    return out


def select_older_shelf_fields(
    atlas: pd.DataFrame, *, first_production_before: int
) -> pd.DataFrame:
    """Atlas rows on the shelf (< 1,000 ft) whose first atlas year is before a year.

    Accepted domain: FIELD_CODE as non-blank text; WATER_DEPTH_AVG (ft),
    FIRST_PRODUCTION and WELL_COUNT as finite non-negative real numbers
    (NumPy integers and floats included) or NaN/None/pd.NA, WELL_COUNT whole;
    the cutoff an int or NumPy integer.  Booleans, timedelta, datetime,
    complex, masked and text values are refused (``_numeric_column``).
    NaN depth or year drops the row.  The atlas starts at its first loaded
    year, so a field may have produced before its FIRST_PRODUCTION.
    """
    if isinstance(
        first_production_before, (bool, np.bool_, np.timedelta64)
    ) or not isinstance(first_production_before, numbers.Integral):
        raise TypeError("first_production_before must be an integer year")
    missing = [c for c in _ATLAS_COLUMNS if c not in atlas.columns]
    if missing:
        raise KeyError(f"atlas is missing columns: {missing}")
    for code in atlas["FIELD_CODE"]:
        if not isinstance(code, str) or not code.strip():
            raise TypeError(f"FIELD_CODE must be non-blank text, got {code!r}")
    depth = _numeric_column(atlas, "WATER_DEPTH_AVG")
    first = _numeric_column(atlas, "FIRST_PRODUCTION")
    wells = _numeric_column(atlas, "WELL_COUNT")
    if not (wells.dropna() % 1 == 0).all():
        raise ValueError("WELL_COUNT must be a whole number of wells")
    keep = (depth < SHELF_MAX_WATER_DEPTH_FT) & (first < int(first_production_before))
    return atlas.loc[keep].copy()


def bin_by_late_life(
    fields: pd.DataFrame, production: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """One row per field: LateLifeIdentifier bin plus well_p_and_a liability.

    Accepted domain: ``fields`` with unique non-blank text FIELD_CODE and
    WATER_DEPTH_AVG (ft) / WELL_COUNT as in ``select_older_shelf_fields``
    (the shelf limit is not re-checked: any depth given is priced).
    ``production`` maps FIELD_CODE to a DataFrame with year and month
    (whole, month 1-12, never missing) and oil_bbl (bbl, finite and not
    negative, or NaN/None/pd.NA for a blank volume); all go through
    ``_numeric_column``.

    The bin is the screen trigger; ``no_production_history`` (flag None) when
    there is no history or every volume is blank; ``unknown_final_month``
    (flag None) when the last month is blank and no trigger fired, since the
    idle test could not be run.  Liability is WELL_COUNT x cost at the field
    depth; a NaN count or depth gives NaN, not 0.
    """
    for code in fields["FIELD_CODE"]:
        if not isinstance(code, str) or not code.strip():
            raise TypeError(f"FIELD_CODE must be non-blank text, got {code!r}")
    codes = list(fields["FIELD_CODE"])
    if len(set(codes)) != len(codes):
        raise ValueError("FIELD_CODE has duplicate rows; liability would double")
    depth = _numeric_column(fields, "WATER_DEPTH_AVG")
    wells = _numeric_column(fields, "WELL_COUNT")
    if not (wells.dropna() % 1 == 0).all():
        raise ValueError("WELL_COUNT must be a whole number of wells")
    if not all(isinstance(df, pd.DataFrame) for df in production.values()):
        raise TypeError("production values must be DataFrames")
    screened = {}
    for c in codes:
        if c not in production:
            continue
        df = production[c]
        missing = [col for col in _PRODUCTION_COLUMNS if col not in df.columns]
        if missing:
            raise KeyError(f"production for {c!r} is missing columns: {missing}")
        year = _numeric_column(df, "year")
        month = _numeric_column(df, "month")
        oil = _numeric_column(df, "oil_bbl")
        if year.isna().any() or month.isna().any():
            raise ValueError(f"production for {c!r} has a missing year or month")
        if not ((year % 1 == 0).all() and (month % 1 == 0).all()) or not (
            month.between(1, 12).all()
        ):
            raise ValueError(f"production for {c!r}: year/month must be whole, 1-12")
        if oil.notna().any():
            screened[c] = pd.DataFrame(
                {"year": year, "month": month, "oil_bbl": oil}
            ).reset_index(drop=True)
    results = {
        a.field_name: a
        for a in LateLifeIdentifier().screen_portfolio(screened, region="gom")
    }
    est = DecommissioningCostEstimator()
    rows = []
    for code, wd_ft, n_wells in zip(codes, depth, wells):
        cost = est.estimate(
            "well_p_and_a", water_depth_m=wd_ft / FT_PER_M, region="gom"
        ).estimated_cost_musd
        a = results.get(code)
        if a is None:
            bin_, flag = NO_HISTORY_BIN, None
        elif a.trigger == "none" and a.production_data_status != "available":
            bin_, flag = UNKNOWN_FINAL_MONTH_BIN, None
        else:
            bin_, flag = a.trigger, bool(a.late_life_flag)
        rows.append(
            {
                "field_code": code,
                "water_depth_ft": wd_ft,
                "well_count": n_wells,
                "bin": bin_,
                "late_life_flag": flag,
                "cost_per_well_musd": cost,
                "liability_musd": n_wells * cost,
            }
        )
    out = pd.DataFrame(rows)
    if not out.empty:  # keep True/False/None as Python objects, never np.bool_
        out["late_life_flag"] = pd.Series(
            [r["late_life_flag"] for r in rows], index=out.index, dtype=object
        )
    return out
