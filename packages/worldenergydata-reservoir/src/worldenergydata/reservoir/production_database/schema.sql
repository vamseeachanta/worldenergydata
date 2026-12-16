-- Schema version is an application convention, not an engineering constant.
CREATE TABLE evidence (
    evidence_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    version TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    retrieved_at TEXT NOT NULL,
    locator TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('synthetic', 'unverified', 'reported'))
);
CREATE TABLE entities (
    entity_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('field', 'facility', 'basin', 'play')),
    evidence_id TEXT NOT NULL REFERENCES evidence(evidence_id)
);
CREATE TABLE field_mappings (
    regulator TEXT NOT NULL,
    native_id TEXT NOT NULL,
    entity_id TEXT NOT NULL REFERENCES entities(entity_id),
    evidence_id TEXT NOT NULL REFERENCES evidence(evidence_id),
    PRIMARY KEY (regulator, native_id)
);
CREATE TABLE facility_links (
    field_id TEXT NOT NULL REFERENCES entities(entity_id),
    facility_id TEXT NOT NULL REFERENCES entities(entity_id),
    evidence_id TEXT NOT NULL REFERENCES evidence(evidence_id),
    PRIMARY KEY (field_id, facility_id)
);
PRAGMA user_version = 1;
