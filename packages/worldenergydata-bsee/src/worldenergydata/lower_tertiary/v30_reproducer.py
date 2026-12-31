#!/usr/bin/env python3
"""
ABOUTME: Reproduces FDAS V30 lower tertiary results from raw BSEE OGOR data
ABOUTME: Uses V30 assumptions and methodology for WRK-009 repeatability verification
"""

from __future__ import annotations

import zipfile
from collections.abc import Iterable, Mapping
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from worldenergydata.bsee.analysis.annual_duration_summary import _integer, _label
from worldenergydata.bsee.data.production_duplicates import check_production_duplicates
from worldenergydata.common.data_resolver import get_module_data_safe
from worldenergydata.common.logging import get_logger
from worldenergydata.common.validation import validate_date_format
from worldenergydata.private_data import fdas_v30_dir

logger = get_logger(__name__)

# Phase 2 batch-3 carve (#529): now 2 levels deeper under
# packages/worldenergydata-bsee/; repo root is parents[5] (was [3]).
PROJECT_ROOT = Path(__file__).resolve().parents[5]
FDAS_V30_DIR = fdas_v30_dir()
OGOR_ZIP_DIR = get_module_data_safe("bsee") / "zip" / "historical_production_yearly"
GOLDEN_BASELINE_PATH = (
    PROJECT_ROOT / "config/analysis/lower_tertiary/golden_baseline_v30.yml"
)
V50_KC_LEASES_PATH = FDAS_V30_DIR / "leases_v21_kc.csv"
V50_KC_DRILLING_PATH = FDAS_V30_DIR / "drilling_and_completion_days_v21_kc.csv"


def load_v30_leases() -> pd.DataFrame:
    """Load V30 lease-to-development mapping from leases.xlsx.

    Columns: LEASE_NUM, Lease_Numeric, LEASE_NAME, DEV_NAME,
             WATER_DEPTH, DEV_SYSTEM
    """
    leases_path = FDAS_V30_DIR / "leases.xlsx"
    df = pd.read_excel(leases_path)
    # Normalize LEASE_NUM: strip, uppercase, remove quotes/spaces
    df["LEASE_NUM"] = (
        df["LEASE_NUM"]
        .astype(str)
        .str.strip()
        .str.upper()
        .str.replace('"', "", regex=False)
        .str.replace(" ", "", regex=False)
    )
    return df


def _normalise_lease_numbers(df: pd.DataFrame) -> pd.DataFrame:
    """Normalise the FDAS lease-number column in-place-compatible form."""
    df = df.copy()
    df["LEASE_NUM"] = (
        df["LEASE_NUM"]
        .astype(str)
        .str.strip()
        .str.upper()
        .str.replace('"', "", regex=False)
        .str.replace(" ", "", regex=False)
    )
    return df


def load_v50_kc_leases() -> pd.DataFrame:
    """Load V50 lease mappings with the Keathley Canyon Buckskin additions.

    This is an opt-in V50 input set. The frozen V30 ``leases.xlsx`` loader stays
    unchanged for the sanctioned V30 workbook and its consumers.
    """
    df = pd.read_csv(V50_KC_LEASES_PATH)
    return _normalise_lease_numbers(df)


def load_v50_kc_drilling() -> pd.DataFrame:
    """Load V50 D&C days generated from raw WAR ``.bin`` + ``leases_v21_kc.csv``."""
    return pd.read_csv(V50_KC_DRILLING_PATH)


def load_v30_assumptions() -> pd.DataFrame:
    """Load V30 lease assumptions from lease_assumptions.xlsx.

    Returns transposed DataFrame with DEV_SYSTEM as index and assumption
    rows as columns (subsea15, subsea20, dry, tieback15, tieback20).
    """
    assumptions_path = FDAS_V30_DIR / "lease_assumptions.xlsx"
    df = pd.read_excel(assumptions_path)
    return df


def load_v30_wti_prices() -> pd.DataFrame:
    """Load V30 WTI monthly price series from wti_monthly.xlsx.

    Columns: Month (datetime), WTI_USD (float)
    """
    wti_path = FDAS_V30_DIR / "wti_monthly.xlsx"
    df = pd.read_excel(wti_path)
    df["Month"] = pd.to_datetime(df["Month"])
    return df


def load_v30_drilling() -> pd.DataFrame:
    """Load V30 drilling and completion days.

    Columns: LEASE_NAME, SURF_LEASE_NUM, WATER_DEPTH, API_WELL_NUMBER,
             WELL_NAME, WELL_SPUD_DATE, TOTAL_DEPTH_DATE, DRILLING_DAYS,
             COMPLETION_DAYS, MAX_BH_TOTAL_MD, MAX_WELL_BORE_TVD,
             MAX_DRILL_FLUID_WGT
    """
    dnc_path = FDAS_V30_DIR / "drilling_and_completion_days.xlsx"
    df = pd.read_excel(dnc_path)
    return df


def _parse_oil_volume(raw: pd.Series) -> pd.Series:
    """Parse OGOR-A oil volumes read as raw CSV text.

    Only an empty or all-space field means no oil reported (0 bbl, the V30
    rule). Any other text that is not a finite number (``NULL``, ``NaN``,
    ``1,234``, ``1"2``, ``inf``) is refused rather than counted as 0.
    """
    text = raw.astype(str).str.strip()
    supplied = text.ne("")
    oil = pd.to_numeric(text.where(supplied), errors="coerce")
    bad = supplied & ~np.isfinite(oil.astype(float))
    if bad.any():
        examples = text[bad].unique()[:3].tolist()
        raise ValueError(
            f"MON_O_PROD_VOL has {int(bad.sum())} unreadable values, e.g. {examples}"
        )
    return oil.fillna(0.0)


def load_ogor_production(start_year: int = 2000, end_year: int = 2025) -> pd.DataFrame:
    """Load production from the configured BSEE OGOR directory."""
    return load_ogor_archives(OGOR_ZIP_DIR, start_year, end_year)


def load_ogor_archives(directory: Path, start_year: int, end_year: int) -> pd.DataFrame:
    """Load production from explicit BSEE OGOR delimited zip files.

    Read available yearly ZIPs from a directory Path for the inclusive
    integer year range. Normalize LEASE_NUMBER, MON_O_PROD_VOL and date.
    """
    if not isinstance(directory, Path):
        raise TypeError("OGOR directory must be a Path")
    start_year = _integer(start_year, "start_year")
    end_year = _integer(end_year, "end_year")
    paths = (
        directory / f"ogora{year}delimit.zip"
        for year in range(start_year, end_year + 1)
    )
    return load_ogor_files(path for path in paths if path.exists())


def load_ogor_files(paths: Iterable[Path], *, oil_policy: str = "v30") -> pd.DataFrame:
    """Read an iterable of OGOR-A ZIP Paths, including the rolling release.

    The default 'v30' policy applies the historical blank-oil rule. 'uptime'
    preserves oil, gas and days as text for validation before rounding.
    """
    if _label(oil_policy, "oil_policy") not in ("v30", "uptime"):
        raise ValueError("expected v30 or uptime oil_policy")
    converters = {"MON_O_PROD_VOL": str}
    if oil_policy == "uptime":
        converters.update(MON_G_PROD_VOL=str, DAYS_ON_PROD=str)
    column_names = [
        "LEASE_NUMBER",
        "COMPLETION_NAME",
        "PRODUCTION_DATE",
        "DAYS_ON_PROD",
        "PRODUCT_CODE",
        "MON_O_PROD_VOL",
        "MON_G_PROD_VOL",
        "MON_WTR_PROD_VOL",
        "API_WELL_NUMBER",
        "WELL_STAT_CD",
        "AREA_CODE_BLOCK_NUM",
        "OPERATOR_NUM",
        "SORT_NAME",
        "BOEM_FIELD",
        "INJECTION_VOLUME",
        "PROD_INTERVAL_CD",
        "FIRST_PROD_DATE",
        "UNIT_AGT_NUMBER",
        "UNIT_ALOC_SUFFIX",
    ]

    frames: list[pd.DataFrame] = []
    for zip_path in paths:
        if not isinstance(zip_path, Path):
            raise TypeError("OGOR archive must be a Path")
        with zipfile.ZipFile(zip_path, "r") as archive:
            parts = []
            for member in archive.infolist():
                if member.is_dir() or not member.filename.lower().endswith(".txt"):
                    continue
                with archive.open(member) as handle:
                    frame = pd.read_csv(
                        handle,
                        names=column_names,
                        low_memory=False,
                        dtype={
                            "COMPLETION_NAME": str,
                            "UNIT_AGT_NUMBER": str,
                            "UNIT_ALOC_SUFFIX": str,
                        },
                        # Raw text: the default NA rules would turn NULL,
                        # NaN or <NA> into a missing value and so into 0 bbl.
                        converters=converters,
                    )
                if oil_policy == "v30":
                    frame["MON_O_PROD_VOL"] = _parse_oil_volume(frame["MON_O_PROD_VOL"])
                logger.info(
                    "%s / %s: %d rows", zip_path.name, member.filename, len(frame)
                )
                if not frame.empty:
                    parts.append(frame)
            if not parts:
                logger.warning("No OGOR-A text records in %s", zip_path.name)
                continue
            # Check one archive at a time to bound memory over a multi-year run.
            yearly = pd.concat(parts, ignore_index=True)
            frames.append(check_production_duplicates(yearly, source=zip_path.name))

    if not frames:
        raise FileNotFoundError("No OGOR production files loaded")

    df = pd.concat(frames, ignore_index=True)
    df.attrs["duplicate_rows_dropped"] = sum(
        frame.attrs["duplicate_rows_dropped"] for frame in frames
    )

    # Normalise lease numbers: strip whitespace, remove quotes, uppercase
    df["LEASE_NUMBER"] = (
        df["LEASE_NUMBER"]
        .astype(str)
        .str.strip()
        .str.replace('"', "", regex=False)
        .str.replace(" ", "", regex=False)
        .str.upper()
    )

    # Clean OGOR code columns for downstream classification
    for col in ("PRODUCT_CODE", "WELL_STAT_CD"):
        df[col] = (
            df[col]
            .astype(str)
            .str.strip()
            .str.replace('"', "", regex=False)
            .str.upper()
        )

    # Parse production date to datetime
    df["PRODUCTION_DATE"] = pd.to_numeric(df["PRODUCTION_DATE"], errors="coerce")
    df["date"] = pd.to_datetime(df["PRODUCTION_DATE"], format="%Y%m", errors="coerce")

    return df


def _lease_to_development(leases_df: pd.DataFrame) -> dict[str, str]:
    """Map nonblank text LEASE_NUM to trimmed nonblank text DEV_NAME.

    A lease under two developments would otherwise go to whichever row came
    last, and a lease without a development would lose its production.
    """
    if not isinstance(leases_df, pd.DataFrame):
        raise ValueError("leases_df must be a DataFrame")
    missing = [c for c in ("LEASE_NUM", "DEV_NAME") if c not in leases_df.columns]
    if missing:
        raise ValueError(f"lease table has no {', '.join(missing)} column")
    names = []
    for lease, name in zip(leases_df["LEASE_NUM"], leases_df["DEV_NAME"]):
        _label(lease, "LEASE_NUM")
        names.append(_label(name, f"DEV_NAME for {lease}").strip())
    pairs = pd.DataFrame({"lease": leases_df["LEASE_NUM"], "dev": names})
    pairs = pairs.drop_duplicates()
    conflicts = pairs[pairs["lease"].duplicated(keep=False)]
    if not conflicts.empty:
        detail = "; ".join(
            f"{lease}: {', '.join(sorted(group['dev']))}"
            for lease, group in conflicts.groupby("lease")
        )
        raise ValueError(f"leases under more than one development: {detail}")
    return dict(zip(pairs["lease"], pairs["dev"].astype(str)))


def aggregate_production_by_development(
    ogor_df: pd.DataFrame,
    leases_df: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    """Aggregate OGOR production by V30 development.

    Uses the LEASE_NUM -> DEV_NAME mapping from leases.xlsx to group
    raw OGOR lease-level production into development-level monthly
    oil-column totals. The historical basis includes all product codes.
    Flag nonzero volumes on other codes for review before changing that basis.
    """
    lease_to_dev = _lease_to_development(leases_df)

    # Filter OGOR for V30 leases only
    v30_leases = set(lease_to_dev.keys())
    ogor_filtered = ogor_df[ogor_df["LEASE_NUMBER"].isin(v30_leases)].copy()
    ogor_filtered["development"] = ogor_filtered["LEASE_NUMBER"].map(lease_to_dev)

    # Aggregate by development and month
    result: dict[str, pd.DataFrame] = {}
    for dev_name, group in ogor_filtered.groupby("development"):
        other = ~group["PRODUCT_CODE"].eq("O").fillna(False)
        flagged = group.loc[other & group["MON_O_PROD_VOL"].ne(0), "MON_O_PROD_VOL"]
        if not flagged.empty:
            logger.warning(
                "%s: historical oil total includes %s bbl from %d rows "
                "without product code O",
                dev_name,
                flagged.sum(),
                len(flagged),
            )
        monthly = (
            group.groupby("date", as_index=False)["MON_O_PROD_VOL"]
            .sum()
            .rename(columns={"MON_O_PROD_VOL": "oil_bbl"})
            .sort_values("date")
        )
        result[dev_name] = monthly

    return result


def load_golden_baseline() -> dict:
    """Load the golden baseline YAML for V30 comparison."""
    with GOLDEN_BASELINE_PATH.open("r") as f:
        return yaml.safe_load(f)


def load_v50_kc_baseline() -> dict:
    """Return the V30 baseline plus Buckskin metadata for the V50-KC input set.

    Buckskin is intentionally not inserted into ``golden_baseline_v30.yml``:
    that file is the frozen V30 source of record. The values here are the
    minimal project metadata the existing financial engine needs to compute the
    V50 Buckskin report from the opt-in KC leases/D&C inputs.
    """
    baseline = load_golden_baseline()
    projects = dict(baseline.get("projects", {}))
    if "buckskin" not in projects:
        projects["buckskin"] = {
            "display_name": "Buckskin",
            "dev_system": "tieback20",
            "first_oil": "2018-08-01",
            "total_oil_bbl": 0,
            "producers": 4,
            "injectors": 0,
            "wellbores": 25,
        }
    out = dict(baseline)
    out["projects"] = projects
    return out


def _build_first_oil_map(
    baseline: dict, first_oil_overrides: dict[str, str] | None = None
) -> dict[str, pd.Timestamp]:
    """Resolve first oil by trimmed, nonblank display name.

    Baseline projects may omit first_oil, use null for no cutoff, or supply a
    YYYY-MM-DD string or YAML calendar date. Overrides require YYYY-MM-DD text.
    The shared date validator accepts years 1900 through 2100.
    Each mapping must agree internally before overrides replace baseline dates.
    """
    if not isinstance(baseline, Mapping) or not isinstance(
        baseline["projects"], Mapping
    ):
        raise ValueError("baseline must contain a projects mapping")
    if first_oil_overrides is None:
        first_oil_overrides = {}
    if not isinstance(first_oil_overrides, Mapping):
        raise ValueError("first_oil_overrides must be a mapping")

    projects = []
    for project in baseline["projects"].values():
        if not isinstance(project, Mapping):
            raise ValueError("baseline projects must be mappings")
        projects.append((project.get("display_name"), project.get("first_oil")))

    result: dict[str, pd.Timestamp] = {}
    for source, entries in (
        ("baseline", projects),
        ("overrides", first_oil_overrides.items()),
    ):
        dates = {}
        for key, value in entries:
            name = _label(key, "display_name").strip()
            if source == "baseline":
                if value is None:
                    continue
                # YAML can load a calendar date. Reject datetime subclasses.
                if type(value) is date:
                    value = value.isoformat()
            text = _label(value, f"first_oil for {name}")
            if len(text) != 10 or not validate_date_format(text, "%Y-%m-%d")[0]:
                raise ValueError(f"first_oil for {name} must be YYYY-MM-DD")
            cutoff = pd.Timestamp(text)
            if name in dates and dates[name] != cutoff:
                raise ValueError(f"conflicting first_oil dates for {name}")
            dates[name] = cutoff
        result.update(dates)
    return result


def reproduce_v30_production(
    end_date: str | None = None,
    first_oil_overrides: dict[str, str] | None = None,
    leases_df: pd.DataFrame | None = None,
    baseline: dict | None = None,
) -> dict[str, dict]:
    """Reproduce V30 production totals from BSEE OGOR data.

    Parameters
    ----------
    end_date : str | None
        Optional upper date bound (YYYY-MM-DD, 1900 through 2100). By default,
        uses the original V30 window ending 2025-05-31. When provided, uses
        that date as the upper bound instead.
    first_oil_overrides : dict, optional
        Nonblank development names mapped to YYYY-MM-DD dates. Names are
        trimmed and conflicting dates within either mapping raise ValueError.
    leases_df : DataFrame, optional
        Lease table with LEASE_NUM and DEV_NAME columns. Defaults to V30 leases.
    baseline : dict, optional
        Projects as described by _build_first_oil_map. Defaults to V30.

    Returns a dict keyed by development display name, each containing:
      - total_oil_bbl: cumulative oil barrels
      - months: count of producing months
      - first_date: earliest production date
      - last_date: latest production date
      - monthly_production: DataFrame with date, oil_bbl columns
    """
    upper_date = "2025-05-31" if end_date is None else _label(end_date, "end_date")
    if len(upper_date) != 10 or not validate_date_format(upper_date, "%Y-%m-%d")[0]:
        raise ValueError("end_date must be YYYY-MM-DD")
    baseline = load_golden_baseline() if baseline is None else baseline
    first_oil_map = _build_first_oil_map(baseline, first_oil_overrides)
    leases_df = load_v30_leases() if leases_df is None else leases_df
    end_year = max(2025, int(upper_date[:4]))
    ogor_df = load_ogor_production(start_year=2000, end_year=end_year)

    # Apply V30 time window: the V30 production data covers Sep 2000 through
    # May 2025 (the latest OGOR data FDAS had when building V30).
    ogor_df = ogor_df[
        (ogor_df["date"] >= "2000-09-01") & (ogor_df["date"] <= upper_date)
    ]

    dev_production = aggregate_production_by_development(ogor_df, leases_df)

    results: dict[str, dict] = {}
    for dev_name, monthly_df in dev_production.items():
        monthly_df = monthly_df[monthly_df["oil_bbl"] > 0]
        # Apply per-development first_oil filter
        if dev_name in first_oil_map:
            monthly_df = monthly_df[monthly_df["date"] >= first_oil_map[dev_name]]
        if monthly_df.empty:
            continue
        results[dev_name] = {
            "total_oil_bbl": monthly_df["oil_bbl"].sum(),
            "months": len(monthly_df),
            "first_date": monthly_df["date"].min(),
            "last_date": monthly_df["date"].max(),
            "monthly_production": monthly_df,
        }

    return results


def reproduce_v50_kc_production(
    end_date: str | None = None,
    first_oil_overrides: dict[str, str] | None = None,
) -> dict[str, dict]:
    """Reproduce production with the V50 Keathley Canyon lease set."""
    return reproduce_v30_production(
        end_date=end_date,
        first_oil_overrides=first_oil_overrides,
        leases_df=load_v50_kc_leases(),
        baseline=load_v50_kc_baseline(),
    )


if __name__ == "__main__":
    logger.info("=" * 80)
    logger.info("V30 Production Reproduction from BSEE OGOR Data")
    logger.info("=" * 80)

    baseline = load_golden_baseline()
    results = reproduce_v30_production()

    logger.info(f"\nDevelopments found: {len(results)}")
    header = (
        f"{'Development':<25} {'OGOR Oil (BBL)':>18} "
        f"{'V30 Oil (BBL)':>18} {'Delta %':>10}"
    )
    logger.info(header)
    logger.info("-" * 75)

    for _proj_id, proj_data in baseline["projects"].items():
        dev_name = proj_data["display_name"].strip()
        expected = proj_data["total_oil_bbl"]

        if dev_name in results:
            actual = results[dev_name]["total_oil_bbl"]
            delta = ((actual - expected) / expected * 100) if expected else 0
            logger.info(
                f"{dev_name:<25} {actual:>18,.0f} "
                f"{expected:>18,.0f} {delta:>+10.2f}%"
            )
        else:
            logger.info(f"{dev_name:<25} {'NOT FOUND':>18} {expected:>18,.0f}")
