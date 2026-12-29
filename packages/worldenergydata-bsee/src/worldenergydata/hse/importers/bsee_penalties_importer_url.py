"""Keep BSEE violation counts separate from paid civil penalties."""

import csv
from pathlib import Path

from worldenergydata.bsee.data.scrapers.bsee_web import BSEEWebScraper
from worldenergydata.common.validation import RequiredRule
from worldenergydata.hse.acquirers.bsee_acquirer import BSEE_DATASETS
from worldenergydata.hse.database.models import HSEIncident, ViolationIncident
from worldenergydata.hse.importers._bsee_archive import ArchiveProcessor
from worldenergydata.hse.importers._csv_fields import _AMOUNT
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

        def violations(row, suffix):
            """Map a stripped operator row and stable numeric suffix to INC categories."""
            if any(
                not RequiredRule(key).validate(row[key]).is_valid
                for key in ("BUS_ASC_CODE", "REGION")
            ):
                raise ValueError(
                    f"Missing INC operator code or region in {INCS_PRIMARY_FILE}"
                )
            if any(not row[key].isdecimal() for key in counts):
                raise ValueError(f"Invalid INC counts in {INCS_PRIMARY_FILE}")
            records = mapper._normalize_row(row, suffix)
            if not records and mapper._parse_date(row["INC_DATE"]) is None:
                raise ValueError(f"Invalid INC_DATE in {INCS_PRIMARY_FILE}")
            return records

        self.processor = ArchiveProcessor(
            INCS_PRIMARY_FILE,
            counts | {"INC_DATE", "BUS_ASC_NAME", "BUS_ASC_CODE", "REGION"},
            violations,
            use_optimized,
            identity_fields=("INC_DATE", "REGION", "BUS_ASC_CODE"),
        )

    def normalize_data(self, raw_data):
        normalized = super().normalize_data(raw_data)
        for key in ("inc_count", "region", "description"):
            if key in raw_data:
                normalized[key] = raw_data[key]
        return normalized

    def fetch_data(self) -> list[dict]:
        """Read the primary INC table or preflight a nonempty paid CSV.

        A local UTF-8 CSV must have unique headers and equal-width rows.
        Paid rows require a trimmed text case ID, incident date, operator,
        severity, nonnegative dollar amount and explicit paid status. A case
        may recur only with the same normalized values, including stored cases.
        """
        if self.csv_file_path is not None:
            required = {
                key: RequiredRule(key)
                for key in (
                    "incident_id",
                    "incident_date",
                    "operator_name",
                    "severity",
                    "penalty_amount",
                    "penalty_status",
                )
            }
            # Check the original header before mapping cells to names. Pandas
            # would silently rename a second penalty_amount to penalty_amount.1.
            rows = []
            try:
                with Path(self.csv_file_path).open(
                    encoding="utf-8-sig", newline=""
                ) as stream:
                    reader = csv.reader(stream, strict=True)
                    fields = [name.strip() for name in next(reader, [])]
                    if (
                        not required.keys() <= set(fields)
                        or len(fields) != len(set(fields))
                        or "" in fields
                    ):
                        raise ValueError("Invalid paid civil penalty columns")
                    for cells in reader:
                        if not cells:
                            continue
                        if len(cells) != len(fields):
                            raise ValueError("Invalid paid civil penalty row width")
                        # Preserve the parent CSV reader's missing-value policy.
                        rows.append(
                            {
                                key: None if value in ("", "NA") else value
                                for key, value in zip(fields, cells)
                            }
                        )
            except (csv.Error, UnicodeDecodeError) as exc:
                raise ValueError("Malformed paid civil penalty CSV") from exc
            if not rows:
                raise ValueError("Empty paid civil penalty summary")
            cases = {}
            for row in rows:
                if any(
                    not rule.validate(row[key]).is_valid
                    for key, rule in required.items()
                ):
                    raise ValueError("Missing required paid civil penalty field")
                case_id = row["incident_id"].strip()
                row["incident_id"] = case_id
                data = self.normalize_data(row)
                if (
                    case_id.casefold() in {"na", "nan", "none", "null"}
                    or len(case_id) > HSEIncident.bsee_incident_id.type.length
                    or not _AMOUNT.fullmatch(row["penalty_amount"].strip())
                    or data["penalty_status"] != "paid"
                    or data["penalty_amount"] is None
                    or data["penalty_amount"] < 0
                    or not self.validate_data(data)
                ):
                    raise ValueError("Invalid paid civil penalty summary")
                if cases.setdefault(case_id, data) != data:
                    raise ValueError(f"Conflicting paid case {case_id}")

            # BaseImporter commits one row at a time and skips by ID alone.
            # Check all existing cases before returning any rows for import.
            if self.db_session is not None:
                stored = (
                    self.db_session.query(HSEIncident, ViolationIncident)
                    .outerjoin(ViolationIncident)
                    .filter(HSEIncident.bsee_incident_id.in_(cases))
                )
                for incident, violation in stored:
                    case_id = incident.bsee_incident_id
                    if violation is None or any(
                        getattr(incident, key, getattr(violation, key, None)) != value
                        for key, value in cases[case_id].items()
                    ):
                        raise ValueError(f"Conflicting stored paid case {case_id}")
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
