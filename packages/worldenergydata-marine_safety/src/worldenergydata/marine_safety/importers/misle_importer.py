"""
MISLE Data Importer

Imports USCG MISLE (Marine Information for Safety and Law Enforcement)
database files into the marine safety database.
"""

import csv
import logging
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional, Tuple

from sqlalchemy.orm import Session

from worldenergydata.marine_safety.database.models import (
    Incident,
    Location,
    Vessel,
)
from worldenergydata.marine_safety.importers.base_importer import BaseImporter
from worldenergydata.marine_safety.processors.data_cleaner import DataCleaner
from worldenergydata.marine_safety.processors.data_normalizer import (
    DataNormalizer,
)

logger = logging.getLogger(__name__)


class MISLEImporter(BaseImporter):
    """
    Imports USCG MISLE marine casualty data.

    Expected source format: CSV or Access database export
    Expected fields (may vary):
    - Case number / Incident ID
    - Incident date/time
    - Location (lat/lon or description)
    - Incident type
    - Vessel information
    - Casualties (fatalities, injuries)
    - Damage estimates
    - Investigation details
    """

    # MISLE field name mappings (adjust based on actual file structure)
    FIELD_MAPPINGS = {
        "CASENUMBER": "source_incident_id",
        "CASE_NUMBER": "source_incident_id",
        "INCIDENT_ID": "source_incident_id",
        "ACTIVITY_DATE": "incident_date",
        "INCIDENT_DATE": "incident_date",
        "DATE": "incident_date",
        "ACTIVITY_TIME": "incident_time",
        "INCIDENT_TIME": "incident_time",
        "TIME": "incident_time",
        "LATITUDE": "latitude",
        "LAT": "latitude",
        "LONGITUDE": "longitude",
        "LON": "longitude",
        "LONG": "longitude",
        "INCIDENT_TYPE": "incident_type",
        "TYPE": "incident_type",
        "ACTIVITY_TYPE": "incident_type",
        "FATALITIES": "fatalities",
        "DEATHS": "fatalities",
        "INJURIES": "injuries",
        "INJURED": "injuries",
        "MISSING": "missing_persons",
        "VESSEL_NAME": "vessel_name",
        "VESSEL_TYPE": "vessel_type",
        "IMO_NUMBER": "imo_number",
        "FLAG": "flag_state",
        "FLAG_STATE": "flag_state",
        "DAMAGE_USD": "estimated_damage_usd",
        "DAMAGE": "estimated_damage_usd",
        "PROPERTY_DAMAGE": "estimated_damage_usd",
    }

    # Header columns that carry the case number and the incident date.
    ID_COLUMNS = frozenset(
        k for k, v in FIELD_MAPPINGS.items() if v == "source_incident_id"
    )
    DATE_COLUMNS = frozenset(
        k for k, v in FIELD_MAPPINGS.items() if v == "incident_date"
    )
    DELIMITERS = (",", "\t")

    @classmethod
    def read_header(
        cls, path: Path, delimiter: Optional[str] = None
    ) -> Tuple[Optional[str], List[str]]:
        """Return the delimiter and heading cells that give a known ID and date.

        The whole first CSV record is parsed for each candidate delimiter
        (comma and tab, or only ``delimiter`` when the caller names one), so a
        quoted newline inside a heading (RFC 4180) is read as part of that
        heading, and a comma inside a TSV data value cannot change the choice.
        Returns (None, []) when no candidate yields both a case-number and an
        incident-date column. Raises ValueError when both comma and tab do:
        the header is ambiguous and the caller must name the delimiter.
        """
        if delimiter is not None and delimiter not in cls.DELIMITERS:
            raise ValueError(f"delimiter must be comma or tab, not {delimiter!r}")
        found: List[Tuple[str, List[str]]] = []
        for candidate in (delimiter,) if delimiter else cls.DELIMITERS:
            with open(path, "r", encoding="utf-8-sig", newline="") as f:
                try:
                    cells = next(csv.reader(f, delimiter=candidate, strict=True), [])
                except csv.Error:
                    continue
            columns = {c.upper().strip() for c in cells}
            if columns & cls.ID_COLUMNS and columns & cls.DATE_COLUMNS:
                found.append((candidate, cells))
        if len(found) > 1:
            raise ValueError(
                "ambiguous header: both comma and tab give a case-number and an "
                "incident-date column; name the delimiter"
            )
        return found[0] if found else (None, [])

    @classmethod
    def repeated_headings(cls, cells: List[str]) -> List[str]:
        """Mapped headings that occur more than once (case and spaces ignored).

        A row becomes a dictionary keyed by heading, so a repeated case-number
        or date heading would let one value silently replace another. Such a
        header must be refused.
        """
        names = [c.upper().strip() for c in cells]
        return sorted(
            {n for n in names if n in cls.FIELD_MAPPINGS and names.count(n) > 1}
        )

    @classmethod
    def iter_rows(
        cls, path: Path, delimiter: str
    ) -> Generator[Dict[str, str], None, None]:
        """Yield each data record as {UPPER HEADING: value}, strictly parsed.

        Raises ValueError for a repeated mapped heading, malformed quoting (for
        example an unclosed quote that would swallow the next incident) or a
        record whose field count differs from the header's (which would shift
        values under the wrong heading). Blank lines are skipped; a properly
        quoted multi-line value is one field.
        """
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(
                cls._refuse_bare_quotes(f, delimiter), delimiter=delimiter, strict=True
            )
            try:
                header = next(reader, [])
                repeated = cls.repeated_headings(header)
                if repeated:
                    raise ValueError(
                        f"heading(s) {', '.join(repeated)} appear more than once"
                    )
                keys = [c.upper().strip() for c in header]
                for record in reader:
                    if not record:
                        continue
                    if len(record) != len(keys):
                        raise ValueError(
                            f"record ending on line {reader.line_num} has "
                            f"{len(record)} fields, header has {len(keys)}"
                        )
                    yield dict(zip(keys, record))
            except csv.Error as exc:
                raise ValueError(
                    f"malformed CSV near line {reader.line_num}: {exc}"
                ) from None

    @staticmethod
    def _refuse_bare_quotes(lines, delimiter: str) -> Generator[str, None, None]:
        """Pass lines through, raising ValueError at a quote in an unquoted field.

        RFC 4180 section 2 item 5: a field that does not start with a quote may
        not contain one. Python's csv reader keeps such a quote as data even in
        strict mode, so ``MC1001",2015-03-04`` would store the ID ``MC1001"``.
        Quoted fields (doubled quotes, quoted newlines) are untouched; what may
        follow a closing quote is left to the strict reader.
        """
        quoted = False  # inside a quoted field, carried across lines
        for number, line in enumerate(lines, start=1):
            if not quoted and '"' not in line:
                yield line
                continue
            start = True  # at the first character of a field
            unquoted = False  # inside a field that did not start with a quote
            for ch in line:
                if quoted:
                    if ch == '"':
                        quoted = False  # closing, or first of a doubled quote
                    continue
                if ch == '"':
                    if unquoted:
                        raise ValueError(
                            f"bare quote inside an unquoted field on line {number}"
                        )
                    quoted = True  # opening quote, or second of a doubled quote
                    start = False
                elif ch == delimiter or ch in "\r\n":
                    start, unquoted = True, False
                elif start:
                    start, unquoted = False, True
            yield line

    def __init__(
        self,
        source_path: Path,
        session: Session,
        batch_size: int = 100,
        file_format: str = "csv",
        delimiter: Optional[str] = None,
    ):
        """
        Initialize MISLE importer.

        Args:
            source_path: Path to MISLE data file
            session: Database session
            batch_size: Records per batch
            file_format: Format of source file ('csv', 'access', 'excel')
            delimiter: comma or tab character; needed for an ambiguous header
        """
        super().__init__(source_path, session, batch_size)

        self.file_format = file_format
        self.delimiter = delimiter
        self.cleaner = DataCleaner()
        self.normalizer = DataNormalizer()

        # Cache for lookups
        self._location_cache = {}
        self._vessel_cache = {}
        self._company_cache = {}

    def read_source(self) -> Generator[Dict[str, Any], None, None]:
        """
        Read records from MISLE CSV file.

        Yields:
            Raw record dictionaries
        """
        if self.file_format == "csv":
            yield from self._read_csv()
        else:
            raise NotImplementedError(f"Format '{self.file_format}' not yet supported")

    def _read_csv(self) -> Generator[Dict[str, Any], None, None]:
        """Read CSV file (strict parsing; see ``iter_rows``)."""
        try:
            # Choose the delimiter from the header's ID and date columns;
            # fall back to the old sample rule for an unrecognised header.
            delimiter, _ = self.read_header(self.source_path, self.delimiter)
            if delimiter is None:
                delimiter = self.delimiter
            if delimiter is None:
                with open(self.source_path, "r", encoding="utf-8-sig") as f:
                    sample = f.read(4096)
                delimiter = "," if "," in sample else "\t"
            yield from self.iter_rows(self.source_path, delimiter)
        except Exception as e:
            logger.error(f"Error reading CSV: {e}")
            raise

    def parse_record(self, raw_record: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Parse raw MISLE record into standardized format.

        Args:
            raw_record: Raw record from MISLE file

        Returns:
            Parsed record dictionary, or None for the deliberate skips (no
            case number, no date, unparseable date)

        Raises:
            ValueError: two aliases of one field carry different values.
            Any unexpected error (for example from the cleaner) propagates:
            it is not a deliberate skip and must not be counted as one.
        """
        parsed = {}
        sources: Dict[str, str] = {}

        # Map fields using field mappings; aliases of one field must agree.
        # A case number has one rule throughout: surrounding spaces are not
        # part of it, so it is stripped before matching, dedup and storage.
        for misle_field, our_field in self.FIELD_MAPPINGS.items():
            if misle_field in raw_record:
                value = raw_record[misle_field]
                if our_field == "source_incident_id" and isinstance(value, str):
                    value = value.strip()
                if value and str(value).strip():  # Not empty
                    if (
                        our_field in parsed
                        and str(parsed[our_field]).strip() != str(value).strip()
                    ):
                        raise ValueError(
                            f"conflicting values for {our_field}: "
                            f"{sources[our_field]}={parsed[our_field]!r}, "
                            f"{misle_field}={value!r}"
                        )
                    parsed.setdefault(our_field, value)
                    sources.setdefault(our_field, misle_field)

        # Ensure we have minimum required fields
        if "source_incident_id" not in parsed:
            logger.warning("Record missing incident ID, skipping")
            return None

        if "incident_date" not in parsed:
            logger.warning(
                f"Record {parsed.get('source_incident_id')} missing date, skipping"
            )
            return None

        # Add source agency
        parsed["source_agency"] = "USCG"

        # Clean the data
        parsed = self.cleaner.process(parsed)

        # Normalize the data
        parsed = self.normalizer.process(parsed)

        # incident_date is NOT NULL: a date the cleaner cannot parse would
        # fail the whole batch at commit, so skip the record here instead.
        if not parsed.get("incident_date"):
            logger.warning(
                f"Record {parsed.get('source_incident_id')} has an "
                "unparseable date, skipping"
            )
            return None

        return parsed

    def map_to_model(self, parsed_record: Dict[str, Any]) -> Optional[Incident]:
        """
        Map parsed record to Incident model.

        Args:
            parsed_record: Cleaned and normalized record

        Returns:
            Incident model instance or None
        """
        try:
            # Get or create related entities
            location_id = self._get_or_create_location(parsed_record)
            vessel_id = self._get_or_create_vessel(parsed_record)
            company_id = (
                None  # Company data usually not in MISLE, set later if available
            )

            # Create incident
            incident = Incident(
                source_agency=parsed_record.get("source_agency", "USCG"),
                source_incident_id=parsed_record["source_incident_id"],
                incident_date=parsed_record["incident_date"],
                incident_time=parsed_record.get("incident_time"),
                incident_type=parsed_record.get("incident_type", "other"),
                severity_level=parsed_record.get("severity_level", 2),
                status=parsed_record.get("status", "reported"),
                title=parsed_record.get("title"),
                description=parsed_record.get("description"),
                vessel_id=vessel_id,
                company_id=company_id,
                location_id=location_id,
                fatalities=parsed_record.get("fatalities", 0),
                injuries=parsed_record.get("injuries", 0),
                missing_persons=parsed_record.get("missing_persons", 0),
                estimated_damage_usd=parsed_record.get("estimated_damage_usd"),
                data_quality_score=Decimal("0.75"),  # MISLE data is reasonably reliable
            )

            return incident

        except Exception as e:
            logger.error(f"Error mapping to model: {e}")
            return None

    def _get_or_create_location(self, record: Dict[str, Any]) -> Optional[int]:
        """Get or create location entity."""
        lat = record.get("latitude")
        lon = record.get("longitude")

        if not lat or not lon:
            return None

        # Check cache
        cache_key = f"{lat},{lon}"
        if cache_key in self._location_cache:
            return self._location_cache[cache_key]

        # Check database
        existing = (
            self.session.query(Location)
            .filter(Location.latitude == lat, Location.longitude == lon)
            .first()
        )

        if existing:
            self._location_cache[cache_key] = existing.location_id
            return existing.location_id

        # Create new
        location = Location(
            latitude=lat,
            longitude=lon,
            location_name=record.get("location_description"),
            country_code=record.get("country_code", "USA"),
        )
        self.session.add(location)
        self.session.flush()

        self._location_cache[cache_key] = location.location_id
        return location.location_id

    def _get_or_create_vessel(self, record: Dict[str, Any]) -> Optional[int]:
        """Get or create vessel entity."""
        vessel_name = record.get("vessel_name")
        imo_number = record.get("imo_number")

        if not vessel_name and not imo_number:
            return None

        # Check cache by IMO
        if imo_number and imo_number in self._vessel_cache:
            return self._vessel_cache[imo_number]

        # Check database
        if imo_number:
            existing = (
                self.session.query(Vessel)
                .filter(Vessel.imo_number == imo_number)
                .first()
            )

            if existing:
                self._vessel_cache[imo_number] = existing.vessel_id
                return existing.vessel_id

        # Create new
        vessel = Vessel(
            vessel_name=vessel_name or f"Unknown ({imo_number})",
            vessel_type=record.get("vessel_type", "other"),
            imo_number=imo_number,
            flag_state=record.get("flag_state"),
        )
        self.session.add(vessel)
        self.session.flush()

        if imo_number:
            self._vessel_cache[imo_number] = vessel.vessel_id

        return vessel.vessel_id

    # is_duplicate comes from BaseImporter: it also rejects a case number
    # repeated within one file, which the database cannot see before commit.

    def is_duplicate_parsed(self, parsed_record: Dict[str, Any]) -> bool:
        """Reject a repeated case number before map_to_model creates a vessel.

        The key is the one ``map_to_model`` gives the incident: source agency
        (default USCG) and case number, checked against this run and the
        database.
        """
        incident_id = parsed_record.get("source_incident_id")
        if not incident_id:
            return False
        agency = parsed_record.get("source_agency", "USCG")
        if (str(agency), str(incident_id)) in self._seen_keys:
            return True
        existing = (
            self.session.query(Incident.source_incident_id)
            .filter(
                Incident.source_agency == agency,
                Incident.source_incident_id == incident_id,
            )
            .first()
        )
        return existing is not None

    def preview_data(self, num_records: int = 5) -> List[Dict[str, Any]]:
        """
        Preview first N records without importing.

        Args:
            num_records: Number of records to preview

        Returns:
            List of parsed records
        """
        logger.info(f"Previewing first {num_records} records...")

        previews = []
        count = 0

        for raw_record in self.read_source():
            parsed = self.parse_record(raw_record)
            if parsed:
                previews.append(parsed)
                count += 1

            if count >= num_records:
                break

        logger.info(f"Preview complete: {len(previews)} records")
        return previews
