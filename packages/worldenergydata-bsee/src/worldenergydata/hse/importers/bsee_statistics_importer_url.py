# ABOUTME: URL-based BSEE statistics importer using public incident statistics data
# ABOUTME: Downloads from BSEE public API and processes aggregated safety statistics in memory

from typing import Any, Dict, List

from worldenergydata.bsee.data.processors.in_memory import MemoryProcessor
from worldenergydata.bsee.data.scrapers.bsee_web import BSEEWebScraper
from worldenergydata.common.logging import get_logger
from worldenergydata.hse.importers.bsee_statistics_importer import (
    BSEEStatisticsImporter,
)

logger = get_logger(__name__)


class BSEEStatisticsImporterURL(BSEEStatisticsImporter):
    """
    URL-based variant of BSEEStatisticsImporter.

    Downloads HSE safety statistics from the BSEE public data portal instead
    of using local CSV files. All normalization, validation, and persistence
    logic is inherited from parent class.

    Public Data Source:
        https://www.data.bsee.gov/Other/DataTables/IncidentInvestigations.aspx
        - Aggregated safety statistics and incident counts
        - Updated regularly by BSEE

    The download address below served a web page, not a zip, on 2026-11-12 and
    2026-12-18, so this importer has no working source. BSEE publishes yearly
    totals instead, without the operator and facility fields this importer needs:
    see ``worldenergydata.hse.incident_statistics`` and
    ``data/modules/hse/incident_statistics/annual_counts.csv``.

    Usage:
        importer = BSEEStatisticsImporterURL(db_session)
        stats = importer.import_data()
        logger.info(f"Imported: {stats['imported_count']}, Skipped: {stats['skipped_count']}")
    """

    # Incident statistics raw data (not ProductionRawData.zip which is production data)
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

    def fetch_data(self) -> List[Dict[str, Any]]:
        """
        Fetch raw safety statistics data from BSEE public API.

        Downloads incident statistics raw data from BSEE, extracts contents
        in memory, and returns records as list of dictionaries.

        Returns:
            List of dictionaries containing raw safety statistics from BSEE API

        Raises:
            ValueError: If download fails after all retries
            RuntimeError: If ZIP extraction or processing fails
        """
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
