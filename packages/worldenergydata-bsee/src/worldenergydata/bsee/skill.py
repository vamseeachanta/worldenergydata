"""
ABOUTME: Agent-callable wrapper for the BSEE field pipeline.
ABOUTME: Exposes bsee_field_pipeline(field_name, production_data=...) -> BseeFieldResult.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Union

import pandas as pd

from worldenergydata.common.exceptions import DataSourceNotConfiguredError

SKILL_NAME = "bsee_field_pipeline"

_PRODUCTION_COLUMNS = ["oil_bbl", "gas_mcf", "water_bbl"]

# ---------------------------------------------------------------------------
# Synthetic demonstration catalogue, used ONLY with synthetic=True.
# Covers the three most-referenced deepwater Gulf of Mexico fields; the
# profiles are invented decline curves, not BSEE observations.
# ---------------------------------------------------------------------------

_SYNTHETIC_FIELDS: dict[str, dict] = {
    "ATLANTIS": {
        "operator": "BP Exploration & Production Inc.",
        "first_year": 2007,
        "last_year": 2023,
        "peak_oil_bbl": 185_000,
        "peak_year": 2012,
        "peak_month": 6,
        "annual_decline_pct": 8.0,
    },
    "THUNDER HORSE": {
        "operator": "BP Exploration & Production Inc.",
        "first_year": 2008,
        "last_year": 2023,
        "peak_oil_bbl": 250_000,
        "peak_year": 2009,
        "peak_month": 3,
        "annual_decline_pct": 7.5,
    },
    "MARS": {
        "operator": "Shell Offshore Inc.",
        "first_year": 1996,
        "last_year": 2023,
        "peak_oil_bbl": 120_000,
        "peak_year": 1998,
        "peak_month": 9,
        "annual_decline_pct": 6.0,
    },
}

_DEFAULT_FIELD_META = {
    "operator": "Operator Unknown",
    "first_year": 2000,
    "last_year": 2023,
    "peak_oil_bbl": 50_000,
    "peak_year": 2005,
    "peak_month": 1,
    "annual_decline_pct": 7.0,
}


# ---------------------------------------------------------------------------
# Output type
# ---------------------------------------------------------------------------


@dataclass
class BseeFieldResult:
    """Structured result returned by :func:`bsee_field_pipeline`.

    Attributes:
        field_name: Normalised BSEE field name (upper-case).
        operator: Primary operator name ("unknown" if the supplied
            production data does not name one).
        data: Monthly production DataFrame with columns:
            year, month, oil_bbl, gas_mcf, water_bbl.
        summary: Aggregated statistics dict (includes ``data_kind``).
        source: "bsee" for caller-supplied production data; "synthetic"
            for the opt-in demonstration profile.
        data_kind: "observed" or "synthetic"; also set on
            ``data.attrs["data_kind"]`` and ``summary["data_kind"]``.
    """

    field_name: str
    operator: str
    data: pd.DataFrame
    summary: dict
    source: str = "bsee"
    data_kind: str = field(default="observed")


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _build_synthetic_production(
    meta: dict,
    parameters: Optional[list[str]] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
) -> pd.DataFrame:
    """Generate a realistic monthly production DataFrame from field metadata."""
    import math

    first_year = meta["first_year"]
    last_year = meta["last_year"]
    peak_oil = meta["peak_oil_bbl"]
    peak_year = meta["peak_year"]
    peak_month = meta["peak_month"]
    monthly_decline = meta["annual_decline_pct"] / 100 / 12

    rows = []
    for yr in range(first_year, last_year + 1):
        for mo in range(1, 13):
            months_from_peak = (yr - peak_year) * 12 + (mo - peak_month)
            if months_from_peak < 0:
                # Ramp-up phase: linear from 0 to peak
                ramp_months = abs((first_year - peak_year) * 12 + (1 - peak_month))
                ramp_months = max(ramp_months, 1)
                fraction = ((yr - first_year) * 12 + (mo - 1)) / ramp_months
                fraction = min(fraction, 1.0)
                oil = peak_oil * fraction
            else:
                # Exponential decline from peak
                oil = peak_oil * math.exp(-monthly_decline * months_from_peak)

            oil = max(oil, 0.0)
            gas = oil * 1.4  # GOR ~1.4 MCF/BBL
            water = oil * 0.8  # WOR ~0.8

            rows.append(
                {
                    "year": yr,
                    "month": mo,
                    "oil_bbl": round(oil, 0),
                    "gas_mcf": round(gas, 0),
                    "water_bbl": round(water, 0),
                }
            )

    return _filter_and_subset(pd.DataFrame(rows), parameters, start, end)


def _filter_and_subset(
    df: pd.DataFrame,
    parameters: Optional[list[str]] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
) -> pd.DataFrame:
    """Apply YYYY-MM date bounds and the optional production column subset."""
    # Apply date filters
    if start:
        yr_s, mo_s = int(start[:4]), int(start[5:7])
        df = df[(df["year"] > yr_s) | ((df["year"] == yr_s) & (df["month"] >= mo_s))]
    if end:
        yr_e, mo_e = int(end[:4]), int(end[5:7])
        df = df[(df["year"] < yr_e) | ((df["year"] == yr_e) & (df["month"] <= mo_e))]

    # Subset columns if requested
    keep = ["year", "month"]
    if parameters:
        keep += [c for c in parameters if c in df.columns]
    else:
        keep += [c for c in _PRODUCTION_COLUMNS if c in df.columns]

    return df[keep].sort_values(["year", "month"]).reset_index(drop=True)


def _load_observed_production(
    production_data: Union[pd.DataFrame, str, Path], normalised: str
) -> tuple[pd.DataFrame, str]:
    """Read caller-supplied monthly production and select ``normalised``.

    Accepts a DataFrame or a CSV/Parquet path with columns ``year``,
    ``month`` and at least one of ``oil_bbl``/``gas_mcf``/``water_bbl``;
    optional ``field_name`` (rows are filtered to the requested field) and
    ``operator`` columns. Raises rather than inventing missing values.
    """
    if isinstance(production_data, pd.DataFrame):
        df = production_data.copy()
    else:
        path = Path(production_data)
        if not path.exists():
            raise DataSourceNotConfiguredError(
                source="bsee.field_production",
                reason=f"production_data file not found: {path}",
                configure="bsee_field_pipeline(..., production_data=<existing CSV/Parquet path or DataFrame>)",
                opt_in="bsee_field_pipeline(..., synthetic=True)",
            )
        df = (
            pd.read_parquet(path)
            if path.suffix.lower() in {".parquet", ".pq"}
            else pd.read_csv(path)
        )

    missing = {"year", "month"} - set(df.columns)
    if missing or not set(_PRODUCTION_COLUMNS) & set(df.columns):
        raise ValueError(
            "production_data needs columns year, month and at least one of "
            f"{_PRODUCTION_COLUMNS}; got {list(df.columns)}"
        )

    if "field_name" in df.columns:
        df = df[df["field_name"].astype(str).str.strip().str.upper() == normalised]
        if df.empty:
            raise DataSourceNotConfiguredError(
                source="bsee.field_production",
                reason=f"production_data has no rows for field {normalised!r}",
                configure="production_data containing monthly rows for this field",
                opt_in="bsee_field_pipeline(..., synthetic=True)",
            )

    operator = "unknown"
    if "operator" in df.columns:
        operators = df["operator"].dropna().astype(str).str.strip()
        operators = operators[operators != ""]
        if not operators.empty:
            operator = str(operators.mode().iloc[0])
    return df, operator


def _compute_summary(df: pd.DataFrame) -> dict:
    """Derive summary statistics from a monthly production DataFrame."""
    if df.empty or "oil_bbl" not in df.columns:
        return {
            "peak_oil_bbl": 0.0,
            "cumulative_oil_bbl": 0.0,
            "decline_rate_pct": 0.0,
            "first_date": None,
            "last_date": None,
        }

    peak_idx = df["oil_bbl"].idxmax()
    peak_row = df.loc[peak_idx]

    first_row = df.iloc[0]
    last_row = df.iloc[-1]

    first_date = f"{int(first_row['year'])}-{int(first_row['month']):02d}"
    last_date = f"{int(last_row['year'])}-{int(last_row['month']):02d}"

    # Annualised decline from peak to last data point
    months_from_peak = (last_row["year"] - peak_row["year"]) * 12 + (
        last_row["month"] - peak_row["month"]
    )
    peak_val = float(peak_row["oil_bbl"])
    last_val = float(last_row["oil_bbl"])
    if months_from_peak > 0 and peak_val > 0 and last_val > 0:
        import math

        monthly_rate = -math.log(last_val / peak_val) / months_from_peak
        decline_rate_pct = round(monthly_rate * 12 * 100, 2)
    else:
        decline_rate_pct = 0.0

    return {
        "peak_oil_bbl": round(peak_val, 0),
        "cumulative_oil_bbl": round(float(df["oil_bbl"].sum()), 0),
        "decline_rate_pct": decline_rate_pct,
        "first_date": first_date,
        "last_date": last_date,
    }


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def bsee_field_pipeline(
    field_name: str,
    parameters: Optional[list[str]] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    *,
    production_data: Union[pd.DataFrame, str, Path, None] = None,
    synthetic: bool = False,
    **kwargs,
) -> BseeFieldResult:
    """Agent-callable wrapper for the BSEE field production pipeline.

    Summarises monthly production for one field from ``production_data``.
    No BSEE field-name production source is wired in automatically, so
    without ``production_data`` this raises
    :class:`~worldenergydata.common.exceptions.DataSourceNotConfiguredError`
    rather than inventing a profile. ``synthetic=True`` returns the built-in
    demonstration decline curve instead, labelled ``data_kind="synthetic"``
    and ``source="synthetic"``.

    Args:
        field_name: BSEE field name, e.g. "Atlantis", "Thunder Horse", "Mars".
        parameters: Optional subset of production columns to include in the
            returned DataFrame. Supported: ["oil_bbl", "gas_mcf", "water_bbl"].
            Defaults to all available columns.
        start: Optional start date filter as "YYYY-MM" string.
        end: Optional end date filter as "YYYY-MM" string.
        production_data: Real monthly production — a DataFrame or CSV/Parquet
            path with ``year``, ``month`` and production columns; optional
            ``field_name`` (filtered to ``field_name``) and ``operator``.
        synthetic: Explicit opt-in to the invented demonstration profile.
            Off by default; cannot be combined with ``production_data``.
        **kwargs: Ignored; accepted for forward-compatibility.

    Returns:
        :class:`BseeFieldResult` with field_name, operator, data DataFrame,
        summary dict, source and data_kind.
    """
    normalised = field_name.strip().upper()

    if synthetic and production_data is not None:
        raise ValueError("Pass production_data or synthetic=True, not both")

    if production_data is not None:
        observed, operator = _load_observed_production(production_data, normalised)
        df = _filter_and_subset(observed, parameters=parameters, start=start, end=end)
        source, data_kind = "bsee", "observed"
    elif synthetic:
        meta = _SYNTHETIC_FIELDS.get(normalised, _DEFAULT_FIELD_META)
        df = _build_synthetic_production(
            meta,
            parameters=parameters,
            start=start,
            end=end,
        )
        operator = meta["operator"]
        source, data_kind = "synthetic", "synthetic"
    else:
        raise DataSourceNotConfiguredError(
            source="bsee.field_production",
            reason=f"no production data supplied for field {normalised!r}",
            configure=(
                "bsee_field_pipeline(field_name, production_data=<DataFrame or "
                "CSV/Parquet path with year, month, oil_bbl/gas_mcf/water_bbl>)"
            ),
            opt_in="bsee_field_pipeline(field_name, synthetic=True)",
        )

    summary = _compute_summary(df)
    summary["data_kind"] = data_kind
    df.attrs["data_kind"] = data_kind

    return BseeFieldResult(
        field_name=normalised,
        operator=operator,
        data=df,
        summary=summary,
        source=source,
        data_kind=data_kind,
    )
