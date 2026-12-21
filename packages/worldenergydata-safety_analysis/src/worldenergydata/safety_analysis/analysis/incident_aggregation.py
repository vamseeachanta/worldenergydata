"""
Incident Aggregation and Hurt Index

Aggregate safety incidents by time period, severity, work activity,
and compute hurt indices for comparative analysis.

Aggregate safety incidents by time period, severity, and work activity
using plain pandas.
"""

from typing import Dict, List, Optional

import pandas as pd

from worldenergydata.safety_analysis.constants import SeverityLevel

DEFAULT_SEVERITY_NUMERIC = {
    SeverityLevel.NO_HURT: 0,
    SeverityLevel.MINOR: 1,
    SeverityLevel.MODERATE: 2,
    SeverityLevel.SEVERE: 3,
    SeverityLevel.FATALITY: 4,
    SeverityLevel.MULTIPLE_FATALITIES: 5,
}


def _incident_times(values: pd.Series, column: str) -> pd.Series:
    """Parse incident times; a missing time raises instead of leaving the series.

    ``resample`` silently drops rows whose time is NaT, so a blank time made
    the period counts add up to fewer incidents than were supplied (#2511).
    """
    times = pd.to_datetime(values)
    missing = int(times.isna().sum())
    if missing:
        raise ValueError(
            f"{column}: {missing} of {len(values)} incidents have no time; "
            "they cannot be placed in a period"
        )
    return times


def aggregate_by_severity(
    incidents: pd.DataFrame,
    severity_column: str = "actual_severity",
    count_column: str = "asset_id",
) -> pd.DataFrame:
    """
    Count incidents grouped by severity level.

    Returns DataFrame with severity and count columns.
    """
    # dropna=False: an incident without a severity is a group of its own, not
    # dropped from the counts (issue #2511).
    agg = (
        incidents.groupby(severity_column, dropna=False)
        .agg({count_column: "size"})
        .reset_index()
    )
    agg.columns = [severity_column, "count"]
    return agg


def aggregate_by_time(
    incidents: pd.DataFrame,
    datetime_column: str = "occurred_at",
    freq: str = "D",
    count_column: str = "asset_id",
) -> pd.DataFrame:
    """
    Count incidents per time period.

    Args:
        incidents: Incident DataFrame.
        datetime_column: Column with datetime values.
        freq: Resampling frequency (D=daily, W=weekly, MS=monthly).
        count_column: Column to count.

    Returns:
        DataFrame with datetime index and count column.
    """
    df = incidents.copy()
    df[datetime_column] = _incident_times(df[datetime_column], datetime_column)
    df["_count"] = 1
    result = (
        df.set_index(datetime_column)
        .resample(freq)
        .agg({"_count": "sum"})
        .reset_index()
    )
    result.columns = [datetime_column, "count"]
    return result


def aggregate_by_group(
    incidents: pd.DataFrame,
    group_columns: List[str],
    count_column: str = "asset_id",
) -> pd.DataFrame:
    """
    Count incidents by arbitrary grouping columns.

    Args:
        incidents: Incident DataFrame.
        group_columns: Columns to group by.
        count_column: Column to count.

    Returns:
        DataFrame with group columns and count.
    """
    agg = (
        incidents.groupby(group_columns, dropna=False)
        .agg({count_column: "size"})
        .reset_index()
    )
    agg.columns = group_columns + ["count"]
    return agg


def compute_hurt_index(
    incidents: pd.DataFrame,
    group_column: str,
    severity_column: str = "actual_severity",
    severity_numeric_map: Optional[Dict[str, int]] = None,
) -> pd.DataFrame:
    """
    Compute a hurt index (sum of numeric severity) per group.

    The hurt index is a weighted sum of incidents by severity level:
    No Hurt=0, Minor=1, Moderate=2, Severe=3, Fatality=4, Multiple=5.

    Args:
        incidents: Incident DataFrame.
        group_column: Column to group by (e.g., work_activity, asset_id).
        severity_column: Column containing severity values.
        severity_numeric_map: Custom mapping of severity labels to numeric values.

    Returns:
        DataFrame with group_column, hurt_index and severity_missing columns.
        ``severity_missing`` counts incidents whose severity is missing or not
        in the map; they add nothing to ``hurt_index`` and are stated here
        rather than counted as "No Hurt" (issue #1873).
    """
    if severity_numeric_map is None:
        severity_numeric_map = {
            level.value: score for level, score in DEFAULT_SEVERITY_NUMERIC.items()
        }

    df = incidents.copy()
    numeric = df[severity_column].map(severity_numeric_map)
    df["_severity_numeric"] = numeric.fillna(0)
    df["_severity_missing"] = numeric.isna().astype(int)

    result = (
        df.groupby(group_column, dropna=False)
        .agg({"_severity_numeric": "sum", "_severity_missing": "sum"})
        .reset_index()
    )
    result.columns = [group_column, "hurt_index", "severity_missing"]
    return result


def compute_time_series_hurt_index(
    incidents: pd.DataFrame,
    datetime_column: str = "occurred_at",
    severity_column: str = "actual_severity",
    potential_severity_column: Optional[str] = "potential_severity",
    freq: str = "D",
    severity_numeric_map: Optional[Dict[str, int]] = None,
) -> pd.DataFrame:
    """
    Compute daily/weekly/monthly hurt index time series.

    Returns DataFrame with datetime, actual_hurt_index and
    actual_severity_missing columns, and optionally potential_hurt_index and
    potential_severity_missing. A ``*_severity_missing`` column counts incidents
    in the period whose severity is missing or not in the map; they add nothing
    to the index and are stated rather than counted as "No Hurt" (issue #1873).
    """
    if severity_numeric_map is None:
        severity_numeric_map = {
            level.value: score for level, score in DEFAULT_SEVERITY_NUMERIC.items()
        }

    df = incidents.copy()
    df[datetime_column] = _incident_times(df[datetime_column], datetime_column)
    actual = df[severity_column].map(severity_numeric_map)
    df["_actual_numeric"] = actual.fillna(0)
    df["_actual_missing"] = actual.isna().astype(int)

    result = (
        df.set_index(datetime_column)
        .resample(freq)
        .agg({"_actual_numeric": "sum", "_actual_missing": "sum"})
        .reset_index()
    )
    result.columns = [datetime_column, "actual_hurt_index", "actual_severity_missing"]

    if potential_severity_column and potential_severity_column in df.columns:
        potential = df[potential_severity_column].map(severity_numeric_map)
        df["_potential_numeric"] = potential.fillna(0)
        df["_potential_missing"] = potential.isna().astype(int)
        pot_result = (
            df.set_index(datetime_column)
            .resample(freq)
            .agg({"_potential_numeric": "sum", "_potential_missing": "sum"})
            .reset_index()
        )
        result["potential_hurt_index"] = pot_result["_potential_numeric"]
        result["potential_severity_missing"] = pot_result["_potential_missing"]

    return result
