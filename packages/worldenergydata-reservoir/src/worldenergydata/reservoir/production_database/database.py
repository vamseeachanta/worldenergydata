"""Transactional SQLite catalog with explicit source-scoped field mappings."""

import hashlib
import json
import sqlite3
from dataclasses import asdict
from pathlib import Path

from .models import REGULATORS, Entity, Evidence, text_value


class ProductionDatabase:
    """Open an explicit database path; use a context manager to close it.

    Duplicate catalog identities are rejected rather than silently reassigned.
    Source evidence is immutable and content-addressed. No network is accessed.
    """

    def __init__(self, path):
        self._connection = sqlite3.connect(path)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        try:
            version = self._connection.execute("PRAGMA user_version").fetchone()[0]
            tables = self._connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
            if version == 0 and not tables:
                self._connection.executescript(
                    Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
                )
            elif version != 1 or {row[0] for row in tables} != {
                "evidence", "entities", "field_mappings", "facility_links"
            }:
                raise ValueError("unsupported production database schema")
        except Exception:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        self._connection.close()

    def add_evidence(self, evidence: Evidence) -> str:
        payload = asdict(evidence)
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        evidence_id = hashlib.sha256(encoded).hexdigest()
        with self._connection:
            self._connection.execute(
                "INSERT OR IGNORE INTO evidence VALUES (?, ?, ?, ?, ?, ?, ?)",
                (evidence_id, *payload.values()),
            )
        return evidence_id

    def evidence(self, evidence_id: str) -> dict:
        rows = self._rows(
            "SELECT * FROM evidence WHERE evidence_id = ?", (evidence_id,)
        )
        if not rows:
            raise ValueError("unknown evidence_id")
        return rows[0]

    def add_entity(self, entity: Entity, evidence_id: str) -> None:
        with self._connection:
            self._connection.execute(
                "INSERT INTO entities VALUES (?, ?, ?, ?)",
                (entity.entity_id, entity.name, entity.kind, evidence_id),
            )

    def entities(self) -> list[dict]:
        return self._rows("SELECT * FROM entities ORDER BY entity_id")

    def _kind(self, entity_id: str) -> str:
        rows = self._rows("SELECT kind FROM entities WHERE entity_id = ?", (entity_id,))
        if not rows:
            raise ValueError("unknown entity_id")
        return rows[0]["kind"]

    def _source_evidence(self, regulator: str, evidence_id: str) -> dict:
        if regulator not in REGULATORS:
            raise ValueError("unknown regulator")
        record = self.evidence(evidence_id)
        if record["source_id"] != REGULATORS[regulator][0]:
            raise ValueError("evidence source does not match regulator")
        return record

    def map_field(self, regulator, native_id, entity_id, evidence_id) -> None:
        """Map a source ID to an explicit entity; leading zeros are preserved."""
        self._source_evidence(regulator, evidence_id)
        text_value(native_id, "native_id")
        if self._kind(entity_id) == "facility":
            raise ValueError("production mapping cannot target a facility")
        with self._connection:
            self._connection.execute(
                "INSERT INTO field_mappings VALUES (?, ?, ?, ?)",
                (regulator, native_id, entity_id, evidence_id),
            )

    def resolve_field(self, regulator, native_id) -> str:
        rows = self._rows(
            "SELECT entity_id FROM field_mappings WHERE regulator = ? AND native_id = ?",
            (regulator, native_id),
        )
        if not rows:
            raise ValueError("unmapped source field")
        return rows[0]["entity_id"]

    def link_facility(self, field_id, facility_id, evidence_id) -> None:
        if self._kind(field_id) != "field" or self._kind(facility_id) != "facility":
            raise ValueError("facility link requires a field and a facility")
        with self._connection:
            self._connection.execute(
                "INSERT INTO facility_links VALUES (?, ?, ?)",
                (field_id, facility_id, evidence_id),
            )

    def facilities(self, field_id) -> list[dict]:
        return self._rows(
            "SELECT e.*, l.evidence_id AS link_evidence_id FROM entities e "
            "JOIN facility_links l ON e.entity_id = l.facility_id "
            "WHERE l.field_id = ? ORDER BY e.entity_id", (field_id,)
        )

    def _rows(self, query, parameters=()) -> list[dict]:
        return [dict(row) for row in self._connection.execute(query, parameters)]
