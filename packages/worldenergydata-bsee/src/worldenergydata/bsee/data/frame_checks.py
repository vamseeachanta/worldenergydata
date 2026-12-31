"""Frame-level checks for the BSEE borehole (well) table, with pandera (#2598).

The per-row pydantic models in ``bsee.data.schemas`` cannot express rules that
span rows or columns. This module adds a pandera schema for the BSEE borehole
file (``data/modules/bsee/current/wells/well_data.csv``; source: BSEE Data
Center, Borehole dataset, https://www.data.bsee.gov/Main/Well.aspx, public
domain US Government data) and runs it at the loader boundary.

Report mode is the default: failures are logged and returned, never raised, so
a loader keeps working while the schema beds in. pandera is an optional extra
(``worldenergydata-bsee[validate]``); without it the check reports itself as
skipped.

Rules (each is ours, an inference from the published file, not a BSEE rule):

* ``API_WELL_NUMBER``: 12 digits, unique (one row per borehole).
* ``WATER_DEPTH``: 0 to 12,000 ft when present. The deepest GoM well on file is
  10,141 ft (retrieved 2026-12-19).
* ``WELL_BORE_TVD`` is not deeper than ``BH_TOTAL_MD`` (1 ft tolerance).
* Gulf of Mexico rows (``REGION_CODE`` G) lie in the box 23-31.5 N,
  98-81 W. Pacific (P), Alaska (A) and Atlantic (Y) rows are outside that box
  by nature, so the box applies to region G only.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Union

import pandas as pd

logger = logging.getLogger(__name__)

GOM_REGION_CODE = "G"
GOM_LAT_RANGE = (23.0, 31.5)
GOM_LON_RANGE = (-98.0, -81.0)
WATER_DEPTH_RANGE_FT = (0.0, 12000.0)
TVD_MD_TOLERANCE_FT = 1.0

_NUMERIC_COLUMNS = (
    "WATER_DEPTH",
    "BH_TOTAL_MD",
    "WELL_BORE_TVD",
    "SURF_LATITUDE",
    "SURF_LONGITUDE",
    "BOTM_LATITUDE",
    "BOTM_LONGITUDE",
)


def _pandera():
    """Return the pandera pandas namespace, or None when not installed."""
    try:
        import pandera.pandas as pa  # pandera >= 0.24
    except ImportError:
        try:
            import pandera as pa  # older layout
        except ImportError:
            return None
    return pa


def pandera_available() -> bool:
    return _pandera() is not None


def _numeric(df: pd.DataFrame, column: str) -> pd.Series:
    if column not in df.columns:
        return pd.Series(float("nan"), index=df.index)
    return pd.to_numeric(df[column], errors="coerce")


def _in_box_or_missing(df: pd.DataFrame, lat_col: str, lon_col: str) -> pd.Series:
    """Check each available coordinate independently for Gulf rows."""
    region = df.get("REGION_CODE", pd.Series("", index=df.index)).astype(str)
    lat, lon = _numeric(df, lat_col), _numeric(df, lon_col)
    lat_ok = lat.isna() | lat.between(*GOM_LAT_RANGE)
    lon_ok = lon.isna() | lon.between(*GOM_LON_RANGE)
    return (region.str.strip() != GOM_REGION_CODE) | (lat_ok & lon_ok)


def well_frame_schema():
    """Build the pandera schema for the BSEE borehole frame.

    Raises ImportError when pandera is not installed.
    """
    pa = _pandera()
    if pa is None:
        raise ImportError(
            "pandera is not installed; install worldenergydata-bsee[validate]"
        )
    return pa.DataFrameSchema(
        columns={
            "API_WELL_NUMBER": pa.Column(
                str,
                checks=pa.Check.str_matches(r"^\d{12}$"),
                unique=True,
                report_duplicates="exclude_first",
                nullable=False,
            ),
            "WATER_DEPTH": pa.Column(
                float,
                checks=pa.Check.in_range(*WATER_DEPTH_RANGE_FT),
                nullable=True,
                required=False,
            ),
        },
        checks=[
            pa.Check(
                lambda df: _in_box_or_missing(df, "SURF_LATITUDE", "SURF_LONGITUDE"),
                name="gom_surface_location_in_box",
            ),
            pa.Check(
                lambda df: _in_box_or_missing(df, "BOTM_LATITUDE", "BOTM_LONGITUDE"),
                name="gom_bottom_location_in_box",
            ),
            pa.Check(
                lambda df: ~(
                    _numeric(df, "WELL_BORE_TVD")
                    > _numeric(df, "BH_TOTAL_MD") + TVD_MD_TOLERANCE_FT
                ),
                name="tvd_not_deeper_than_md",
            ),
        ],
        coerce=False,
        strict=False,
    )


def _prepare(df: pd.DataFrame) -> tuple[pd.DataFrame, list[dict]]:
    failures = []
    out = df.copy()
    if "API_WELL_NUMBER" in out.columns:
        out["API_WELL_NUMBER"] = out["API_WELL_NUMBER"].astype(str).str.strip()
    for column in _NUMERIC_COLUMNS:
        if column in out.columns:
            raw = df[column]
            out[column] = pd.to_numeric(raw, errors="coerce").astype(float)
            unparsed = raw[raw.notna() & out[column].isna()]
            for index, value in unparsed.items():
                if str(value).strip() not in ("", "*****"):
                    failures.append(
                        {
                            "check": "invalid_numeric",
                            "column": column,
                            "index": index,
                            "value": value,
                        }
                    )
    return out, failures


def check_well_frame(df: pd.DataFrame, *, raise_on_error: bool = False) -> dict:
    """Validate a BSEE borehole frame and report the failures.

    Returns ``{"status": "passed" | "failed" | "skipped", "rows": n,
    "failures": [{"check", "column", "index", "value"}, ...]}``. Report mode
    (default) logs a warning on failure; ``raise_on_error=True`` raises
    ``ValueError`` instead.
    """
    report: dict[str, Any] = {"status": "skipped", "rows": int(len(df)), "failures": []}
    pa = _pandera()
    if pa is None:
        logger.info("BSEE well frame check skipped: pandera not installed")
        return report

    from pandera.errors import SchemaErrors

    prepared, failures = _prepare(df)
    schema_error = None
    try:
        well_frame_schema().validate(prepared, lazy=True)
    except SchemaErrors as exc:
        schema_error = exc
        cases = exc.failure_cases
        seen = set()
        for row in cases.to_dict("records"):
            check = str(row.get("check"))
            index = None if pd.isna(row.get("index")) else row.get("index")
            frame_wide = row.get("schema_context") == "DataFrameSchema"
            if frame_wide:
                # A frame-wide check lists every cell of a failing row; keep one.
                if (check, index) in seen:
                    continue
                seen.add((check, index))
            failures.append(
                {
                    "check": check,
                    "column": None if frame_wide else row.get("column"),
                    "index": index,
                    "value": (
                        None
                        if frame_wide or pd.isna(row.get("failure_case"))
                        else row.get("failure_case")
                    ),
                }
            )
    if failures or schema_error is not None:
        report["status"] = "failed"
        report["failures"] = failures
        message = (
            f"BSEE well frame check: {len(failures)} failure(s) "
            f"in {report['rows']} rows"
        )
        if raise_on_error:
            raise ValueError(message) from schema_error
        logger.warning(message)
        return report
    report["status"] = "passed"
    return report


def load_well_frame(
    path: Union[str, Path], *, check: bool = True, raise_on_error: bool = False
) -> tuple[pd.DataFrame, dict]:
    """Read a BSEE borehole CSV with API numbers as text, then check it.

    Returns ``(frame, report)``. The frame is returned as read (no rows are
    dropped or changed); the report says what the schema found.
    """
    df = pd.read_csv(path, dtype={"API_WELL_NUMBER": str})
    if not check:
        return df, {"status": "not_run", "rows": int(len(df)), "failures": []}
    return df, check_well_frame(df, raise_on_error=raise_on_error)
