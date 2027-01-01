"""
Lease Grouper Module for SME Financial Analysis
Groups and aggregates data by lease and development
Implements grouping logic from V20
"""

import logging
import math
import numbers
from decimal import Decimal
from fractions import Fraction
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd

from worldenergydata.bsee.data.utils.api_well_normalizer import (
    normalize_api_well_number,
)

from .data_loader import normalize_lease_number, pick_column, well_column

logger = logging.getLogger(__name__)


def group_leases_by_development(leases_df: pd.DataFrame) -> Dict[str, pd.DataFrame]:
    """
    Group leases by development name

    Args:
        leases_df: DataFrame with lease information

    Returns:
        Dictionary mapping development names to lease DataFrames. Rows with
        a missing or blank name are kept under ``UNASSIGNED_DEVELOPMENT``
        and counted in a warning (#2511).

    Raises:
        KeyError: if there is no ``DEV_NAME`` column.
        ValueError: if two different names give the same text key (``1``
            and ``"1"``), or a real name equals ``UNASSIGNED_DEVELOPMENT``.
    """
    if "DEV_NAME" not in leases_df.columns:
        raise KeyError("DEV_NAME")
    if leases_df.empty:
        return {}

    names = leases_df["DEV_NAME"].to_numpy(dtype=object)
    keys, blank = _development_keys(names)
    if blank.any():
        logger.warning(
            "%d lease row(s) have no development name; grouped under %s",
            int(blank.sum()),
            UNASSIGNED_DEVELOPMENT,
        )

    groups = {}
    for key in sorted(set(keys)):
        rows = np.flatnonzero(keys == key)
        _check_development_group(key, names[rows][~blank[rows]])
        groups[key] = leases_df.iloc[rows].copy()

    return groups


# Lease key for production from wells that the well table does not place on a
# lease. Without it those volumes fell out of every lease total.
UNMAPPED_LEASE = "UNMAPPED"

# Development key for leases with a missing or blank DEV_NAME (#2511).
UNASSIGNED_DEVELOPMENT = "UNASSIGNED"


def _development_keys(names):
    """Return the group key of each ``DEV_NAME`` value and its blank mask.

    Grouping and well selection both use this, so a key returned by
    ``group_leases_by_development`` always selects the same leases.
    """
    names = np.asarray(names, dtype=object).reshape(-1)
    blank = pd.isna(names) | np.array(
        [isinstance(v, str) and not v.strip() for v in names], dtype=bool
    )
    keys = np.array(
        [UNASSIGNED_DEVELOPMENT if b else str(v) for v, b in zip(names, blank)],
        dtype=object,
    )
    return keys, blank


def _check_development_group(key, named):
    """Refuse a group whose real names differ (``1``, ``"1"``) or are blank-keyed."""
    named = set(named)
    if len(named) > 1 or (key == UNASSIGNED_DEVELOPMENT and named):
        raise ValueError(
            f"lease rows give the same development name {key!r} "
            f"from different values: {sorted(map(repr, named))}"
        )


def _is_number(value):
    """True for real numbers (int, float, Decimal, NumPy).

    bool, text and durations (``np.timedelta64`` subclasses a NumPy
    integer) are not numbers.
    """
    if isinstance(value, (bool, np.bool_, np.timedelta64)):
        return False
    return isinstance(value, (numbers.Real, Decimal))


def _exact(value):
    """Return a real number as an exact rational, so ``==`` never rounds.

    NumPy would round an int to a float's width (``float16(2048) == 2049``),
    and ``np.longdouble.item()`` stays a long double, which is only float64
    wide on Windows. Integer ratios compare exactly on every build. Infinity
    has no ratio and becomes a signed Python float infinity, which no integer
    equals (a NumPy ``float16`` infinity would equal ``100000``, which
    overflows its 65504 limit). NaN is blank and never gets here.
    """
    if isinstance(value, numbers.Integral):
        return int(value)
    try:
        return Fraction(*value.as_integer_ratio())
    except (OverflowError, ValueError):
        if math.isinf(value):
            return math.copysign(math.inf, value)
        raise


def _lease_lookup(wells_df, columns):
    """Keep ambiguous keys separate so an unused alias cannot mask a valid API."""
    lookup = {}
    ambiguous = set()
    if "LEASE_NUM" in wells_df:
        leases = wells_df["LEASE_NUM"].astype("string").str.strip()
        for column in columns:
            if column is None:
                continue
            ids = wells_df[column]
            if column.upper() in ("API_WELL_NUMBER", "API"):
                ids = normalize_api_well_number(ids)
            for key, lease in zip(ids.astype("string").str.strip(), leases):
                if pd.isna(key) or pd.isna(lease) or not key or not lease:
                    continue
                if lookup.setdefault(key, lease) != lease:
                    ambiguous.add(key)
    return lookup, ambiguous


def _complete_sum(values):
    return values.sum(skipna=False) if values.notna().all() else float("nan")


def aggregate_production_by_lease(
    production_df: pd.DataFrame, wells_df: pd.DataFrame, leases_df: pd.DataFrame
) -> pd.DataFrame:
    """
    Aggregate production data by lease

    Args:
        production_df: Production data with well-level data
        wells_df: Well information with lease mapping
        leases_df: Lease information

    Returns:
        DataFrame with production aggregated by lease
    """
    if production_df.empty or wells_df.empty:
        return pd.DataFrame()

    result = production_df.copy()
    api = pick_column(wells_df, ["API_WELL_NUMBER", "API"])
    name = pick_column(wells_df, ["WELL_NAME", "WELL"])
    prod_api = pick_column(result, ["API_WELL_NUMBER", "API"])
    prod_name = pick_column(result, ["WELL_NAME", "WELL"])

    # Only match identifiers of the same kind. A name alone cannot choose
    # between two leases, regardless of the order of the metadata rows.
    if "YearMonth" in result and "OIL_BBL" in result and (prod_api or prod_name):
        if prod_api and api:
            wells = normalize_api_well_number(result[prod_api])
            keys = [api]
        else:
            wells = result[prod_name or prod_api].astype("string").str.strip()
            keys = [name] if prod_name else []
        lookup, ambiguous = _lease_lookup(wells_df, keys)
        clashes = ambiguous.intersection(wells.dropna())
        if clashes:
            raise ValueError(f"ambiguous well-to-lease mapping for {sorted(clashes)}")
        result["LEASE_NUM"] = wells.map(lookup).fillna(UNMAPPED_LEASE)
        return (
            result.groupby(["YearMonth", "LEASE_NUM"], dropna=False)["OIL_BBL"]
            .agg(_complete_sum)
            .reset_index()
        )

    # If production is in wide format (wells as columns)
    if "YearMonth" in result.columns:
        # Get well columns (all except YearMonth)
        well_cols = [c for c in result.columns if c != "YearMonth"]

        # Group wells by lease. Wells with no lease are kept under
        # UNMAPPED_LEASE so the lease columns still sum to the well total.
        lookup, ambiguous = _lease_lookup(wells_df, [api, name])
        lease_groups = {}
        # Keep the original labels for pandas indexing, including numeric APIs.
        keys = normalize_api_well_number(pd.Series(well_cols, dtype=object))
        for well, key in zip(well_cols, keys):
            if isinstance(well, str) and well.strip() in lookup:
                key = well.strip()
            if key in ambiguous:
                raise ValueError(f"ambiguous well-to-lease mapping for {key}")
            lease = lookup.get(key, UNMAPPED_LEASE)
            if lease not in lease_groups:
                lease_groups[lease] = []
            lease_groups[lease].append(well)

        # Sum production by lease
        lease_production = pd.DataFrame({"YearMonth": result["YearMonth"]})
        for lease, wells in lease_groups.items():
            lease_production[lease] = result[wells].sum(axis=1, skipna=False)

        return lease_production

    return pd.DataFrame()


def map_wells_to_leases(
    wells_df: pd.DataFrame, leases_df: pd.DataFrame
) -> Dict[str, Dict[str, Any]]:
    """
    Create mapping of wells to lease information

    Args:
        wells_df: Well data
        leases_df: Lease data

    Returns:
        Dictionary mapping well names to lease info
    """
    well_map = {}

    if wells_df.empty or leases_df.empty:
        return well_map

    # Keep legacy name keys when unique. If names repeat across leases,
    # expose the well identifiers, never a last-row-wins name lookup.
    column = pick_column(wells_df, ["WELL_NAME", "WELL"])
    if column is None or wells_df[column].astype(str).str.strip().duplicated().any():
        column = well_column(wells_df)
    lookup, ambiguous = _lease_lookup(wells_df, [column])
    if ambiguous:
        raise ValueError(f"ambiguous well-to-lease mapping for {sorted(ambiguous)}")

    # Create lease lookup
    lease_lookup = {}
    if "LEASE_NUM" in leases_df.columns:
        for _, row in leases_df.iterrows():
            lease_num = str(row["LEASE_NUM"]).strip()
            lease_lookup[lease_num] = {
                "lease_name": row.get("LEASE_NAME", ""),
                "dev_name": row.get("DEV_NAME", ""),
                "dev_type": row.get("DEV_TYPE_EFF", ""),
                "block": row.get("BLOCK", ""),
            }

    for well, lease_num in lookup.items():
        well_map[well] = {"lease_num": lease_num, **lease_lookup.get(lease_num, {})}

    return well_map


class LeaseGrouper:
    """
    Groups and aggregates data by lease for financial analysis
    Implements V20 grouping and aggregation logic
    """

    def __init__(self):
        """Initialize lease grouper"""
        self._groups = {}
        self._well_lease_map = {}
        self._lease_summary = None

    def group_by_development(
        self, leases_df: pd.DataFrame, normalize: bool = True
    ) -> Dict[str, pd.DataFrame]:
        """
        Group leases by development

        Args:
            leases_df: Lease data
            normalize: Whether to normalize lease numbers

        Returns:
            Dictionary of development groups
        """
        if leases_df.empty:
            return {}

        df = leases_df.copy()

        # Normalize lease numbers if requested
        if normalize and "LEASE_NUM" in df.columns:
            df["LEASE_NUM"] = df["LEASE_NUM"].apply(normalize_lease_number)

        # Group by development
        self._groups = group_leases_by_development(df)
        return self._groups

    def map_wells_to_leases(
        self, wells_df: pd.DataFrame, leases_df: pd.DataFrame
    ) -> Dict[str, Dict[str, Any]]:
        """
        Create well to lease mapping

        Args:
            wells_df: Well data
            leases_df: Lease data

        Returns:
            Well to lease mapping
        """
        self._well_lease_map = map_wells_to_leases(wells_df, leases_df)
        return self._well_lease_map

    def aggregate_production_by_lease(
        self,
        production_df: pd.DataFrame,
        wells_df: pd.DataFrame,
        leases_df: pd.DataFrame,
    ) -> pd.DataFrame:
        """
        Aggregate production by lease

        Args:
            production_df: Production data
            wells_df: Well data
            leases_df: Lease data

        Returns:
            Production aggregated by lease
        """
        return aggregate_production_by_lease(production_df, wells_df, leases_df)

    def group_development_wells(
        self, dev_name: str, wells_df: pd.DataFrame, leases_df: pd.DataFrame
    ) -> pd.DataFrame:
        """
        Get wells for a specific development

        Args:
            dev_name: Development key from ``group_by_development`` (a raw
                text name such as ``""`` maps to the same key; a raw number
                matches stored numbers of exactly the same value)
            wells_df: Well data
            leases_df: Lease data

        Returns:
            Wells in the development

        Raises:
            KeyError: if ``leases_df`` has no ``DEV_NAME`` column.
            ValueError: if the development is one the grouping refuses, or a
                raw number matches more than one development key.
        """
        if wells_df.empty or leases_df.empty:
            return pd.DataFrame()
        if "DEV_NAME" not in leases_df.columns:
            raise KeyError("DEV_NAME")

        # Same key as the grouping, so blank and numeric names keep their wells
        names = leases_df["DEV_NAME"].to_numpy(dtype=object)
        keys, blank = _development_keys(names)
        (want,), (want_blank,) = _development_keys([dev_name])
        if not want_blank and _is_number(dev_name):
            # A raw number matches numbers of exactly equal value only, so a
            # name pandas stored as a float still matches (7 -> 7.0), and a
            # name that only prints alike does not (float16("0.1") != 0.1).
            query = _exact(dev_name)
            hit = np.array(
                [
                    not b and _is_number(v) and _exact(v) == query
                    for v, b in zip(names, blank)
                ],
                dtype=bool,
            )
        else:
            hit = keys == want
        matched = sorted(set(keys[hit]))
        if len(matched) > 1:
            raise ValueError(
                f"development name {dev_name!r} matches more than one "
                f"development: {matched}"
            )
        if matched:
            rows = keys == matched[0]
            _check_development_group(matched[0], names[rows][~blank[rows]])
            hit = rows
        dev_leases = leases_df["LEASE_NUM"][hit].tolist()

        # Filter wells by lease
        if "LEASE_NUM" in wells_df.columns:
            return wells_df[wells_df["LEASE_NUM"].isin(dev_leases)]

        return pd.DataFrame()

    def create_lease_summary(
        self,
        leases_df: pd.DataFrame,
        wells_df: pd.DataFrame,
        production_df: pd.DataFrame,
    ) -> pd.DataFrame:
        """
        Create summary statistics by lease

        Args:
            leases_df: Lease data
            wells_df: Well data
            production_df: Production data

        Returns:
            Summary DataFrame
        """
        if leases_df.empty:
            return pd.DataFrame()

        summary = leases_df[["LEASE_NUM", "LEASE_NAME", "DEV_NAME"]].copy()

        # Add well counts
        if not wells_df.empty and "LEASE_NUM" in wells_df.columns:
            well_counts = (
                wells_df.groupby("LEASE_NUM")
                .agg(
                    WELL_COUNT=("LEASE_NUM", "count"),
                    ACTIVE_WELLS=(
                        "STATUS",
                        lambda x: (
                            (x == "ACTIVE").sum()
                            if "STATUS" in wells_df.columns
                            else len(x)
                        ),
                    ),
                )
                .reset_index()
            )

            summary = summary.merge(well_counts, on="LEASE_NUM", how="left")
            summary["WELL_COUNT"] = summary["WELL_COUNT"].fillna(0).astype(int)
            summary["ACTIVE_WELLS"] = summary["ACTIVE_WELLS"].fillna(0).astype(int)

        # Add production totals
        if not production_df.empty:
            lease_prod = self.aggregate_production_by_lease(
                production_df, wells_df, leases_df
            )

            if not lease_prod.empty:
                # Sum total production by lease
                if "LEASE_NUM" in lease_prod.columns:
                    total_prod = (
                        lease_prod.groupby("LEASE_NUM")["OIL_BBL"]
                        .agg(_complete_sum)
                        .reset_index()
                    )
                    total_prod.columns = ["LEASE_NUM", "TOTAL_PRODUCTION"]
                else:
                    # Production columns are lease numbers
                    lease_cols = [c for c in lease_prod.columns if c != "YearMonth"]
                    total_prod = pd.DataFrame(
                        {
                            "LEASE_NUM": lease_cols,
                            "TOTAL_PRODUCTION": [
                                _complete_sum(lease_prod[c]) for c in lease_cols
                            ],
                        }
                    )

                summary = summary.merge(total_prod, on="LEASE_NUM", how="left")

        self._lease_summary = summary
        return summary

    def get_lease_time_range(
        self, lease_num: str, production_df: pd.DataFrame, wells_df: pd.DataFrame
    ) -> Tuple[pd.Timestamp, pd.Timestamp]:
        """
        Get production time range for a lease

        Args:
            lease_num: Lease number
            production_df: Production data
            wells_df: Well data

        Returns:
            Tuple of (start_date, end_date)
        """
        if production_df.empty or wells_df.empty:
            return (pd.NaT, pd.NaT)

        # Get wells for lease
        lease_wells = wells_df[wells_df["LEASE_NUM"] == lease_num]
        well_col = pick_column(lease_wells, ["WELL_NAME", "WELL", "API_WELL_NUMBER"])

        if not well_col:
            return (pd.NaT, pd.NaT)

        well_names = lease_wells[well_col].tolist()

        # Find production dates
        if "YearMonth" in production_df.columns:
            # Check if wells are columns
            well_cols = [w for w in well_names if w in production_df.columns]
            if well_cols:
                # Find non-zero production
                prod_sum = production_df[well_cols].sum(axis=1)
                nonzero = production_df[prod_sum > 0]["YearMonth"]
                if not nonzero.empty:
                    return (nonzero.min(), nonzero.max())

        return (pd.NaT, pd.NaT)

    def filter_active_leases(self, leases_df: pd.DataFrame) -> pd.DataFrame:
        """
        Filter for active leases only

        Args:
            leases_df: Lease data

        Returns:
            Active leases only
        """
        if leases_df.empty:
            return leases_df

        if "PRODUCTION_STATUS" in leases_df.columns:
            return leases_df[leases_df["PRODUCTION_STATUS"] == "ACTIVE"]

        return leases_df

    def process_production_gaps(self, production_df: pd.DataFrame) -> pd.DataFrame:
        """
        Handle production gaps in data

        Args:
            production_df: Production data with potential gaps

        Returns:
            Production data with gaps handled
        """
        if production_df.empty:
            return production_df

        result = production_df.copy()

        # Fill zero production months (gaps) but maintain actual zeros
        # This is important for economic calculations

        return result

    def get_development_summary(self, dev_name: str) -> Dict[str, Any]:
        """
        Get summary statistics for a development

        Args:
            dev_name: Development name

        Returns:
            Summary dictionary
        """
        if dev_name not in self._groups:
            return {}

        dev_group = self._groups[dev_name]

        summary = {
            "development": dev_name,
            "lease_count": len(dev_group),
            "lease_numbers": (
                dev_group["LEASE_NUM"].tolist()
                if "LEASE_NUM" in dev_group.columns
                else []
            ),
            "dev_type": (
                dev_group["DEV_TYPE_EFF"].iloc[0]
                if "DEV_TYPE_EFF" in dev_group.columns
                else ""
            ),
            "blocks": (
                dev_group["BLOCK"].unique().tolist()
                if "BLOCK" in dev_group.columns
                else []
            ),
        }

        return summary

    def create_development_hierarchy(
        self, leases_df: pd.DataFrame, wells_df: pd.DataFrame
    ) -> Dict[str, Dict[str, List[str]]]:
        """
        Create hierarchical structure: Development -> Lease -> Wells

        Args:
            leases_df: Lease data
            wells_df: Well data

        Returns:
            Hierarchical dictionary
        """
        hierarchy = {}

        # Group by development
        dev_groups = self.group_by_development(leases_df)

        for dev_name, dev_leases in dev_groups.items():
            hierarchy[dev_name] = {}

            # For each lease in development
            for lease_num in dev_leases["LEASE_NUM"]:
                # Find wells for this lease
                if not wells_df.empty and "LEASE_NUM" in wells_df.columns:
                    lease_wells = wells_df[wells_df["LEASE_NUM"] == lease_num]
                    well_col = pick_column(
                        lease_wells, ["WELL_NAME", "WELL", "API_WELL_NUMBER"]
                    )

                    if well_col:
                        hierarchy[dev_name][lease_num] = lease_wells[well_col].tolist()
                    else:
                        hierarchy[dev_name][lease_num] = []
                else:
                    hierarchy[dev_name][lease_num] = []

        return hierarchy
