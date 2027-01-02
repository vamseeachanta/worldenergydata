"""
Base Data Importer

Abstract base class for bulk data importers.
"""

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional, Set, Tuple

from sqlalchemy.orm import Session

from worldenergydata.common import get_logger
from worldenergydata.marine_safety.database.models import Incident

logger = get_logger(__name__)


class BatchCommitError(RuntimeError):
    """A batch of records failed to commit and was rolled back (#2445).

    ``stats`` holds the importer statistics at the time of the failure, so the
    caller can see how many records earlier batches committed.
    """

    def __init__(self, message: str, stats: Dict[str, int]):
        super().__init__(message)
        self.stats = dict(stats)


class BaseImporter(ABC):
    """
    Abstract base class for data importers.

    All importers should inherit from this class and implement:
    - read_source()
    - parse_record()
    - map_to_model()
    """

    def __init__(self, source_path: Path, session: Session, batch_size: int = 100):
        """
        Initialize the importer.

        Args:
            source_path: Path to data source file
            session: SQLAlchemy session for database operations
            batch_size: Number of records to process in each batch
        """
        self.source_path = source_path
        self.session = session
        self.batch_size = batch_size

        self.stats = {
            "total_records": 0,
            "imported": 0,
            "skipped": 0,
            "errors": 0,
            "duplicates": 0,
            "failed_batches": 0,
        }
        # (source_agency, source_incident_id) of records already accepted in
        # this run; the database cannot see them until their batch commits.
        self._seen_keys: Set[Tuple[str, str]] = set()

        logger.info(f"Initialized {self.__class__.__name__}")
        logger.info(f"Source: {source_path}")
        logger.info(f"Batch size: {batch_size}")

    @abstractmethod
    def read_source(self) -> Generator[Dict[str, Any], None, None]:
        """
        Read records from source file.

        Yields:
            Raw record dictionaries

        Raises:
            NotImplementedError: Must be implemented by subclass
        """
        raise NotImplementedError("Subclasses must implement read_source()")

    @abstractmethod
    def parse_record(self, raw_record: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Parse raw record into standardized format.

        Args:
            raw_record: Raw record from source

        Returns:
            Parsed record dictionary or None if invalid

        Raises:
            NotImplementedError: Must be implemented by subclass
        """
        raise NotImplementedError("Subclasses must implement parse_record()")

    @abstractmethod
    def map_to_model(self, parsed_record: Dict[str, Any]) -> Optional[Any]:
        """
        Map parsed record to database model.

        Args:
            parsed_record: Parsed record dictionary

        Returns:
            Database model instance or None if mapping fails

        Raises:
            NotImplementedError: Must be implemented by subclass
        """
        raise NotImplementedError("Subclasses must implement map_to_model()")

    def import_data(
        self, limit: Optional[int] = None, skip_duplicates: bool = True
    ) -> Dict[str, int]:
        """
        Import data from source to database.

        Args:
            limit: Maximum number of records to import (None for all)
            skip_duplicates: Whether to skip duplicate records

        Returns:
            Statistics dictionary
        """
        logger.info(f"Starting import from {self.source_path}")

        self.stats = dict.fromkeys(self.stats, 0)
        batch = []
        records_processed = 0

        try:
            for raw_record in self.read_source():
                self.stats["total_records"] += 1
                records_processed += 1

                # Parse record
                parsed = self.parse_record(raw_record)
                if not parsed:
                    self.stats["skipped"] += 1
                    continue

                # A repeat must be caught before mapping: map_to_model may
                # create related rows (vessels, locations) for it.
                if skip_duplicates and self.is_duplicate_parsed(parsed):
                    self.stats["duplicates"] += 1
                    continue

                # Map to model
                model_instance = self.map_to_model(parsed)
                if not model_instance:
                    self.stats["errors"] += 1
                    continue

                # Only check again if mapping supplied or changed the key.
                key = self._record_key(model_instance)
                parsed_key = (
                    parsed.get("source_agency"),
                    parsed.get("source_incident_id"),
                )
                if (
                    skip_duplicates
                    and key != parsed_key
                    and self.is_duplicate(model_instance)
                ):
                    self.stats["duplicates"] += 1
                    continue

                # Add to batch
                if key is not None:
                    self._seen_keys.add(key)
                batch.append(model_instance)

                # Commit batch when full
                if len(batch) >= self.batch_size:
                    self._commit_batch(batch)
                    batch = []

                # Check limit
                if limit and records_processed >= limit:
                    logger.info(f"Reached limit of {limit} records")
                    break

                # Progress logging
                if self.stats["total_records"] % 1000 == 0:
                    logger.info(f"Processed {self.stats['total_records']} records...")

            # Commit remaining records
            if batch:
                self._commit_batch(batch)

        except Exception as e:
            logger.error(f"Import failed: {e}")
            self.session.rollback()
            # Flushed related rows may have been rolled back with the batch.
            for name in ("_location_cache", "_vessel_cache", "_company_cache"):
                cache = getattr(self, name, None)
                if cache is not None:
                    cache.clear()
            raise
        finally:
            self._seen_keys.clear()

        logger.info(f"Import complete: {self.stats}")
        return self.stats

    def _commit_batch(self, batch: List[Any]):
        """
        Commit a batch of records to database.

        A failed commit is rolled back, counted in ``errors`` and
        ``failed_batches``, and raised as ``BatchCommitError``: the caller must
        not read a partial import as a complete one (#2445).

        Args:
            batch: List of model instances

        Raises:
            BatchCommitError: the commit failed and the batch was rolled back
        """
        try:
            self.session.add_all(batch)
            self.session.commit()
        except Exception as e:
            logger.error(f"Batch commit failed: {e}")
            self.session.rollback()
            self.stats["errors"] += len(batch)
            self.stats["failed_batches"] += 1
            raise BatchCommitError(
                f"{self.__class__.__name__}: a batch of {len(batch)} records "
                f"failed to commit and was rolled back: {e}",
                self.stats,
            ) from e
        self.stats["imported"] += len(batch)
        logger.debug(f"Committed batch of {len(batch)} records")

    @staticmethod
    def _record_key(model_instance: Any) -> Optional[Tuple[str, str]]:
        """Return ``(source_agency, source_incident_id)``, or None if either is absent."""
        agency = getattr(model_instance, "source_agency", None)
        incident_id = getattr(model_instance, "source_incident_id", None)
        if not agency or not incident_id:
            return None
        return (str(agency), str(incident_id))

    def is_duplicate(self, model_instance: Any) -> bool:
        """
        Check if the record was already accepted in this run or stored before.

        The key is ``source_agency`` plus ``source_incident_id``, the unique
        constraint ``uq_source_incident`` on ``Incident``. A record without
        both fields cannot be checked and is not reported as a duplicate.
        Subclasses may override this with a source-specific rule.

        Args:
            model_instance: Model instance to check

        Returns:
            True if duplicate, False otherwise
        """
        key = self._record_key(model_instance)
        if key is None:
            return False
        if key in self._seen_keys:
            return True
        model = type(model_instance)
        query = getattr(self.session, "query", None)
        if query is None or not hasattr(model, "source_agency"):
            return False
        existing = (
            query(model)
            .filter(
                model.source_agency == model_instance.source_agency,
                model.source_incident_id == model_instance.source_incident_id,
            )
            .first()
        )
        return existing is not None

    def is_duplicate_parsed(self, parsed_record: Dict[str, Any]) -> bool:
        """Check the incident key before mapping can create related rows."""
        agency = parsed_record.get("source_agency")
        incident_id = parsed_record.get("source_incident_id")
        if not agency or not incident_id:
            return False
        return self.is_duplicate(
            Incident(source_agency=agency, source_incident_id=incident_id)
        )

    def get_stats(self) -> Dict[str, int]:
        """
        Get import statistics.

        Returns:
            Dictionary of statistics
        """
        return self.stats.copy()

    def validate_source(self) -> bool:
        """
        Validate that source file exists and is readable.

        Returns:
            True if valid, False otherwise
        """
        if not self.source_path.exists():
            logger.error(f"Source file not found: {self.source_path}")
            return False

        if not self.source_path.is_file():
            logger.error(f"Source path is not a file: {self.source_path}")
            return False

        return True
