"""Keep BSEE violation counts separate from paid civil penalties."""

from pathlib import Path

from worldenergydata.bsee.data.scrapers.bsee_web import BSEEWebScraper
from worldenergydata.hse.acquirers.bsee_acquirer import BSEE_DATASETS
from worldenergydata.hse.importers._bsee_archive import ArchiveProcessor
from worldenergydata.hse.importers.bsee_incs_importer import (
    INCS_PRIMARY_FILE,
    BSEEINCSImporter,
)
from worldenergydata.hse.importers.bsee_penalties_importer import BSEEPenaltiesImporter


class BSEEPenaltiesImporterURL(BSEEPenaltiesImporter):
    """Download operator INC counts. An INC provides no evidence of payment.

    For paid amounts supply a transcription of a BSEE civil penalty summary
    in the parent importer's CSV layout, with penalty_status set to paid.
    https://www.bsee.gov/what-we-do/safety-enforcement/civil-penalties-program
    """

    BSEE_INC_DATA_URL = BSEE_DATASETS["incs"]

    def __init__(
        self,
        db_session,
        use_optimized: bool = True,
        *,
        paid_summary_csv: Path | None = None,
    ):
        super().__init__(db_session, csv_file_path=paid_summary_csv)
        self.use_optimized = use_optimized
        self.scraper = BSEEWebScraper()
        mapper = BSEEINCSImporter(".")
        counts = {"WARNING_INCS", "COMP_SHUTIN_INCS", "FAC_SHUTIN_INCS"}

        def violations(row, index):
            if any(not row[key].isdecimal() for key in counts):
                raise ValueError(f"Invalid INC counts in {INCS_PRIMARY_FILE}")
            records = mapper._normalize_row(row, index)
            if not records and mapper._parse_date(row["INC_DATE"]) is None:
                raise ValueError(f"Invalid INC_DATE in {INCS_PRIMARY_FILE}")
            return records

        self.processor = ArchiveProcessor(
            INCS_PRIMARY_FILE,
            counts | {"INC_DATE", "BUS_ASC_NAME", "BUS_ASC_CODE", "REGION"},
            violations,
            use_optimized,
        )

    def normalize_data(self, raw_data):
        normalized = super().normalize_data(raw_data)
        for key in ("inc_count", "region", "description"):
            if key in raw_data:
                normalized[key] = raw_data[key]
        return normalized

    def fetch_data(self) -> list[dict]:
        """Read either a paid summary or the primary INC operator table."""
        if self.csv_file_path is not None:
            rows = super().fetch_data()
            if not rows:
                raise ValueError("Empty paid civil penalty summary")
            for row in rows:
                data = self.normalize_data(row)
                if (
                    data["penalty_status"] != "paid"
                    or data["penalty_amount"] is None
                    or data["penalty_amount"] < 0
                    or not self.validate_data(data)
                ):
                    raise ValueError("Invalid paid civil penalty summary")
            return rows

        zip_data = self.scraper.download_zip_to_memory(
            self.BSEE_INC_DATA_URL, data_type="default"
        )

        if zip_data is None:
            raise ValueError(f"Failed to download data from {self.BSEE_INC_DATA_URL}")

        records = []
        for table in self.processor.process_zip_in_memory(zip_data).values():
            frame = table["data"] if isinstance(table, dict) else table
            records.extend(frame.to_dict("records"))
        return records
