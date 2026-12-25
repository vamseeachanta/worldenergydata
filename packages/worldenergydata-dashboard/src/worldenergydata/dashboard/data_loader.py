"""
Dashboard data loader — BSEE production, platform, and FieldEcon incident data.

Each public function returns a pandas DataFrame with a guaranteed schema.
When a real data file is absent or unreadable the loader raises
:class:`~worldenergydata.common.exceptions.DataSourceNotConfiguredError`
naming the expected path. Synthetic sample data is returned only on explicit
opt-in — ``allow_synthetic=True`` or the setting
``WED_DASHBOARD_ALLOW_SYNTHETIC=1`` (``worldenergydata dashboard --synthetic``)
— and is then labelled: a ``DATA_KIND`` column and ``attrs["data_kind"]``
equal to ``"synthetic"``. Real frames carry ``attrs["data_kind"] == "observed"``.

Public API:
    load_production_data(data_dir=None, allow_synthetic=None) -> pd.DataFrame
    load_platform_data(data_dir=None, allow_synthetic=None)   -> pd.DataFrame
    load_incident_data(data_dir=None, allow_synthetic=None)   -> pd.DataFrame

Internal helpers (also exported for testing):
    _sample_production_data() -> pd.DataFrame
    _sample_platform_data()   -> pd.DataFrame
    _sample_incident_data()   -> pd.DataFrame
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Callable, Optional

import numpy as np
import pandas as pd

from worldenergydata.common.data_resolver import get_data_root_safe
from worldenergydata.common.exceptions import DataSourceNotConfiguredError

logger = logging.getLogger(__name__)

# Setting that opts the dashboard into labelled synthetic sample data.
SYNTHETIC_ENV_VAR = "WED_DASHBOARD_ALLOW_SYNTHETIC"


def synthetic_allowed(allow_synthetic: Optional[bool] = None) -> bool:
    """Resolve the opt-in: an explicit argument wins, else the env setting."""
    if allow_synthetic is not None:
        return bool(allow_synthetic)
    value = os.environ.get(SYNTHETIC_ENV_VAR, "")
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _load_or_sample(
    source: str,
    csv_path: Path,
    read: Callable[[], pd.DataFrame],
    sample: Callable[[], pd.DataFrame],
    allow_synthetic: Optional[bool],
) -> pd.DataFrame:
    """Read ``csv_path``; on absence/failure raise unless synthetic is opted in."""
    cause: Optional[Exception] = None
    if csv_path.exists():
        try:
            df = read()
            df.attrs["data_kind"] = "observed"
            logger.info("Loaded %s from %s (%d rows)", source, csv_path, len(df))
            return df
        except Exception as exc:  # noqa: BLE001 - re-raised below unless opted in
            cause = exc
    reason = (
        f"failed to read {csv_path}: {type(cause).__name__}: {cause}"
        if cause is not None
        else f"file not found: {csv_path}"
    )
    if not synthetic_allowed(allow_synthetic):
        raise DataSourceNotConfiguredError(
            source=source,
            reason=reason,
            configure=f"a readable CSV at {csv_path} (or pass data_dir=<root>)",
            opt_in=f"allow_synthetic=True or {SYNTHETIC_ENV_VAR}=1",
            cause=cause,
        )
    logger.warning("%s: %s — using labelled SYNTHETIC sample data", source, reason)
    df = sample()
    df["DATA_KIND"] = "synthetic"
    df.attrs["data_kind"] = "synthetic"
    return df


# Largest share of rows without a well number that still counts as a well table.
_MAX_BLANK_API_SHARE = 0.01


def _data_root(data_dir: Optional[Path]) -> Path:
    """Use ``data_dir`` when given, else WED_DATA_ROOT or the checkout's data/."""
    return Path(data_dir) if data_dir is not None else get_data_root_safe()


def _require_columns(df: pd.DataFrame, columns: tuple[str, ...]) -> None:
    missing = [c for c in columns if c not in df.columns]
    if missing:
        raise ValueError(f"missing columns {missing}")


# Gulf of Mexico bounding box used for synthetic coordinates
_GOM_LAT = (24.5, 30.5)
_GOM_LON = (-97.0, -81.0)

_VALID_SEVERITIES = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]

_FIELD_NAMES = [
    "Mars",
    "Thunder Horse",
    "Atlantis",
    "Olympus",
    "Jack/St. Malo",
    "Shenandoah",
    "Anchor",
    "Whale",
    "Appomattox",
    "Caesar/Tonga",
]

_OPERATORS = [
    "Shell Offshore Inc",
    "BP Exploration",
    "Chevron USA Inc",
    "ExxonMobil",
    "Murphy Exploration",
]

_INCIDENT_TYPES = [
    "Equipment Failure",
    "Personnel Injury",
    "Hydrocarbon Release",
    "Structural Damage",
    "Fire/Explosion",
    "Dropped Object",
    "Near Miss",
]


# ---------------------------------------------------------------------------
# Public loaders
# ---------------------------------------------------------------------------


def load_production_data(
    data_dir: Optional[Path] = None,
    allow_synthetic: Optional[bool] = None,
) -> pd.DataFrame:
    """
    Load BSEE monthly production data.

    Attempts to read from <data_dir>/modules/bsee/current/production/production.csv.
    Raises DataSourceNotConfiguredError when the file is missing or unreadable,
    unless synthetic data is explicitly allowed (see `allow_synthetic`).

    Args:
        data_dir: Root data directory.  Defaults to the repo-level ``data/``
                  folder.  Pass a custom path in tests or when data lives
                  elsewhere.
        allow_synthetic: Opt in to labelled synthetic sample data when the
            file is missing. `None` reads WED_DASHBOARD_ALLOW_SYNTHETIC.

    Returns:
        DataFrame with columns:
          WELL_API, PRODUCTION_DATE, OIL_BBL, GAS_MCF, WATER_BBL,
          FIELD_NAME, OPERATOR
    """
    root = _data_root(data_dir)
    csv_path = root / "modules" / "bsee" / "current" / "production" / "production.csv"

    return _load_or_sample(
        "dashboard.production",
        csv_path,
        lambda: _normalise_production_columns(
            pd.read_csv(csv_path, parse_dates=["PRODUCTION_DATE"])
        ),
        _sample_production_data,
        allow_synthetic,
    )


def load_platform_data(
    data_dir: Optional[Path] = None,
    allow_synthetic: Optional[bool] = None,
) -> pd.DataFrame:
    """
    Load BSEE well / platform location data.

    Attempts to read from <data_dir>/modules/bsee/current/wells/well_data.csv.
    Raises DataSourceNotConfiguredError when the file is missing or unreadable,
    unless synthetic data is explicitly allowed (see `allow_synthetic`).

    Args:
        data_dir: Root data directory.
        allow_synthetic: Opt in to labelled synthetic sample data when the
            file is missing. `None` reads WED_DASHBOARD_ALLOW_SYNTHETIC.

    Returns:
        DataFrame with columns:
          API_WELL_NUMBER, WELL_NAME, OPERATOR_NAME, FIELD_NAME,
          LATITUDE, LONGITUDE (from SURF_LATITUDE, SURF_LONGITUDE),
          WELL_STATUS, WATER_DEPTH; AREA_NAME in synthetic data only
    """
    root = _data_root(data_dir)
    csv_path = root / "modules" / "bsee" / "current" / "wells" / "well_data.csv"

    return _load_or_sample(
        "dashboard.platforms",
        csv_path,
        lambda: _normalise_platform_columns(pd.read_csv(csv_path)),
        _sample_platform_data,
        allow_synthetic,
    )


def load_incident_data(
    data_dir: Optional[Path] = None,
    allow_synthetic: Optional[bool] = None,
) -> pd.DataFrame:
    """
    Load FieldEcon incident severity data.

    Attempts to read from <data_dir>/modules/fieldecon/incidents.csv.
    Raises DataSourceNotConfiguredError when the file is missing or unreadable,
    unless synthetic data is explicitly allowed (see `allow_synthetic`).

    Args:
        data_dir: Root data directory.
        allow_synthetic: Opt in to labelled synthetic sample data when the
            file is missing. `None` reads WED_DASHBOARD_ALLOW_SYNTHETIC.

    Returns:
        DataFrame with columns:
          INCIDENT_ID, INCIDENT_DATE, INCIDENT_YEAR, INCIDENT_TYPE,
          SEVERITY, AREA_NAME, OPERATOR, DESCRIPTION
    """
    root = _data_root(data_dir)
    csv_path = root / "modules" / "fieldecon" / "incidents.csv"

    return _load_or_sample(
        "dashboard.incidents",
        csv_path,
        lambda: _normalise_incident_columns(
            pd.read_csv(csv_path, parse_dates=["INCIDENT_DATE"])
        ),
        _sample_incident_data,
        allow_synthetic,
    )


# ---------------------------------------------------------------------------
# Column normalisation helpers
# ---------------------------------------------------------------------------


def _normalise_production_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Rename BSEE production CSV columns to dashboard schema."""
    rename = {
        "WELL_API": "WELL_API",
        "PRODUCTION_DATE": "PRODUCTION_DATE",
        "OIL_BBL": "OIL_BBL",
        "GAS_MCF": "GAS_MCF",
        "WATER_BBL": "WATER_BBL",
        "FIELD_NAME": "FIELD_NAME",
        "OPERATOR": "OPERATOR",
    }
    df = df.rename(columns={k: v for k, v in rename.items() if k in df.columns})
    _require_columns(df, ("OIL_BBL", "GAS_MCF", "WATER_BBL"))
    # Ensure numeric volumes
    for col in ("OIL_BBL", "GAS_MCF", "WATER_BBL"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)
    return df


def _normalise_platform_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Map BSEE well_data.csv columns to dashboard names.

    Rejects a table whose rows have lost their well numbers: its columns cannot
    be trusted to describe the same well, so a map of it would be wrong.
    """
    rename_map = {
        "SURF_LATITUDE": "LATITUDE",
        "SURF_LONGITUDE": "LONGITUDE",
        "COMPANY_NAME": "OPERATOR_NAME",
        "BOTM_FLD_NAME_CD": "FIELD_NAME",
        "BOREHOLE_STAT_CD": "WELL_STATUS",
    }
    df = df.rename(columns={k: v for k, v in rename_map.items() if k in df.columns})
    _require_columns(df, ("API_WELL_NUMBER", "LATITUDE", "LONGITUDE"))
    blank = int(df["API_WELL_NUMBER"].isna().sum())
    if blank > _MAX_BLANK_API_SHARE * len(df):
        raise ValueError(f"{blank} of {len(df)} rows have no API_WELL_NUMBER")
    if "REGION_CODE" in df.columns:
        # BSEE's borehole file also lists Pacific, Alaska and Atlantic wells;
        # this dashboard maps the Gulf of Mexico region (code G) only.
        df = df[df["REGION_CODE"] == "G"].reset_index(drop=True)
    if "FIELD_NAME" not in df.columns and "BOTM_LEASE_NUMBER" in df.columns:
        # The borehole file carries no field name. The dashboard's field filter
        # lists the bottom-hole lease instead, labelled as such.
        lease = df["BOTM_LEASE_NUMBER"].astype("string").str.strip()
        df["FIELD_NAME"] = ("Lease " + lease).where(lease.notna() & (lease != ""))
    return df


def _normalise_incident_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Standardise incident CSV column names."""
    if "INCIDENT_DATE" in df.columns:
        df["INCIDENT_YEAR"] = (
            pd.to_datetime(df["INCIDENT_DATE"], errors="coerce")
            .dt.year.fillna(0)
            .astype(int)
        )
    severity_map = {
        "low": "LOW",
        "medium": "MEDIUM",
        "med": "MEDIUM",
        "high": "HIGH",
        "critical": "CRITICAL",
    }
    if "SEVERITY" in df.columns:
        df["SEVERITY"] = (
            df["SEVERITY"].str.strip().str.lower().map(severity_map).fillna("LOW")
        )
    return df


# ---------------------------------------------------------------------------
# Synthetic sample data (explicit opt-in only; see _load_or_sample)
# ---------------------------------------------------------------------------


def _sample_production_data(n_records: int = 240) -> pd.DataFrame:
    """
    Generate synthetic monthly production data for GOM fields.

    Args:
        n_records: Number of rows to generate.

    Returns:
        DataFrame matching the production schema.
    """
    rng = np.random.default_rng(seed=42)
    dates = pd.date_range(start="2019-01-01", periods=n_records, freq="ME")
    fields = rng.choice(_FIELD_NAMES, size=n_records)
    operators = rng.choice(_OPERATORS, size=n_records)

    oil = (rng.exponential(scale=15_000, size=n_records) + 1_000).round(1)
    gas = (oil * rng.uniform(0.5, 2.5, size=n_records)).round(1)
    water = (oil * rng.uniform(0.1, 1.2, size=n_records)).round(1)

    return pd.DataFrame(
        {
            "WELL_API": [f"60817{i:07d}00" for i in range(n_records)],
            "PRODUCTION_DATE": dates,
            "OIL_BBL": oil,
            "GAS_MCF": gas,
            "WATER_BBL": water,
            "FIELD_NAME": fields,
            "OPERATOR": operators,
        }
    )


def _sample_platform_data(n_records: int = 60) -> pd.DataFrame:
    """
    Generate synthetic well/platform location data within the GOM.

    Args:
        n_records: Number of rows to generate.

    Returns:
        DataFrame matching the platform schema.
    """
    rng = np.random.default_rng(seed=7)
    lat = rng.uniform(_GOM_LAT[0], _GOM_LAT[1], size=n_records).round(4)
    lon = rng.uniform(_GOM_LON[0], _GOM_LON[1], size=n_records).round(4)
    fields = rng.choice(_FIELD_NAMES, size=n_records)
    statuses = rng.choice(["ACTIVE", "SHUT-IN", "P&A"], size=n_records)
    operators = rng.choice(_OPERATORS, size=n_records)
    areas = rng.choice(
        ["Mississippi Canyon", "Green Canyon", "Keathley Canyon", "Garden Banks"],
        size=n_records,
    )

    return pd.DataFrame(
        {
            "API_WELL_NUMBER": [f"60817{i:07d}00" for i in range(n_records)],
            "WELL_NAME": [f"WELL-{i+1:03d}" for i in range(n_records)],
            "OPERATOR_NAME": operators,
            "FIELD_NAME": fields,
            "LATITUDE": lat,
            "LONGITUDE": lon,
            "WELL_STATUS": statuses,
            "WATER_DEPTH": rng.uniform(1_000, 10_000, size=n_records).round(0),
            "AREA_NAME": areas,
        }
    )


def _sample_incident_data(n_records: int = 150) -> pd.DataFrame:
    """
    Generate synthetic FieldEcon incident data for heatmap visualisation.

    Args:
        n_records: Number of rows to generate.

    Returns:
        DataFrame matching the incident schema.
    """
    rng = np.random.default_rng(seed=99)
    years = rng.integers(2000, 2025, size=n_records)
    months = rng.integers(1, 13, size=n_records)

    dates = [
        pd.Timestamp(year=int(y), month=int(m), day=1) for y, m in zip(years, months)
    ]

    severity_weights = [0.35, 0.35, 0.20, 0.10]
    severities = rng.choice(_VALID_SEVERITIES, size=n_records, p=severity_weights)
    types = rng.choice(_INCIDENT_TYPES, size=n_records)
    areas = rng.choice(
        ["Mississippi Canyon", "Green Canyon", "Keathley Canyon", "Garden Banks"],
        size=n_records,
    )
    operators = rng.choice(_OPERATORS, size=n_records)

    return pd.DataFrame(
        {
            "INCIDENT_ID": [f"INC-{i+1:04d}" for i in range(n_records)],
            "INCIDENT_DATE": dates,
            "INCIDENT_YEAR": years,
            "INCIDENT_TYPE": types,
            "SEVERITY": severities,
            "AREA_NAME": areas,
            "OPERATOR": operators,
            "DESCRIPTION": [f"Synthetic incident #{i+1}" for i in range(n_records)],
        }
    )
