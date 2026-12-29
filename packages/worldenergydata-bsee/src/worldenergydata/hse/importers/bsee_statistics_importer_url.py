# ABOUTME: URL-based BSEE statistics importer using public incident statistics data
# ABOUTME: Keep published period totals separate from operator-level ZIP records.

from datetime import datetime, timezone
from typing import Any, Dict, List

import httpx

from worldenergydata.bsee.data.processors.in_memory import MemoryProcessor
from worldenergydata.bsee.data.scrapers.bsee_web import BSEEWebScraper
from worldenergydata.common.logging import get_logger
from worldenergydata.hse.importers.bsee_statistics_importer import (
    BSEEStatisticsImporter,
)
from worldenergydata.hse.incident_statistics import LISTING_URL, parse_listing
from worldenergydata.hse.monthly_refresh_fetch import CitizenFetcher

logger = get_logger(__name__)


class BSEEStatisticsImporterURL(BSEEStatisticsImporter):
    """Import operator-level ZIP records or read BSEE public totals separately.

    The old ZIP address served HTML on 2026-11-12 and 2026-12-18. There is
    no verified live operator feed. Use fetch_public_totals() for the annual
    listing. Its totals have no operator and cannot populate SafetyStatistic.
    """

    BSEE_INCIDENT_STATS_URL = (
        "https://www.data.bsee.gov/Other/Files/IncidentStatisticsRawData.zip"
    )

    def __init__(self, db_session, use_optimized: bool = True):
        """
        Initialize URL-based BSEE statistics importer.

        Args:
            db_session: SQLAlchemy database session
            use_optimized: Whether to use optimized processing for large files (default True)
        """
        super().__init__(db_session, csv_file_path=None)
        self.use_optimized = use_optimized
        self.scraper = BSEEWebScraper()
        self.processor = MemoryProcessor(use_optimized=use_optimized)

    @staticmethod
    def fetch_public_totals() -> list[dict]:
        """Validate all published categories without summing overlapping counts."""
        with httpx.Client(timeout=30) as client:
            fetcher = CitizenFetcher(client, "worldenergydata-hse-refresh/1")
            response = fetcher.fetch(LISTING_URL)
        retrieved = datetime.now(timezone.utc).isoformat()
        return [
            {
                "source_url": LISTING_URL,
                "retrieved_at_utc": retrieved,
                "period_type": item.period.kind,
                "period_start": item.period.start.isoformat(),
                "report_date": item.period.end.isoformat(),
                "fatality_count": item.counts["fatalities"],
                **item.counts,
                "notes": item.notes,
            }
            for item in parse_listing(response.text)
        ]

    def fetch_data(self) -> List[Dict[str, Any]]:
        """Read the historical operator ZIP format and check its columns."""
        # Download ZIP file to memory
        zip_data = self.scraper.download_zip_to_memory(
            self.BSEE_INCIDENT_STATS_URL, data_type="default"
        )

        if zip_data is None:
            raise ValueError(
                f"Failed to download data from {self.BSEE_INCIDENT_STATS_URL}"
            )

        # Process ZIP contents in memory using generic processor
        # Statistics data is not well/production/WAR specific
        processed_data = self.processor.process_zip_in_memory(zip_data)

        # Convert DataFrames to list of dictionaries for BaseImporter compatibility
        records = []
        for _filename, file_data in processed_data.items():
            if isinstance(file_data, dict) and "data" in file_data:
                df = file_data["data"]
            else:
                df = file_data

            if not {"report_date", "operator_name"}.issubset(df.columns) or not (
                set(self._COUNT_FIELDS) - {"operational_period"}
            ).intersection(df.columns):
                raise ValueError("Expected operator-level incident statistics")

            file_records = df.to_dict("records")
            records.extend(file_records)

        return records

    # normalize_data(), validate_data(), is_duplicate(), and import_record()
    # inherited from BSEEStatisticsImporter.
    # Persists to SafetyStatistic model (not HSEIncident).
    # Field mappings:
    #   - report_date (string) → report_date (datetime)
    #   - operator_name → operator
    #   - facility → facility_name
    #   - operational_period, total_incidents, counts (string) → integers
