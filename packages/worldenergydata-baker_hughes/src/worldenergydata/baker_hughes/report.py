# ABOUTME: Ingestion report generator for Baker Hughes data (WRK-1190).
# ABOUTME: Creates YAML-serializable dict with date range, record counts, and metadata.

"""Baker Hughes ingestion report generator."""

import os
from copy import deepcopy
from pathlib import Path
from typing import Any

import pandas as pd

from worldenergydata.baker_hughes.loader import (
    _validate_dimension_types,
    _validated_dates,
)
from worldenergydata.common.input_snapshot import freeze_inputs

# Evidence still needed before a workbook is qualified: knowledge pack
# section 10 and issue #1336. A digest gives byte identity only; none of
# these can be inferred from it.
_UNQUALIFIED_EVIDENCE = {
    "source_revision": "Permitted publisher workbook revision is not established.",
    "depth_units": "Source well-depth and water-depth units are not established.",
    "independent_counts": "Independent expected counts and their source are absent.",
    "signed_qa": "Signed QA evidence bound to this fingerprint is absent.",
}


def generate_workbook_evidence(path: str | os.PathLike[str]) -> dict[str, Any]:
    """Fingerprint a workbook file and list the evidence it still lacks.

    Accepts a ``str`` or ``os.PathLike`` naming a readable file. Any other
    type (None, bool, NumPy scalars, NaN, bytes, dates, masked values) raises
    TypeError. A missing file, a directory or empty text raises
    ``InputIntegrityError`` (a ValueError) with reason ``unreadable``.

    The SHA-256 digest (FIPS 180-4, August 2015) and byte size come from the
    repository's ``freeze_inputs`` helper. The function does not parse Excel,
    authenticate the publisher, verify a signature or bind the bytes to a
    loaded DataFrame, so every check and the overall status are always
    ``NOT_EVALUATED``. No local path or file name enters the result.
    """
    if not isinstance(path, (str, os.PathLike)):
        raise TypeError("path must be a str or os.PathLike")
    with freeze_inputs({"workbook": Path(path)}) as frozen:
        digest = frozen.sha256["workbook"]
        size = frozen.size["workbook"]
    return {
        "status": "NOT_EVALUATED",
        "fingerprint": {"algorithm": "sha256", "digest": digest, "size_bytes": size},
        "checks": {
            name: {"status": "NOT_EVALUATED", "reason": reason}
            for name, reason in _UNQUALIFIED_EVIDENCE.items()
        },
    }


def _dimension_completeness(
    df: pd.DataFrame, column: str, optional: bool
) -> tuple[dict[str, Any], list | None]:
    """Enumerate observed values separately from missing metadata."""
    if column not in df.columns:
        return {
            "status": "not_applicable" if optional else "incomplete",
            "reason": (
                "not_in_summary_schema" if optional else "missing_dimension_column"
            ),
            "missing_count": None,
        }, None

    _validate_dimension_types(df[column], column)
    missing = df[column].isna() | df[column].map(
        lambda value: isinstance(value, str) and not value.strip()
    )
    missing_count = int(missing.sum())
    if df.index.empty:
        reason = "empty_input"
    elif missing.all():
        reason = "all_values_missing"
    elif missing_count:
        reason = "missing_values"
    else:
        reason = None
    return {
        "status": "incomplete" if reason else "complete",
        "reason": reason,
        "missing_count": missing_count,
    }, sorted(df.loc[~missing, column].unique().tolist())


def generate_report(df: pd.DataFrame, source: str) -> dict[str, Any]:
    """Generate an ingestion report dict from a loaded DataFrame.

    Args:
        df: Loaded Baker Hughes DataFrame (pivot or summary).
        source: Label for the data source ('pivot' or 'summary').

    Returns:
        Dict suitable for YAML serialization with record counts,
        observed date bounds, and available dimensions. Completeness covers
        date values, dimensions and available loader schema metadata; it
        establishes neither source accuracy nor temporal/geographic coverage.
        Only source='summary' permits absent basin/country dimensions. Empty input, an absent
        date column, and missing date values are explicitly incomplete.
        Bounds are omitted when no dates are observed; partial bounds are
        retained with an incomplete status. Dates must already be parsed,
        as returned by the loaders; nonempty unparsed dates raise ValueError.
        Schema provenance is not_evaluated for frames without loader metadata.
    """
    report: dict[str, Any] = {
        "source": source,
        "record_count": len(df),
    }

    # Issue #1335, F13/F19; knowledge pack section 11 (2026-10-19):
    # complete date coverage requires nonempty input and no missing dates.
    # Counts are direct enumeration, with no engineering acceptance limit.
    missing_count = None
    if "date" in df.columns:
        missing_count = int(df["date"].isna().sum())

    if df.index.empty:
        reason = "empty_input"
    elif "date" not in df.columns:
        reason = "missing_date_column"
    elif df["date"].isna().all():
        reason = "all_dates_missing"
    elif df["date"].isna().any():
        reason = "missing_dates"
    else:
        reason = None

    report["completeness"] = {
        "date_range": {
            "status": "incomplete" if reason else "complete",
            "reason": reason,
            "missing_count": missing_count,
        }
    }

    if "date" in df.columns and df["date"].notna().any():
        if not pd.api.types.is_datetime64_any_dtype(df["date"]):
            raise ValueError("date values must already be parsed as pandas datetimes")
        # Reject times and timezones; .date() below would drop them silently.
        observed_dates = _validated_dates(df["date"], "date").dropna()
        report["date_range"] = {
            "min": str(observed_dates.min().date()),
            "max": str(observed_dates.max().date()),
        }

    dimensions = {}
    for column, output in (
        ("basin", "basins"),
        ("state", "states"),
        ("country", "countries"),
    ):
        coverage, values = _dimension_completeness(
            df, column, optional=source == "summary" and column != "state"
        )
        dimensions[output] = coverage
        if values is not None:
            report[output] = values

    schema = deepcopy(
        df.attrs.get(
            "schema_validation",
            {"status": "not_evaluated", "reason": "loader_metadata_unavailable"},
        )
    )
    report["completeness"].update({"dimensions": dimensions, "schema": schema})
    incomplete = (
        reason is not None
        or schema["status"] == "incomplete"
        or any(entry["status"] == "incomplete" for entry in dimensions.values())
    )
    report["completeness"]["status"] = "incomplete" if incomplete else "complete"

    return report
