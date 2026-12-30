# ABOUTME: Importer for BSEE incident investigation raw data (comma-separated txt)
# ABOUTME: Reads mv_acc_investigations.txt and maps to HSEIncident model

"""
BSEE Incident Investigation Importer

Reads the BSEE incident investigation raw data file (mv_acc_investigations.txt),
a comma-separated text file with columns:
    DATE_OCCURRED, MILITARY_TIME, LEASE_NUMBER, AREA_BLOCK,
    ACCIDENT_TYPE, PANEL_DISTRICT, STATUS

Maps records to the HSEIncident database model.

Usage:
    # As module — use DataResolver so the path resolves correctly whether
    # data/ is in-repo or symlinked to /mnt/ace per #359.
    from worldenergydata.common.data_resolver import get_module_data
    from worldenergydata.hse.importers.bsee_incinv_importer import BSEEIncInvImporter

    importer = BSEEIncInvImporter(data_dir=get_module_data("hse") / "raw/bsee")
    records = importer.load()
    logger.info(f"Loaded {len(records)} incident investigation records")

    # CLI
    uv run python -m worldenergydata.hse.importers.bsee_incinv_importer \\
        --data-dir "$(get_module_data hse)/raw/bsee"
"""

import argparse
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from worldenergydata.common import get_logger
from worldenergydata.common.validation import PatternRule

logger = get_logger(__name__)

# File location within the extracted BSEE data directory
INCINV_SUBDIR = "IncInvRawData"
INCINV_FILENAME = "mv_acc_investigations.txt"

# A label needs a word or code such as H2S. Reject missing-value markers.
_ACCIDENT_LABEL = PatternRule(
    "ACCIDENT_TYPE",
    r"(?i)(?![-– ]*(?:n/?a|nat|nan|none|null|true|false|inf|infinity)[-– ]*\Z)"
    r"(?=.*\b[a-z][0-9]*[a-z])[^\x00-\x1f\x7f-\x9f\u2028\u2029]+\Z",
)

# Only these injury codes establish severity, in descending priority.
ACCIDENT_SEVERITY_MAP: Dict[str, str] = {
    "fatality": "fatality",
    "lta": "lost_time",
    "rw/jt": "recordable",
}
ACCIDENT_TYPE_MAP: Dict[str, str] = {
    **dict.fromkeys(ACCIDENT_SEVERITY_MAP, "injury"),
    "injury": "injury",
    "other injury": "injury",
    "required evacuation": "injury",
    "spill": "spill",
    "pollution": "spill",
}

# Look only for listed categories. A dash can be unspaced (FATALITY-USCG)
# but must not split a negation. Day qualifiers include both (1-3) and >3days.
_CATEGORY = re.compile(
    r"(?:^|(?<!\bno)(?<!\bnon)[-–]) *("
    + "|".join(map(re.escape, ACCIDENT_TYPE_MAP))
    + r") *(?=[-–(]|> *\d+ *days?\b|$)"
)

# Descriptions can include a release or break within a longer category.
_NEGATED = re.compile(r"\b(?:no|non|not|without)\b[-– ]*[^-–]*")
_RELEASE = re.compile(r"\b(?:(?:gas|h2s) release|release of h2s)\b")

# Require a component and a failure mode at the end of a BSEE category.
# This excludes "Crane", "Failure to bleed gas" and "Crane failure drill".
_COMPONENT_FAILURE = re.compile(
    r"\b(?:"
    r"(?:equipment|crane|boom|drawworks|shaft|seal|weld|line|eline|mooring|"
    r"ballast control|dynamically position|structural|casing|piping|slings?|"
    r"lubricator|shaker|packer|regulator|wellhead|choke|valve|pump|tank|hose|rig) "
    r"(?:failure(?: and rupture)?|failed|broke|collapse|parted(?: at rigfloor)?|burst|ruptured?)"
    r"|line severed by crane|accidental sheared pipe|derrick fell on heliport"
    r"|rupture of nitrogen bottle|failure of ball valve"
    r")\.? *(?=[-–(]|$)"
)


class BSEEIncInvImporter:
    """
    Importer for BSEE incident investigation raw data.

    Reads the comma-separated mv_acc_investigations.txt file and produces
    normalized records compatible with the HSEIncident model.

    Attributes:
        data_dir: Root directory containing BSEE raw data subdirectories.
    """

    def __init__(self, data_dir: str):
        """
        Initialize the importer.

        Args:
            data_dir: Path to the BSEE raw data directory (parent of IncInvRawData/).
        """
        self.data_dir = Path(data_dir)
        self.file_path = self.data_dir / INCINV_SUBDIR / INCINV_FILENAME

    def load(self) -> List[Dict[str, Any]]:
        """
        Load and normalize incident investigation records.

        Read a Windows-1252 CSV with text fields, preserving blank cells
        for validation. Accident labels must satisfy both category mappers.

        Returns:
            List of normalized record dictionaries.

        Raises:
            FileNotFoundError: If the data file does not exist.
        """
        if not self.file_path.exists():
            raise FileNotFoundError(
                f"Incident investigation file not found: {self.file_path}"
            )

        logger.info("Reading incident investigations from %s", self.file_path)

        # The C parser truncates text at a NUL before PatternRule can reject it.
        df = pd.read_csv(
            self.file_path,
            engine="python",
            dtype=str,
            encoding="cp1252",
            keep_default_na=False,
        )

        # Strip whitespace from column names and values
        df.columns = df.columns.str.strip()
        if "ACCIDENT_TYPE" not in df or df["ACCIDENT_TYPE"].isna().any():
            raise ValueError("Missing ACCIDENT_TYPE")
        for col in df.columns:
            df[col] = df[col].str.strip()

        logger.info("Read %d raw records", len(df))

        records = []
        for idx, row in df.iterrows():
            record = self._normalize_row(row, idx)
            if record is not None:
                records.append(record)

        logger.info("Normalized %d records (from %d raw)", len(records), len(df))
        return records

    def _normalize_row(
        self,
        row: pd.Series,
        row_index: int,
    ) -> Optional[Dict[str, Any]]:
        """
        Normalize a single raw row to HSEIncident-compatible dictionary.

        Args:
            row: Pandas Series containing raw column values.
            row_index: Row index for generating composite ID.

        Returns:
            Normalized dictionary, or None if the row cannot be parsed.
        """
        # Parse date
        incident_date = self._parse_date(
            row.get("DATE_OCCURRED"),
            row.get("MILITARY_TIME"),
        )
        if incident_date is None:
            logger.warning(
                "Skipping row %d: cannot parse date '%s'",
                row_index,
                row.get("DATE_OCCURRED"),
            )
            return None

        # Extract fields
        lease_number = row.get("LEASE_NUMBER", "")
        area_block = row.get("AREA_BLOCK", "")
        accident_type_raw = row.get("ACCIDENT_TYPE", "").lower().strip("- ").strip()
        panel_district = row.get("PANEL_DISTRICT", "")
        status = row.get("STATUS", "")

        # Generate composite ID: INCINV-{date}-{lease}-{index}
        date_str = incident_date.strftime("%Y%m%d")
        bsee_incident_id = f"INCINV-{date_str}-{lease_number}-{row_index}"

        # Map accident type
        incident_type = self._map_accident_type(accident_type_raw)
        severity = self._map_severity(accident_type_raw)

        return {
            "bsee_incident_id": bsee_incident_id,
            "incident_date": incident_date,
            "operator": "BSEE Reported",  # Not in raw data
            "lease_number": lease_number if lease_number else None,
            "block_number": area_block if area_block else None,
            "incident_type": incident_type,
            "severity": severity,
            "description": (
                f"Accident type: {accident_type_raw}; "
                f"District: {panel_district}; "
                f"Area/Block: {area_block}"
            ),
            "investigation_status": status if status else None,
        }

    def _parse_date(
        self,
        date_str: Optional[str],
        time_str: Optional[str],
    ) -> Optional[datetime]:
        """
        Parse BSEE date and time strings into datetime.

        Handles M/D/YYYY format from the raw data.

        Args:
            date_str: Date string in M/D/YYYY format.
            time_str: Military time string in H:MM format (optional).

        Returns:
            Parsed datetime object, or None if parsing fails.
        """
        if not date_str or date_str == "nan":
            return None

        try:
            dt = datetime.strptime(date_str.strip(), "%m/%d/%Y")
        except ValueError:
            try:
                dt = datetime.strptime(date_str.strip(), "%Y-%m-%d")
            except ValueError:
                return None

        # Attempt to add time component
        if time_str and time_str != "nan":
            try:
                time_str = time_str.strip().strip('"')
                parts = time_str.split(":")
                hour = int(parts[0])
                minute = int(parts[1]) if len(parts) > 1 else 0
                dt = dt.replace(hour=hour, minute=minute)
            except (ValueError, IndexError):
                pass  # Keep date without time

        return dt

    def _map_accident_type(self, raw_type: str) -> str:
        """Infer incident type from single-line BSEE category text, else unknown.

        Require a word or code with two letters, optionally separated by
        digits. Reject controls, missing-value markers and non-text scalars.
        """
        if (
            not isinstance(raw_type, str)
            or not _ACCIDENT_LABEL.validate(raw_type).is_valid
        ):
            raise ValueError("Invalid ACCIDENT_TYPE")
        text = raw_type.lower()
        categories = _CATEGORY.findall(text)
        for label, value in ACCIDENT_TYPE_MAP.items():
            if label in categories:
                return value
        description = _NEGATED.sub("", text)
        if _RELEASE.search(description):
            return "spill"
        if _COMPONENT_FAILURE.search(description):
            return "equipment_failure"
        return "unknown"

    def _map_severity(self, raw_type: str) -> str:
        """Infer injury severity from single-line BSEE category text, else unknown.

        Require a word or code with two letters, optionally separated by
        digits. Reject controls, missing-value markers and non-text scalars.
        """
        if (
            not isinstance(raw_type, str)
            or not _ACCIDENT_LABEL.validate(raw_type).is_valid
        ):
            raise ValueError("Invalid ACCIDENT_TYPE")
        categories = _CATEGORY.findall(raw_type.lower())
        for label, value in ACCIDENT_SEVERITY_MAP.items():
            if label in categories:
                return value
        return "unknown"

    def summary(self) -> Dict[str, Any]:
        """
        Generate summary statistics for the loaded data.

        Returns:
            Dictionary with count, date range, and type breakdown.
        """
        records = self.load()
        if not records:
            return {"count": 0}

        dates = [r["incident_date"] for r in records if r.get("incident_date")]
        types = {}
        for r in records:
            t = r.get("incident_type", "unknown")
            types[t] = types.get(t, 0) + 1

        return {
            "count": len(records),
            "date_min": min(dates).isoformat() if dates else None,
            "date_max": max(dates).isoformat() if dates else None,
            "incident_types": types,
        }


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Import BSEE incident investigation raw data",
    )
    parser.add_argument(
        "--data-dir",
        required=True,
        help="Directory containing BSEE raw data (parent of IncInvRawData/)",
    )
    parser.add_argument(
        "--summary",
        action="store_true",
        default=False,
        help="Print summary statistics instead of full records",
    )
    return parser


def main(argv: Optional[list] = None) -> None:
    """CLI entry point for BSEE incident investigation import."""
    parser = build_parser()
    args = parser.parse_args(argv)

    importer = BSEEIncInvImporter(data_dir=args.data_dir)

    if args.summary:
        stats = importer.summary()
        logger.info("Incident Investigation Summary:")
        for key, value in stats.items():
            logger.info("  %s: %s", key, value)
    else:
        records = importer.load()
        logger.info(
            "Loaded %d incident investigation records from %s",
            len(records),
            args.data_dir,
        )

        # Print first few records as sample
        for record in records[:3]:
            logger.info("  Sample: %s", record)

    logger.info("BSEE incident investigation import complete")


if __name__ == "__main__":
    main()
