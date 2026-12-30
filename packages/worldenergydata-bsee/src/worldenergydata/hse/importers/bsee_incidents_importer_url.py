"""Download BSEE incident investigations and map the investigation table."""

from worldenergydata.bsee.data.scrapers.bsee_web import BSEEWebScraper
from worldenergydata.hse.acquirers.bsee_acquirer import BSEE_DATASETS
from worldenergydata.hse.importers._bsee_archive import ArchiveProcessor
from worldenergydata.hse.importers.bsee_incidents_importer import BSEEIncidentsImporter
from worldenergydata.hse.importers.bsee_incinv_importer import (
    INCINV_FILENAME,
    BSEEIncInvImporter,
)


class BSEEIncidentsImporterURL(BSEEIncidentsImporter):
    """Reuse the file classifications with order-independent investigation IDs."""

    # Only investigations can lack classification evidence in this feed.
    VALID_INCIDENT_TYPES = BSEEIncidentsImporter.VALID_INCIDENT_TYPES | {"unknown"}
    VALID_SEVERITY_LEVELS = BSEEIncidentsImporter.VALID_SEVERITY_LEVELS | {"unknown"}

    BSEE_INCIDENT_DATA_URL = BSEE_DATASETS["incident_investigations"]

    def __init__(self, db_session, use_optimized: bool = True):
        super().__init__(db_session, csv_file_path=None)
        self.use_optimized = use_optimized
        self.scraper = BSEEWebScraper()
        mapper = BSEEIncInvImporter(".")

        def investigations(row, suffix):
            """Map a stripped investigation row and stable numeric suffix."""
            record = mapper._normalize_row(row, suffix)
            if record is None:
                raise ValueError(f"Invalid DATE_OCCURRED in {INCINV_FILENAME}")
            return [record]

        self.processor = ArchiveProcessor(
            INCINV_FILENAME,
            {"DATE_OCCURRED", "ACCIDENT_TYPE", "AREA_BLOCK", "LEASE_NUMBER"},
            investigations,
            use_optimized,
            identity_fields=(
                "DATE_OCCURRED",
                "MILITARY_TIME",
                "LEASE_NUMBER",
                "AREA_BLOCK",
                "ACCIDENT_TYPE",
                "PANEL_DISTRICT",
            ),
        )

    def normalize_data(self, raw_data):
        normalized = super().normalize_data(raw_data)
        normalized["investigation_status"] = raw_data.get("investigation_status")
        return normalized

    def fetch_data(self) -> list[dict]:
        """Read the primary investigation table from IncInvRawData.zip."""
        zip_data = self.scraper.download_zip_to_memory(
            self.BSEE_INCIDENT_DATA_URL, data_type="default"
        )

        if zip_data is None:
            raise ValueError(
                f"Failed to download data from {self.BSEE_INCIDENT_DATA_URL}"
            )

        records = []
        for table in self.processor.process_zip_in_memory(zip_data).values():
            frame = table["data"] if isinstance(table, dict) else table
            records.extend(frame.to_dict("records"))
        return records
