#!/usr/bin/env python3
"""
ABOUTME: Reproduces FDAS V30 lower tertiary results from raw BSEE OGOR data
ABOUTME: Uses V30 assumptions and methodology for WRK-009 repeatability verification
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from worldenergydata.bsee.data.production_duplicates import check_production_duplicates
from worldenergydata.common.data_resolver import get_module_data_safe
from worldenergydata.common.logging import get_logger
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


# BSEE OGOR-A layout ("Item Length" on the data.bsee.gov "ogorA" field
# definitions page): the widest value each of the 19 fields can hold. A record
# whose separators are off by one in both directions keeps 19 fields, so the
# shift shows only as a value too wide for the field it lands in. Checking
# every field, not a chosen few, closes the cases found one at a time in
# review (API number in status, 13-digit API, operator name in field code,
# block in operator number, three oil digits joined to gas). Keys are raw
# field indexes. The order only decides which message a record gets when
# several fields are too wide: the five code fields first, then the API
# number and field code, then the rest in file order.
_OGOR_CODE_WIDTHS = {
    2: ("PRODUCTION_DATE", 6),
    3: ("DAYS_ON_PROD", 2),
    4: ("PRODUCT_CODE", 1),
    9: ("WELL_STAT_CD", 2),
    15: ("PROD_INTERVAL_CD", 3),
    8: ("API_WELL_NUMBER", 12),
    13: ("BOEM_FIELD", 8),
    0: ("LEASE_NUMBER", 7),
    1: ("COMPLETION_NAME", 6),
    5: ("MON_O_PROD_VOL", 9),
    6: ("MON_G_PROD_VOL", 9),
    7: ("MON_WTR_PROD_VOL", 9),
    10: ("AREA_CODE_BLOCK_NUM", 8),
    11: ("OPERATOR_NUM", 5),
    12: ("SORT_NAME", 45),
    14: ("INJECTION_VOLUME", 9),
    16: ("FIRST_PROD_DATE", 8),
    17: ("UNIT_AGT_NUMBER", 10),
    18: ("UNIT_ALOC_SUFFIX", 2),
}

# Fields whose quotes _normalise_ogor_codes strips. The CSV reader already
# removes valid quoting ("G00001" is G00001), so a quote left in one of these
# came from malformed text (RFC 4180 section 2, item 5) and is refused rather
# than silently removed.
_OGOR_QUOTE_FREE_FIELDS = {
    0: "LEASE_NUMBER",
    4: "PRODUCT_CODE",
    9: "WELL_STAT_CD",
}

# Volume fields, numeric in the BSEE OGOR-A layout, checked here for a number
# or a blank. A shifted record can keep every width (block MC807 fits
# OPERATOR_NUM) and still put text where BSEE expects a volume (field code
# AA001 in INJECTION_VOLUME). Oil has its own check in _parse_oil_volume.
_OGOR_NUMERIC_FIELDS = {
    6: "MON_G_PROD_VOL",
    7: "MON_WTR_PROD_VOL",
    14: "INJECTION_VOLUME",
}
_NUMBER = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)")


def _check_ogor_records(handle, source: str, n_fields: int) -> int:
    """Check every OGOR-A record before pandas reads it; return the record count.

    pandas pads a short row with missing values (a row cut before the oil
    field became 0 bbl), turns a surplus field into an index (``1,234``
    unquoted moved every column one place and lost the lease), joins text
    after a closing quote (``"1"2`` became 12) and stops a field at a NUL
    byte (``1\\x002`` became 1). Python's strict CSV reader keeps all of these
    visible, so each one is refused here. Blank lines are skipped, as pandas
    skips them. A UTF-8 byte order mark at the start is dropped, as pandas
    drops it, so it cannot hide a malformed first field (``\ufeff"G0000"1``).
    A field wider than the BSEE layout allows, or text in a numeric field,
    means the fields have shifted. A quote left inside a key field after CSV
    parsing means the record is malformed.
    """
    text = io.TextIOWrapper(handle, encoding="utf-8-sig", newline="")
    reader = csv.reader(text, strict=True)
    count = 0
    try:
        for record in reader:
            if not record:
                continue
            if len(record) != n_fields:
                raise ValueError(
                    f"{source} line {reader.line_num}: OGOR-A record has "
                    f"{len(record)} fields, expected {n_fields}"
                )
            if any("\x00" in field for field in record):
                raise ValueError(
                    f"{source} line {reader.line_num}: OGOR-A record has a NUL byte"
                )
            for index, (name, width) in _OGOR_CODE_WIDTHS.items():
                value = record[index].strip()
                if len(value) > width:
                    raise ValueError(
                        f"{source} line {reader.line_num}: {name} {value!r} is "
                        f"{len(value)} characters, BSEE OGOR-A allows {width}; "
                        "fields are misaligned"
                    )
            for index, name in _OGOR_QUOTE_FREE_FIELDS.items():
                if '"' in record[index]:
                    raise ValueError(
                        f"{source} line {reader.line_num}: {name} "
                        f"{record[index]!r} has a quote inside the field; "
                        "the record is malformed"
                    )
            for index, name in _OGOR_NUMERIC_FIELDS.items():
                value = record[index].strip()
                if value and not _NUMBER.fullmatch(value):
                    raise ValueError(
                        f"{source} line {reader.line_num}: {name} {value!r} "
                        "is not a number; fields are misaligned"
                    )
            count += 1
    except csv.Error as exc:
        raise ValueError(
            f"{source} line {reader.line_num}: malformed OGOR-A record ({exc})"
        ) from exc
    return count


def _normalise_ogor_codes(frame: pd.DataFrame) -> pd.DataFrame:
    """Strip and uppercase the lease, product and well status codes.

    This runs on each archive before the duplicate check, so two records that
    differ only in padding or case (`` G00001``, ``g00001``, ``o``) are seen as
    the same record and one is dropped, not summed twice.
    """
    frame["LEASE_NUMBER"] = (
        frame["LEASE_NUMBER"]
        .astype(str)
        .str.strip()
        .str.replace('"', "", regex=False)
        .str.replace(" ", "", regex=False)
        .str.upper()
    )
    for col in ("PRODUCT_CODE", "WELL_STAT_CD"):
        frame[col] = (
            frame[col]
            .astype(str)
            .str.strip()
            .str.replace('"', "", regex=False)
            .str.upper()
        )
    return frame


def load_ogor_production(start_year: int = 2000, end_year: int = 2025) -> pd.DataFrame:
    """Load production from BSEE OGOR delimited zip files.

    Reads yearly OGOR-A archives, parses the fixed-width CSV, and returns
    a DataFrame with normalised LEASE_NUMBER, MON_O_PROD_VOL, and date.
    """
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
    for year in range(start_year, end_year + 1):
        zip_path = OGOR_ZIP_DIR / f"ogora{year}delimit.zip"
        if not zip_path.exists():
            continue
        with zipfile.ZipFile(zip_path, "r") as archive:
            parts = []
            for member in archive.infolist():
                if member.is_dir() or not member.filename.lower().endswith(".txt"):
                    continue
                source = f"{zip_path.name} / {member.filename}"
                with archive.open(member) as handle:
                    records = _check_ogor_records(handle, source, len(column_names))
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
                        converters={"MON_O_PROD_VOL": str},
                    )
                if len(frame) != records:
                    raise ValueError(
                        f"{source}: pandas read {len(frame)} rows from "
                        f"{records} OGOR-A records"
                    )
                frame["MON_O_PROD_VOL"] = _parse_oil_volume(frame["MON_O_PROD_VOL"])
                frame = _normalise_ogor_codes(frame)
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

    # Parse production date to datetime
    df["PRODUCTION_DATE"] = pd.to_numeric(df["PRODUCTION_DATE"], errors="coerce")
    df["date"] = pd.to_datetime(df["PRODUCTION_DATE"], format="%Y%m", errors="coerce")

    return df


def _lease_to_development(leases_df: pd.DataFrame) -> dict[str, str]:
    """Return LEASE_NUM -> DEV_NAME, refusing blank or conflicting names.

    A lease under two developments would otherwise go to whichever row came
    last, and a lease without a development would lose its production.
    """
    missing = [c for c in ("LEASE_NUM", "DEV_NAME") if c not in leases_df.columns]
    if missing:
        raise ValueError(f"lease table has no {', '.join(missing)} column")
    names = leases_df["DEV_NAME"].astype("string").str.strip()
    blank = names.isna() | names.eq("")
    if blank.any():
        leases = leases_df.loc[blank, "LEASE_NUM"].astype(str).tolist()
        raise ValueError(f"leases without a development name: {leases}")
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


def _build_first_oil_map(baseline: dict) -> dict[str, pd.Timestamp]:
    """Extract first_oil dates per development display name from baseline."""
    first_oil_map: dict[str, pd.Timestamp] = {}
    for proj_data in baseline["projects"].values():
        if proj_data.get("first_oil"):
            first_oil_map[proj_data["display_name"]] = pd.Timestamp(
                proj_data["first_oil"]
            )
    return first_oil_map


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
        Optional upper date bound (YYYY-MM-DD format). When *None* (default),
        uses the original V30 window ending 2025-05-31. When provided, uses
        that date as the upper bound instead.
    first_oil_overrides : dict, optional
        Mapping of development display name -> corrected first_oil date string.
        Applied on top of golden baseline dates to fix known errors without
        modifying the golden baseline itself.

    Returns a dict keyed by development display name, each containing:
      - total_oil_bbl: cumulative oil barrels
      - months: count of producing months
      - first_date: earliest production date
      - last_date: latest production date
      - monthly_production: DataFrame with date, oil_bbl columns
    """
    leases_df = load_v30_leases() if leases_df is None else leases_df
    end_year = 2025
    if end_date is not None:
        end_year = max(2025, int(end_date[:4]))
    ogor_df = load_ogor_production(start_year=2000, end_year=end_year)

    # Apply V30 time window: the V30 production data covers Sep 2000 through
    # May 2025 (the latest OGOR data FDAS had when building V30).
    upper_date = end_date if end_date is not None else "2025-05-31"
    ogor_df = ogor_df[
        (ogor_df["date"] >= "2000-09-01") & (ogor_df["date"] <= upper_date)
    ]

    dev_production = aggregate_production_by_development(ogor_df, leases_df)

    # Load per-development first_oil dates from golden baseline to exclude
    # pre-first-oil test/exploration production that FDAS excluded in V30.
    baseline = load_golden_baseline() if baseline is None else baseline
    first_oil_map = _build_first_oil_map(baseline)

    # Apply corrected first_oil dates (preserves golden baseline untouched)
    if first_oil_overrides:
        for dev_name, date_str in first_oil_overrides.items():
            first_oil_map[dev_name] = pd.Timestamp(date_str)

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
        dev_name = proj_data["display_name"]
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
