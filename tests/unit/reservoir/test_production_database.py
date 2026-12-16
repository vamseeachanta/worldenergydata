"""Production database contracts; all fixtures are explicitly synthetic."""

import hashlib

from worldenergydata.reservoir.production_database import (
    Entity,
    Evidence,
    ProductionDatabase,
)


def evidence(source_id="bsee-data-center"):
    return Evidence(
        source_id=source_id,
        version="synthetic-example-v1",
        sha256=hashlib.sha256(b"synthetic example input").hexdigest(),
        retrieved_at="2026-10-20T00:00:00+00:00",
        locator="synthetic:example",
        status="synthetic",
    )


def test_catalog_persists_explicit_mapping_and_facility_link(tmp_path):
    """Two distinct entities and one explicit link survive a database reopen."""
    path = tmp_path / "production.sqlite"
    with ProductionDatabase(path) as db:
        ref = db.add_evidence(evidence())
        db.add_entity(Entity("field-a", "Example field", "field"), ref)
        db.add_entity(Entity("facility-a", "Example facility", "facility"), ref)
        db.map_field("bsee", "001", "field-a", ref)
        db.link_facility("field-a", "facility-a", ref)
    with ProductionDatabase(path) as db:
        assert db.resolve_field("bsee", "001") == "field-a"
        assert db.entities()[0]["entity_id"] == "facility-a"
        assert db.facilities("field-a")[0]["entity_id"] == "facility-a"
        assert db.evidence(ref)["sha256"] == evidence().sha256
