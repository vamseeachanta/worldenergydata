# ABOUTME: Concrete importer for BSEE safety statistics database CSV data
# ABOUTME: Implements CSV parsing and field normalization for aggregated HSE statistics records

import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

from worldenergydata.common.logging import get_logger
from worldenergydata.hse.importers.bsee_statistics_importer import (
    BSEEStatisticsImporter as AggregateImporter,
)
from worldenergydata.hse.importers.bsee_statistics_importer import read_statistics_csv
from worldenergydata.modules.hse.importers.base_importer import BaseImporter

logger = get_logger(__name__)


def _parse_integer_count(value: object) -> int:
    """Use the same nonnegative integer grammar for CSV and numeric inputs."""
    text = str(value).strip()
    if re.fullmatch(r"[+-]?\d+(?:\.0+)?", text) is None:
        raise ValueError("Count must be digits with an optional zero-only fraction")
    count = int(text.partition(".")[0])
    if count < 0:
        raise ValueError("Count must be nonnegative")
    return count


class BSEEStatisticsImporter(BaseImporter):
    """
    Concrete importer for BSEE safety statistics database.

    Imports aggregated HSE safety statistics from BSEE CSV files.
    Handles CSV parsing, field normalization, and data type conversion
    for quarterly and annual aggregated incident statistics.

    Usage:
        importer = BSEEStatisticsImporter(db_session, csv_file_path="statistics.csv")
        stats = importer.import_data()
        logger.info(f"Imported: {stats['imported_count']}, Skipped: {stats['skipped_count']}")
    """

    def __init__(self, db_session, csv_file_path: str = None):
        """
        Initialize BSEE statistics importer.

        Args:
            db_session: SQLAlchemy database session
            csv_file_path: Path to BSEE statistics CSV file (optional)
        """
        super().__init__(db_session)
        self.csv_file_path = csv_file_path

    def fetch_data(self) -> List[Dict[str, Any]]:
        """
        Fetch raw statistics data from CSV file.

        Reads BSEE statistics CSV file and returns records as list of dictionaries.
        Expected CSV columns:
        - incident_id: BSEE incident identifier
        - report_date: Date of statistical report (YYYY-MM-DD or YYYY-MM-DD HH:MM:SS)
        - operator_name: Operating company name
        - severity: Severity level (fatality, lost_time, recordable, near_miss, minor)
        - facility: Facility name (optional)
        - field: Field name (optional)
        - operational_period: Days operating in quarter (integer as string, optional)
        - total_incidents: Total incident count (integer as string, optional)
        - fatality_count: Number of fatalities (integer as string, optional)
        - lost_time_count: Number of lost time incidents (integer as string, optional)
        - recordable_count: Number of recordable incidents (integer as string, optional)
        - near_miss_count: Number of near miss incidents (integer as string, optional)
        - minor_count: Number of minor incidents (integer as string, optional)

        Returns:
            List of dictionaries containing raw CSV data

        Raises:
            FileNotFoundError: If CSV file does not exist
            ValueError: If CSV file is invalid or malformed
        """
        if not self.csv_file_path:
            raise ValueError("csv_file_path not provided")

        csv_path = Path(self.csv_file_path)

        if not csv_path.exists():
            raise FileNotFoundError(f"CSV file not found: {self.csv_file_path}")

        try:
            return read_statistics_csv(csv_path)
        except pd.errors.EmptyDataError:
            # Empty CSV file (only headers or completely empty)
            return []
        except Exception as e:
            raise ValueError(f"Failed to parse CSV file: {e}")

    def normalize_data(self, raw_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Normalize raw CSV data to match database schema.

        Performs field mapping from BSEE statistics CSV format to HSEIncident
        database schema and converts data types as needed.

        Field Mappings:
        - incident_id → bsee_incident_id
        - report_date (string) → incident_date (datetime)
        - operator_name → operator
        - incident_type → source classification if supplied
        - severity → severity (unchanged)
        - facility → facility_name
        - field → field_name
        - operational_period (string) → operational_period (integer)
        - total_incidents (string) → total_incidents (integer)
        - fatality_count (string) → fatality_count (integer)
        - lost_time_count (string) → lost_time_count (integer)
        - recordable_count (string) → recordable_count (integer)
        - near_miss_count (string) → near_miss_count (integer)
        - minor_count (string) → minor_count (integer)

        Args:
            raw_data: Raw data dictionary from CSV

        Returns:
            Normalized dictionary matching HSEIncident schema
        """
        # Normalize scalar missingness before the is-not-None field guards;
        # copying also leaves the caller's record unchanged.
        # pandas 2.3 isna (None, NaN, NA and NaT):
        # https://pandas.pydata.org/pandas-docs/version/2.3/reference/api/pandas.isna.html
        raw_data = {
            key: None if pd.api.types.is_scalar(value) and pd.isna(value) else value
            for key, value in raw_data.items()
        }
        normalized = {}

        # Required field: bsee_incident_id
        if "incident_id" in raw_data:
            normalized["bsee_incident_id"] = raw_data["incident_id"]

        # Required field: incident_date (convert string to datetime)
        if "report_date" in raw_data:
            date_str = raw_data["report_date"]
            if isinstance(date_str, str):
                # Try parsing with time component first
                try:
                    normalized["incident_date"] = datetime.strptime(
                        date_str, "%Y-%m-%d %H:%M:%S"
                    )
                except ValueError:
                    # Fall back to date-only format
                    try:
                        normalized["incident_date"] = datetime.strptime(
                            date_str, "%Y-%m-%d"
                        )
                    except ValueError:
                        # If parsing fails, keep original (will fail validation)
                        normalized["incident_date"] = date_str
            else:
                # Already datetime object
                normalized["incident_date"] = date_str

        # Required field: operator
        if "operator_name" in raw_data:
            normalized["operator"] = raw_data["operator_name"]

        normalized["incident_type"] = raw_data.get("incident_type")

        # Required field: severity
        if "severity" in raw_data:
            normalized["severity"] = raw_data["severity"]

        # Optional field: facility_name
        if "facility" in raw_data:
            normalized["facility_name"] = raw_data["facility"]
        else:
            normalized["facility_name"] = None

        # Optional field: field_name
        if "field" in raw_data:
            normalized["field_name"] = raw_data["field"]
        else:
            normalized["field_name"] = None

        for field in AggregateImporter._COUNT_FIELDS:
            value = raw_data.get(field)
            try:
                normalized[field] = (
                    None if value is None else _parse_integer_count(value)
                )
            except ValueError:
                # Preserve the legacy None result, but reject the record on import.
                normalized[field] = None
                normalized.setdefault("_invalid_counts", []).append(field)

        return normalized

    def validate_data(self, normalized_data: Dict[str, Any]) -> bool:
        """Validate a normalized incident dictionary, including older records.

        Optional counts are absent, None or nonnegative Python or NumPy integers.
        If present, _invalid_counts lists count fields that failed conversion.
        """
        valid = super().validate_data(normalized_data)
        if not isinstance(normalized_data, dict):
            return False
        invalid = normalized_data.get("_invalid_counts", ())
        if not isinstance(invalid, (tuple, list)) or any(
            not isinstance(name, str) or name not in AggregateImporter._COUNT_FIELDS
            for name in invalid
        ):
            self.validation_errors.append("_invalid_counts must list count fields")
            return False
        for field in AggregateImporter._COUNT_FIELDS:
            value = normalized_data.get(field)
            # pandas excludes booleans and timedelta64 from integer scalars.
            if field in invalid or (
                value is not None and (not pd.api.types.is_integer(value) or value < 0)
            ):
                self.validation_errors.append(f"{field} must be a nonnegative integer")
                valid = False
        return valid
