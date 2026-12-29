"""Calendar-year selection and coverage for normalised incident tables."""
import logging
from typing import List

import pandas as pd

logger = logging.getLogger(__name__)


def filter_by_year(df: pd.DataFrame, year: int) -> pd.DataFrame:
    """Filter DataFrame rows to the specified calendar year in incident_date."""
    if "incident_date" not in df.columns:
        raise ValueError("year filter requires incident_date")
    dates = pd.to_datetime(df["incident_date"], errors="coerce", format="mixed")
    excluded = int(dates.isna().sum())
    if excluded:
        logger.warning("Year filter excluded %d records with missing or invalid dates", excluded)
    selected = df.loc[dates.dt.year == year].copy()
    selected.attrs["excluded_undated"] = excluded
    return selected


def describe_incidents(df: pd.DataFrame) -> dict:
    """
    Return a brief summary dict describing a normalised DataFrame.

    Args:
        df: Normalised MAIB DataFrame.

    Returns:
        Dict with keys: total_records, undated_records, date_range, vessel_types, columns_present.
    """
    if df.empty:
        return {
            "total_records": 0,
            "undated_records": 0,
            "date_range": None,
            "vessel_types": [],
            "columns_present": [],
        }

    date_range = None
    undated = len(df)
    if "incident_date" in df.columns:
        dates = pd.to_datetime(df["incident_date"], errors="coerce", format="mixed").dropna()
        undated -= len(dates)
        if not dates.empty:
            date_range = (
                dates.min().date().isoformat(),
                dates.max().date().isoformat(),
            )

    vessel_types: List[str] = []
    if "vessel_type" in df.columns:
        vessel_types = sorted(df["vessel_type"].dropna().unique().tolist())

    return {
        "total_records": len(df),
        "undated_records": undated,
        "date_range": date_range,
        "vessel_types": vessel_types,
        "columns_present": list(df.columns),
    }
