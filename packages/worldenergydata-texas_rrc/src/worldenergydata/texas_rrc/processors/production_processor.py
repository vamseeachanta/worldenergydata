# ABOUTME: Production data processor for Texas RRC oil and gas production records
# ABOUTME: Handles aggregation, normalization, unit conversions, and DataFrame processing

"""
Production Data Processor for Texas RRC.

Processes and transforms oil and gas production data from Texas RRC
with support for aggregation, filtering, unit conversions, and DataFrame operations.
"""

import logging
from datetime import datetime
from typing import Any, Dict, Iterator, List, Optional, Union

import pandas as pd

from worldenergydata.common.units import BOE_BASIS_REPORTING, MCF_PER_BOE_REPORTING

from ..district_inputs import NUMERIC_DISTRICT_COLUMNS, require_district_names
from ..validators import TexasDataValidator

logger = logging.getLogger(__name__)

_BLANK_TOKENS = frozenset({"", "nan", "none", "<na>", "null", "n/a"})


def strict_volume_values(values: pd.Series, column: str) -> pd.Series:
    """Parse a volume column; a blank is missing, unparseable text raises.

    A blank or null cell (or the text ``nan``, ``none``, ``<na>``, ``null``,
    ``n/a``) is returned as NaN (callers read it as 0.0, as
    before).  Any other text that is not a number, for example ``"1,234"``
    (the RRC PDQ layout documents no thousands separator), raises
    ``ValueError`` naming the column, the count and examples: reading it as
    0.0 would make the total short by that volume without a message (PRO-140).
    """
    text = values.map(lambda v: v.strip() if isinstance(v, str) else v)
    blank = text.isna() | text.map(
        lambda v: isinstance(v, str) and v.lower() in _BLANK_TOKENS
    ).astype(bool)
    # Box dates and durations so pandas cannot read their nanoseconds
    # (including the NaT sentinel) as production volumes.
    parsed = pd.to_numeric(text.mask(blank).astype(object), errors="coerce")
    unparsed = parsed.isna() & ~blank
    if unparsed.any():
        examples = ", ".join(repr(v) for v in values[unparsed].head(3))
        raise ValueError(
            f"{column} has {int(unparsed.sum())} unparseable value(s) "
            f"({examples}); totals would omit them"
        )
    return parsed


def _count_undated(
    df: pd.DataFrame, key: pd.Series, result: pd.DataFrame, column: str
) -> pd.DataFrame:
    """Count the rows a date group-by left out (PRO-140).

    ``groupby`` drops rows whose date key is missing.  They are counted beside
    the result in ``attrs["dropped_rows"]`` (rows, oil, gas and the reason)
    with a warning, so the totals are visibly short by that volume.
    """
    undated = key.isna()
    dropped = {"rows": int(undated.sum()), "reason": f"missing {column}"}
    for volume in ("oil_production", "gas_production"):
        if volume in df.columns:
            dropped[volume] = float(
                pd.to_numeric(df.loc[undated, volume], errors="coerce").sum()
            )
    result.attrs["dropped_rows"] = dropped
    if dropped["rows"]:
        logger.warning(
            "Production rows without a %s left out of the totals: %s", column, dropped
        )
    return result


def _sum_unless_not_evaluated(values: pd.Series) -> float:
    """Sum a BOE column; one not-evaluated (NaN) member makes the total NaN."""
    # Records carry None for a not-evaluated BOE; coerce it to NaN first.
    return pd.to_numeric(values, errors="coerce").sum(skipna=False)


def merge_volume_aliases(field: str, aliases: Dict[str, pd.Series]) -> pd.Series:
    """Merge the input columns that all name one volume field, row by row.

    Several spellings map to one field (``gas_production``, ``GAS_MCF``,
    ``OG_GAS_PROD``, ``LEASE_GAS_PROD_VOL``...).  Each row keeps its sole
    populated value; equal values count once; a blank alias never erases a
    reported volume, whatever the key order.  Different volumes for one row
    raise ``ValueError``: choosing one would report the other as missing.
    """
    parsed = pd.DataFrame(
        {
            column: strict_volume_values(values, column)
            for column, values in aliases.items()
        }
    )
    distinct = parsed.nunique(axis=1, dropna=True)
    conflicts = distinct > 1
    if conflicts.any():
        example = parsed[conflicts].iloc[0].dropna().to_dict()
        raise ValueError(
            f"{field} has {int(conflicts.sum())} row(s) with conflicting volumes "
            f"across {', '.join(map(repr, aliases))} (for example {example})"
        )
    return parsed.bfill(axis=1).iloc[:, 0]


def _reporting_boe(data):
    """Combine the two liquids in bbl and the two gas streams in Mcf."""
    liquids = data.get("oil_production", 0.0) + data.get("condensate", 0.0)
    gas = data.get("gas_production", 0.0) + data.get("casinghead_gas", 0.0)
    return liquids + gas / MCF_PER_BOE_REPORTING


class ProductionProcessor:
    """
    Processor for Texas RRC production data.

    Features:
    - Production data aggregation by lease, field, or district
    - Date range filtering
    - Unit conversions (MCF, BBL, etc.)
    - Data validation and cleaning
    - Pandas DataFrame support
    """

    # Unit conversion factors. Each is a decimal prefix change, so its basis
    # is the unit definition itself.
    UNIT_CONVERSIONS = {
        "mcf_to_mmcf": 0.001,  # MCF to MMCF
        "bbl_to_mbbl": 0.001,  # Barrels to thousand barrels
    }

    # PRO-127 (#2515, desk decision): gas volumes are in Mcf. RRC Production
    # Data Query Dump Manual, OG_LEASE_CYCLE, pp. 12-13, field descriptions
    # LEASE_GAS_PROD_VOL and LEASE_CSGD_PROD_VOL (cited in
    # operator_screen/io.py), and the GAS_MCF / CASINGHEAD_GAS_MCF column names.
    # BOE = liquids bbl + total gas Mcf / MCF_PER_BOE_REPORTING (the reporting
    # convention); every BOE value carries BOE_BASIS_REPORTING beside it. The
    # earlier 0.1714 boe/Mcf had no recorded basis (PRO-116) and does not
    # return; against it the gas part of a BOE is 2.76 % lower (1/6 / 0.1714).
    BOE_BASIS = BOE_BASIS_REPORTING

    # Raw lease fields use the same units as their loader aliases.
    VOLUME_COLUMNS = (
        "oil_production",
        "gas_production",
        "water_production",
        "condensate",
        "casinghead_gas",
    )

    # Column name mappings for common PDQ formats
    COLUMN_MAPPINGS = {
        "DISTRICT_NO": "district_no",
        "OG_DIST_NO": "district_no",
        "DIST_NO": "district_no",
        "DISTRICT_NAME": "district",
        "LEASE_NO": "lease_number",
        "LEASE_NAME": "lease_name",
        "OPERATOR_NO": "operator_number",
        "OPERATOR_NAME": "operator_name",
        "FIELD_NO": "field_number",
        "FIELD_NAME": "field_name",
        "LEASE_OIL_PROD_VOL": "oil_production",
        "LEASE_GAS_PROD_VOL": "gas_production",
        "LEASE_COND_PROD_VOL": "condensate",
        "LEASE_CSGD_PROD_VOL": "casinghead_gas",
        "OG_OIL_PROD": "oil_production",
        "OG_GAS_PROD": "gas_production",
        "OG_COND_PROD": "condensate",
        "OIL_BBL": "oil_production",
        "OIL_PROD": "oil_production",
        "GAS_MCF": "gas_production",
        "GAS_PROD": "gas_production",
        "COND_BBL": "condensate",
        "CONDENSATE": "condensate",
        "WATER_BBL": "water_production",
        "WATER_PROD": "water_production",
        "CASINGHEAD_GAS_MCF": "casinghead_gas",
        "PROD_DATE": "production_date",
        "CYCLE_YEAR_MONTH": "production_date",
        "CYCLE_YEAR": "year",
        "CYCLE_MONTH": "month",
    }

    def __init__(self, validator: Optional[TexasDataValidator] = None):
        """
        Initialize production processor.

        Args:
            validator: Optional pre-configured validator
        """
        self.validator = validator or TexasDataValidator()
        self._records_processed = 0
        self._records_invalid = 0

    def process(
        self,
        data: Union[pd.DataFrame, List[Dict[str, Any]]],
        validate: bool = True,
    ) -> Union[pd.DataFrame, List[Dict[str, Any]]]:
        """
        Process production data from DataFrame or list of records.

        Args:
            data: Input data as DataFrame or list of dicts
            validate: Whether to validate records

        Returns:
            Processed data in the same format as input
        """
        if isinstance(data, pd.DataFrame):
            require_district_names(data.columns)
            return self._process_dataframe(data, validate)
        for record in data:
            require_district_names(record)
        return self._process_records(data, validate)

    def _process_dataframe(
        self,
        df: pd.DataFrame,
        validate: bool = True,
    ) -> pd.DataFrame:
        """
        Process production data from a pandas DataFrame.

        Args:
            df: Input DataFrame with production data
            validate: Whether to validate records

        Returns:
            Processed DataFrame with normalized columns
        """
        if df.empty:
            return df

        self._records_processed = 0
        self._records_invalid = 0

        # Create a copy to avoid modifying the original
        result = df.copy()

        # Normalize column names
        result = self._normalize_columns(result)

        # Normalize district values
        if "district" in result.columns:
            result["district"] = result["district"].apply(
                lambda x: (
                    self.validator.normalize_district(str(x)) if pd.notna(x) else None
                )
            )

        # Parse production date
        if "production_date" in result.columns:
            result["production_date"] = result["production_date"].apply(
                self._parse_production_date
            )
        elif "year" in result.columns and "month" in result.columns:
            result["production_date"] = result.apply(
                lambda row: (
                    f"{int(row['year'])}-{int(row['month']):02d}"
                    if pd.notna(row.get("year")) and pd.notna(row.get("month"))
                    else None
                ),
                axis=1,
            )

        # Convert numeric fields
        for field in self.VOLUME_COLUMNS:
            if field in result.columns:
                result[field] = strict_volume_values(result[field], field).fillna(0.0)

        result["boe_total"] = _reporting_boe(result)
        result["boe_basis"] = self.BOE_BASIS
        result.attrs["boe_basis"] = self.BOE_BASIS

        # Normalize API numbers if present
        if "api_number" in result.columns:
            result["api_number_14"] = result["api_number"].apply(
                self._normalize_api_to_14_digit
            )

        # Validation
        if validate:
            valid_mask = result.apply(self._validate_row, axis=1)
            invalid_count = (~valid_mask).sum()
            self._records_invalid = invalid_count
            self._records_processed = len(result) - invalid_count
            result = result[valid_mask].copy()
        else:
            self._records_processed = len(result)

        logger.info(
            f"Processed {self._records_processed} DataFrame rows, "
            f"{self._records_invalid} invalid"
        )
        return result

    def _normalize_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Normalize column names to standard format.

        Args:
            df: Input DataFrame

        Returns:
            DataFrame with normalized column names
        """
        # Create mapping from uppercase to standard names
        rename_map = {}
        for col in df.columns:
            upper_col = col.strip().upper().replace(" ", "_").replace("-", "_")
            if upper_col in self.COLUMN_MAPPINGS:
                rename_map[col] = self.COLUMN_MAPPINGS[upper_col]
            else:
                rename_map[col] = upper_col.lower()

        # Volume aliases are merged from the input columns before renaming;
        # renaming alone leaves duplicate labels (GAS_MCF and OG_GAS_PROD).
        df = df.copy()
        for field in self.VOLUME_COLUMNS:
            sources = [col for col, name in rename_map.items() if name == field]
            if len(sources) > 1:
                merged = merge_volume_aliases(field, {col: df[col] for col in sources})
                df = df.drop(columns=sources)
                df[field] = merged
                for col in sources:
                    del rename_map[col]

        return df.rename(columns=rename_map)

    def _validate_row(self, row: pd.Series) -> bool:
        """
        Validate a single row of production data.

        Args:
            row: DataFrame row

        Returns:
            True if valid
        """
        record = row.to_dict()
        is_valid, _ = self.validator.validate_production_data(record)
        return is_valid

    def _normalize_api_to_14_digit(self, api: Any) -> Optional[str]:
        """
        Normalize API number to 14-digit format.

        Texas uses 10-digit API (42-XXX-XXXXX), extended to 14-digit
        with sidetrack (2 digits) and completion (2 digits) suffixes.

        Args:
            api: API number in various formats

        Returns:
            14-digit API number or None
        """
        if pd.isna(api) or api is None:
            return None

        # Clean the input
        api_str = str(api).strip().replace("-", "").replace(" ", "")

        # Handle different lengths
        if len(api_str) == 10:
            # Standard Texas API: add 0000 suffix (original wellbore, first completion)
            return f"{api_str}0000"
        elif len(api_str) == 12:
            # Has sidetrack, add completion suffix
            return f"{api_str}00"
        elif len(api_str) == 14:
            return api_str
        elif len(api_str) > 14:
            return api_str[:14]
        else:
            # Invalid length
            return None

    def _process_records(
        self,
        records: List[Dict[str, Any]],
        validate: bool = True,
    ) -> List[Dict[str, Any]]:
        """
        Process production records from a list of dicts.

        Args:
            records: Raw production records
            validate: Whether to validate records

        Returns:
            Processed and validated records
        """
        processed = []
        self._records_processed = 0
        self._records_invalid = 0

        for record in records:
            try:
                processed_record = self._process_record(record)

                if validate:
                    is_valid, errors = self.validator.validate_production_data(
                        processed_record
                    )
                    if not is_valid:
                        logger.debug(f"Invalid record: {errors}")
                        self._records_invalid += 1
                        continue

                processed.append(processed_record)
                self._records_processed += 1

            except Exception as e:
                logger.warning(f"Error processing record: {e}")
                self._records_invalid += 1

        logger.info(
            f"Processed {self._records_processed} records, "
            f"{self._records_invalid} invalid"
        )
        return processed

    def _process_record(self, record: Dict[str, Any]) -> Dict[str, Any]:
        """
        Process a single production record.

        Args:
            record: Raw record

        Returns:
            Processed record
        """
        processed = record.copy()
        # Collect every alias of a volume field from the original input first,
        # so a blank alias cannot overwrite a reported volume.
        aliases: Dict[str, Dict[str, pd.Series]] = {}
        for column in record:
            key = column.strip().upper().replace(" ", "_").replace("-", "_")
            field = self.COLUMN_MAPPINGS.get(key, key.lower())
            if field in self.VOLUME_COLUMNS:
                aliases.setdefault(field, {})[column] = pd.Series(
                    [processed.pop(column)], dtype=object
                )
            elif key in NUMERIC_DISTRICT_COLUMNS or field == "district":
                processed[field] = processed.pop(column)
        for field, columns in aliases.items():
            processed[field] = merge_volume_aliases(field, columns)[0]

        # Normalize district
        if "district" in processed:
            processed["district"] = self.validator.normalize_district(
                str(processed["district"])
            )

        # Parse production date
        if "production_date" in processed:
            processed["production_date"] = self._parse_production_date(
                processed["production_date"]
            )

        # Ensure numeric fields are floats
        for field in self.VOLUME_COLUMNS:
            if field in processed:
                # PRO-140: unparseable text such as "1,234" raises; blank is 0.0.
                value = strict_volume_values(pd.Series([processed[field]]), field)
                processed[field] = 0.0 if pd.isna(value[0]) else float(value[0])

        processed["boe_total"] = _reporting_boe(processed)
        processed["boe_basis"] = self.BOE_BASIS

        # Normalize API to 14-digit if present
        if "api_number" in processed:
            processed["api_number_14"] = self._normalize_api_to_14_digit(
                processed["api_number"]
            )

        return processed

    def _parse_production_date(self, date_value: Any) -> Optional[str]:
        """
        Parse production date to ISO format (YYYY-MM).

        Args:
            date_value: Date value in various formats

        Returns:
            ISO date string or None
        """
        if date_value is None or pd.isna(date_value):
            return None

        date_str = str(date_value).strip()
        if not date_str:
            return None

        # Try various date formats
        formats = [
            "%Y%m",  # YYYYMM (common in PDQ)
            "%Y-%m",  # YYYY-MM
            "%m/%Y",  # MM/YYYY
            "%Y-%m-%d",  # YYYY-MM-DD
            "%m/%d/%Y",  # MM/DD/YYYY
        ]

        for fmt in formats:
            try:
                dt = datetime.strptime(date_str, fmt)
                return dt.strftime("%Y-%m")
            except ValueError:
                continue

        return date_str

    def aggregate_monthly(
        self,
        data: Union[pd.DataFrame, List[Dict[str, Any]]],
    ) -> pd.DataFrame:
        """
        Aggregate production data by month.

        Args:
            data: Production data

        Returns:
            DataFrame with monthly aggregates
        """
        if isinstance(data, list):
            df = pd.DataFrame(data)
        else:
            df = data.copy()

        if df.empty:
            return df

        agg_cols = {
            "oil_production": "sum",
            "gas_production": "sum",
            "water_production": "sum",
            "condensate": "sum",
            "boe_total": _sum_unless_not_evaluated,
            "boe_basis": "first",
        }

        # Filter to columns that exist
        agg_cols = {k: v for k, v in agg_cols.items() if k in df.columns}

        if "production_date" not in df.columns:
            return df

        result = df.groupby("production_date").agg(agg_cols).reset_index()
        return _count_undated(df, df["production_date"], result, "production_date")

    def aggregate_annual(
        self,
        data: Union[pd.DataFrame, List[Dict[str, Any]]],
    ) -> pd.DataFrame:
        """
        Aggregate production data by year.

        Args:
            data: Production data

        Returns:
            DataFrame with annual aggregates
        """
        if isinstance(data, list):
            df = pd.DataFrame(data)
        else:
            df = data.copy()

        if df.empty:
            return df

        # Extract year from production_date
        if "production_date" in df.columns:
            df["year"] = df["production_date"].apply(
                lambda x: x[:4] if x and len(x) >= 4 else None
            )
        elif "year" not in df.columns:
            return df

        agg_cols = {
            "oil_production": "sum",
            "gas_production": "sum",
            "water_production": "sum",
            "condensate": "sum",
            "boe_total": _sum_unless_not_evaluated,
            "boe_basis": "first",
        }

        # Filter to columns that exist
        agg_cols = {k: v for k, v in agg_cols.items() if k in df.columns}

        result = df.groupby("year").agg(agg_cols).reset_index()
        return _count_undated(df, df["year"], result, "year")

    def aggregate_by_district(
        self,
        data: Union[pd.DataFrame, List[Dict[str, Any]]],
    ) -> pd.DataFrame:
        """
        Aggregate production by RRC district.

        Args:
            data: Production data

        Returns:
            DataFrame with district-level aggregates, including a missing-key
            group for unclassified records. Local CSV workflow summaries count
            classified districts and report unclassified production separately.
        """
        if isinstance(data, list):
            df = pd.DataFrame(data)
        else:
            df = data.copy()

        if df.empty or "district" not in df.columns:
            return df

        agg_cols = {
            "oil_production": "sum",
            "gas_production": "sum",
            "water_production": "sum",
            "condensate": "sum",
            "boe_total": _sum_unless_not_evaluated,
            "boe_basis": "first",
        }

        # Filter to columns that exist
        agg_cols = {k: v for k, v in agg_cols.items() if k in df.columns}

        # Retain unclassified production rather than silently reducing totals.
        # pandas 2.3.3 (2025), DataFrame.groupby, dropna parameter:
        # https://pandas.pydata.org/pandas-docs/version/2.3.3/reference/api/pandas.DataFrame.groupby.html
        districts = df.groupby("district", dropna=False)
        result = districts.agg(agg_cols).reset_index()

        # Add lease count if available
        if "lease_number" in df.columns:
            lease_counts = districts["lease_number"].nunique().reset_index()
            lease_counts.columns = ["district", "lease_count"]
            result = result.merge(lease_counts, on="district", how="left")

        return result

    def aggregate_by_lease(
        self,
        data: Union[pd.DataFrame, List[Dict[str, Any]]],
    ) -> pd.DataFrame:
        """
        Aggregate production by the composite lease keys present in the input.

        Keys are lease_number plus lease_name, operator_name and district when
        present. Missing values form retained groups: rows with the same known
        keys and missing-key positions are summed together. Incomplete keys are
        not filled from complete rows, and empty strings remain literal values.
        This also retains production whose lease_number itself is missing.

        Args:
            data: Production data

        Returns:
            DataFrame with lease-level aggregates
        """
        if isinstance(data, list):
            df = pd.DataFrame(data)
        else:
            df = data.copy()

        if df.empty or "lease_number" not in df.columns:
            return df

        # Group by lease and aggregate
        group_cols = ["lease_number"]
        if "lease_name" in df.columns:
            group_cols.append("lease_name")
        if "operator_name" in df.columns:
            group_cols.append("operator_name")
        if "district" in df.columns:
            group_cols.append("district")

        agg_cols = {
            "oil_production": "sum",
            "gas_production": "sum",
            "water_production": "sum",
            "condensate": "sum",
            "boe_total": _sum_unless_not_evaluated,
            "boe_basis": "first",
        }

        # Filter to columns that exist
        agg_cols = {k: v for k, v in agg_cols.items() if k in df.columns}

        # pandas 2.3 DataFrame.groupby, dropna and Examples (retrieved 2026-10-21):
        # dropna=False retains NA keys rather than discarding their production.
        # https://pandas.pydata.org/pandas-docs/version/2.3/reference/api/pandas.DataFrame.groupby.html
        return df.groupby(group_cols, as_index=False, dropna=False).agg(agg_cols)

    def filter_by_date_range(
        self,
        data: Union[pd.DataFrame, List[Dict[str, Any]]],
        start_date: str,
        end_date: str,
    ) -> Union[pd.DataFrame, List[Dict[str, Any]]]:
        """
        Filter data by date range.

        Args:
            data: Production data
            start_date: Start date (YYYY-MM format)
            end_date: End date (YYYY-MM format)

        Returns:
            Filtered data
        """
        if isinstance(data, pd.DataFrame):
            if "production_date" not in data.columns:
                return data
            mask = (data["production_date"] >= start_date) & (
                data["production_date"] <= end_date
            )
            return data[mask].copy()

        # List of dicts
        return [
            r
            for r in data
            if r.get("production_date")
            and start_date <= r["production_date"] <= end_date
        ]

    def iter_processed(
        self,
        records: Iterator[Dict[str, Any]],
        validate: bool = True,
    ) -> Iterator[Dict[str, Any]]:
        """
        Process records with streaming.

        Args:
            records: Iterator of raw records
            validate: Whether to validate

        Yields:
            Processed records
        """
        for record in records:
            try:
                processed = self._process_record(record)

                if validate:
                    is_valid, _ = self.validator.validate_production_data(processed)
                    if not is_valid:
                        continue

                yield processed

            except Exception as e:
                logger.warning(f"Error processing record: {e}")

    @property
    def stats(self) -> Dict[str, Any]:
        """Get processor statistics."""
        return {
            "records_processed": self._records_processed,
            "records_invalid": self._records_invalid,
            "validation_stats": self.validator.get_statistics(),
        }


__all__ = ["ProductionProcessor"]
