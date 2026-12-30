"""Loader for curated LNG terminal seed data from CSV/Parquet files.

This module provides functionality to load terminal data from curated seed
datasets and convert them into validated LNGTerminal model instances.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from pydantic import InstanceOf, ValidationError, validate_call

from ..constants import (
    SourceReliability,
    TerminalFunction,
    TerminalStatus,
    TerminalType,
)
from ..cost_comparison import PLANT_ALIASES
from ..models.data_quality import SourceCitation
from ..models.design import MarineInfrastructure, StorageSpec
from ..models.terminal import LNGTerminal
from ..processors.normalizer import Normalizer

logger = logging.getLogger(__name__)

# Seed rows record whether their source states the figures (#2345).
VERIFICATION_STATUSES = frozenset({"verified", "unverified"})


class TerminalLoader:
    """Loads LNG terminal data from CSV or Parquet files.

    This loader reads curated seed datasets and converts them into validated
    LNGTerminal model instances with proper type conversion and validation.

    Attributes:
        file_path: Path to the data file (CSV or Parquet).
        source_name: Name of the data source for citation tracking.
        include_unverified: Whether seed rows marked ``unverified`` load.
    """

    def __init__(
        self,
        file_path: str | Path,
        source_name: str = "curated_seed_dataset",
        include_unverified: bool = False,
    ) -> None:
        """Initialize the terminal loader.

        Args:
            file_path: Path to CSV or Parquet file containing terminal data.
            source_name: Source name for citation tracking.
            include_unverified: Load rows whose ``verification_status`` is
                ``unverified`` (no checkable source, #2345). Only the Python
                values True and False are accepted. Default False: such rows
                are skipped and their IDs logged.

        Raises:
            TypeError: If *include_unverified* is not True or False.
        """
        if type(include_unverified) is not bool:
            raise TypeError(
                "include_unverified must be True or False, "
                f"got {include_unverified!r}"
            )
        self.include_unverified = include_unverified
        self.file_path = Path(file_path)
        self.source_name = source_name
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")

        if not self.file_path.exists():
            raise FileNotFoundError(f"Data file not found: {self.file_path}")

    def load(self) -> list[LNGTerminal]:
        """Load terminal data from file and convert to LNGTerminal instances.

        Returns:
            List of validated LNGTerminal model instances.

        Raises:
            FileNotFoundError: If the data file does not exist.
            ValueError: If the format is unsupported or an alias or target ID repeats.
        """
        self.logger.info("Loading terminal data from %s", self.file_path)

        # Load data based on file extension
        if self.file_path.suffix == ".csv":
            df = pd.read_csv(self.file_path)
        elif self.file_path.suffix in (".parquet", ".pq"):
            df = pd.read_parquet(self.file_path)
        else:
            raise ValueError(
                f"Unsupported file format: {self.file_path.suffix}. "
                "Supported formats: .csv, .parquet, .pq"
            )

        self.logger.info("Loaded %d records from %s", len(df), self.file_path)

        # Convert DataFrame rows to LNGTerminal instances
        terminals = []
        failed_count = 0
        skipped: list[str] = []

        for idx, row in df.iterrows():
            try:
                if not self._keep_row(row):
                    skipped.append(str(row.get("terminal_id", idx)))
                    continue
                terminal = self._row_to_terminal(row)
                terminals.append(terminal)
            except (ValidationError, ValueError) as exc:
                failed_count += 1
                self.logger.warning(
                    "Failed to parse row %d (%s): %s",
                    idx,
                    row.get("terminal_name", "unknown"),
                    exc,
                )

        self.logger.info(
            "Successfully parsed %d / %d terminals (%d failed)",
            len(terminals),
            len(df),
            failed_count,
        )
        if skipped:
            self.logger.warning(
                "Skipped %d seed rows with no checkable source (unverified): %s",
                len(skipped),
                ", ".join(skipped),
            )

        return self._drop_alias_rows(terminals)

    def _keep_row(self, row: pd.Series) -> bool:
        """Whether *row* loads under its ``verification_status``.

        A file without the column loads every row. Otherwise the cell, read
        without case or surrounding spaces, must be ``verified`` or
        ``unverified``; ``unverified`` rows load only with
        ``include_unverified``.

        Raises:
            ValueError: If the cell is missing or holds other text.
        """
        if "verification_status" not in row.index:
            return True
        raw = row["verification_status"]
        status = raw.strip().lower() if isinstance(raw, str) else None
        if status not in VERIFICATION_STATUSES:
            raise ValueError(
                f"verification_status must be one of {sorted(VERIFICATION_STATUSES)}, "
                f"got {raw!r}"
            )
        return status == "verified" or self.include_unverified

    @validate_call(config={"strict": True})
    def _drop_alias_rows(
        self, terminals: list[InstanceOf[LNGTerminal]]
    ) -> list[LNGTerminal]:
        """Resolve plant aliases in a list of parsed LNGTerminal instances.

        PLANT_ALIASES maps a second seed ID to the cost-linked ID of the same
        plant (#2345). Loading both would count the plant's capacity twice,
        so the alias is dropped, but only once its target has parsed: a
        rejected target never takes a valid alias with it. IDs are compared
        after parsing, so surrounding whitespace cannot hide a pair.

        Carry over cited status when the target does not cite it, and
        cited capacity when the target has no value. Reject repeated alias
        or target IDs before merging so row order cannot select a capacity.
        """
        by_id = {}
        for terminal in terminals:
            tid = terminal.terminal_id
            if tid in by_id and (tid in PLANT_ALIASES or tid in PLANT_ALIASES.values()):
                raise ValueError(f"Duplicate terminal_id: {tid}")
            by_id[tid] = terminal
        repeats = {
            alias: target
            for alias, target in PLANT_ALIASES.items()
            if alias in by_id and target in by_id
        }
        if not repeats:
            return terminals
        merged = {
            target: self._carry_verified_fields(by_id[target], by_id[alias])
            for alias, target in repeats.items()
        }
        self.logger.warning(
            "Dropped %d seed rows that repeat another row's facility: %s",
            len(repeats),
            ", ".join(f"{a} (same as {t})" for a, t in repeats.items()),
        )
        return [
            merged.get(t.terminal_id, t)
            for t in terminals
            if t.terminal_id not in repeats
        ]

    @staticmethod
    def _carry_verified_fields(target: LNGTerminal, alias: LNGTerminal) -> LNGTerminal:
        """Copy only the alias fields and citations used by the target."""
        updates = {}
        citations = []
        for source in alias.sources:
            fields = []
            if "status" in source.fields_sourced and not any(
                "status" in s.fields_sourced for s in target.sources
            ):
                fields.append("status")
                updates["status"] = alias.status
            if (
                target.capacity_mtpa is None
                and alias.capacity_mtpa is not None
                and "capacity_mtpa" in source.fields_sourced
            ):
                fields.append("capacity_mtpa")
                updates["capacity_mtpa"] = alias.capacity_mtpa
            if fields:
                citations.append(source.model_copy(update={"fields_sourced": fields}))
        if not updates:
            return target
        updates["sources"] = [*target.sources, *citations]
        return target.model_copy(update=updates)

    def _row_to_terminal(self, row: pd.Series) -> LNGTerminal:
        """Convert a DataFrame row to an LNGTerminal instance.

        Args:
            row: Pandas Series containing terminal data.

        Returns:
            Validated LNGTerminal instance.

        Raises:
            ValidationError: If terminal data fails Pydantic validation.
            ValueError: If required fields are missing or invalid.
        """
        # Build source citation
        sourced_fields = self._identify_sourced_fields(row)
        access_date = date.today()
        if "verification_status" in row.index:
            # Seed rows carry field-level provenance (#2345): cite only the
            # fields the source states, with the date it was opened.
            verified = self._get_optional_str(row, "verified_fields") or ""
            sourced_fields = [f for f in verified.split(";") if f]
            if pd.isna(row.get("capacity_mtpa")):
                sourced_fields = [f for f in sourced_fields if f != "capacity_mtpa"]
            accessed = self._get_optional_str(row, "source_accessed_date")
            if accessed:
                access_date = date.fromisoformat(accessed)
        source_citation = SourceCitation(
            source_name=row.get("source", self.source_name),
            source_url=self._get_optional_str(row, "source_url"),
            access_date=access_date,
            fields_sourced=sourced_fields,
            reliability=self._parse_reliability(row.get("data_confidence", "medium")),
        )

        # Build marine infrastructure if water depth is provided
        marine_infra = None
        if pd.notna(row.get("water_depth_m")):
            marine_infra = MarineInfrastructure(
                water_depth_m=self._get_optional_float(row, "water_depth_m"),
                jetty_count=self._get_optional_int(row, "jetty_count"),
            )

        # Build storage spec if storage volume is provided
        storage = None
        if pd.notna(row.get("storage_m3")):
            storage = StorageSpec(
                tank_type="full_containment",  # Default assumption
                total_capacity_m3=self._get_optional_float(row, "storage_m3"),
            )

        # Create LNGTerminal instance
        terminal = LNGTerminal(
            terminal_id=self._get_optional_str(row, "terminal_id") or "",
            terminal_name=self._get_required_str(row, "terminal_name"),
            country=Normalizer.normalize_country(self._get_required_str(row, "country")),
            latitude=self._get_optional_float(row, "latitude"),
            longitude=self._get_optional_float(row, "longitude"),
            terminal_type=self._parse_terminal_type(
                self._get_required_str(row, "terminal_type")
            ),
            function=self._parse_function(self._get_required_str(row, "function")),
            status=self._parse_status(self._get_required_str(row, "status")),
            capacity_mtpa=self._get_optional_float(row, "capacity_mtpa"),
            year_commissioned=self._get_optional_int(row, "year_commissioned"),
            operator=self._get_optional_str(row, "operator"),
            owner=self._get_optional_str(row, "owner"),
            capex_usd_million=self._get_optional_float(row, "capex_usd_million"),
            marine_infrastructure=marine_infra,
            storage=storage,
            sources=[source_citation],
            last_updated=datetime.utcnow(),
        )

        return terminal

    def _identify_sourced_fields(self, row: pd.Series) -> list[str]:
        """Identify which fields have values in the row.

        Args:
            row: Pandas Series containing terminal data.

        Returns:
            List of field names that have non-null values.
        """
        sourced_fields = [
            "terminal_name",
            "country",
            "terminal_type",
            "function",
            "status",
        ]

        optional_fields = [
            "latitude",
            "longitude",
            "capacity_mtpa",
            "year_commissioned",
            "operator",
            "owner",
            "water_depth_m",
            "storage_m3",
            "jetty_count",
            "capex_usd_million",
        ]

        for field in optional_fields:
            if pd.notna(row.get(field)):
                sourced_fields.append(field)

        return sourced_fields

    @staticmethod
    def _get_required_str(row: pd.Series, key: str) -> str:
        """Extract a required string field from a row.

        Args:
            row: Pandas Series containing data.
            key: Field name to extract.

        Returns:
            String value.

        Raises:
            ValueError: If field is missing or null.
        """
        value = row.get(key)
        if pd.isna(value):
            raise ValueError(f"Required field '{key}' is missing or null")
        return str(value).strip()

    @staticmethod
    def _get_optional_str(row: pd.Series, key: str) -> str | None:
        """Extract an optional string field from a row.

        Args:
            row: Pandas Series containing data.
            key: Field name to extract.

        Returns:
            String value or None if field is missing/null.
        """
        value = row.get(key)
        if pd.isna(value):
            return None
        return str(value).strip()

    @staticmethod
    def _get_optional_float(row: pd.Series, key: str) -> float | None:
        """Extract an optional float field from a row.

        Args:
            row: Pandas Series containing data.
            key: Field name to extract.

        Returns:
            Float value or None if field is missing/null.
        """
        value = row.get(key)
        if pd.isna(value):
            return None
        return float(value)

    @staticmethod
    def _get_optional_int(row: pd.Series, key: str) -> int | None:
        """Extract an optional integer field from a row.

        Args:
            row: Pandas Series containing data.
            key: Field name to extract.

        Returns:
            Integer value or None if field is missing/null.
        """
        value = row.get(key)
        if pd.isna(value):
            return None
        return int(value)

    @staticmethod
    def _parse_terminal_type(value: str) -> TerminalType:
        """Parse terminal type string to enum.

        Args:
            value: Terminal type string.

        Returns:
            TerminalType enum value.

        Raises:
            ValueError: If value is not a valid terminal type.
        """
        try:
            return TerminalType(value.lower().strip())
        except ValueError:
            raise ValueError(
                f"Invalid terminal_type: '{value}'. "
                f"Must be one of: {[t.value for t in TerminalType]}"
            )

    @staticmethod
    def _parse_function(value: str) -> TerminalFunction:
        """Parse terminal function string to enum.

        Args:
            value: Terminal function string.

        Returns:
            TerminalFunction enum value.

        Raises:
            ValueError: If value is not a valid function.
        """
        try:
            return TerminalFunction(value.lower().strip())
        except ValueError:
            raise ValueError(
                f"Invalid function: '{value}'. "
                f"Must be one of: {[f.value for f in TerminalFunction]}"
            )

    @staticmethod
    def _parse_status(value: str) -> TerminalStatus:
        """Parse terminal status string to enum.

        Args:
            value: Terminal status string.

        Returns:
            TerminalStatus enum value.

        Raises:
            ValueError: If value is not a valid status.
        """
        try:
            return TerminalStatus(value.lower().strip())
        except ValueError:
            raise ValueError(
                f"Invalid status: '{value}'. "
                f"Must be one of: {[s.value for s in TerminalStatus]}"
            )

    @staticmethod
    def _parse_reliability(value: str) -> SourceReliability:
        """Parse data confidence string to source reliability enum.

        Args:
            value: Confidence string (high/medium/low).

        Returns:
            SourceReliability enum value.

        Raises:
            ValueError: If value is not a valid reliability level.
        """
        try:
            return SourceReliability(value.lower().strip())
        except ValueError:
            raise ValueError(
                f"Invalid data_confidence: '{value}'. "
                f"Must be one of: {[r.value for r in SourceReliability]}"
            )
