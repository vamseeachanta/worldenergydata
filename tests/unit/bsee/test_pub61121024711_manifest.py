"""Pin the BSEE well-sample delivery manifest PUB61121024711 (refs #1089).

The archive (24 GB) stays in external storage; only its manifest is in Git.
The curation review of 18 December 2026 lists the manifest as untested. These
checks keep the manifest internally sound and agreeing with the two catalog
entries that restate its figures (source registry and curation catalog).
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
MANIFEST = ROOT / "data" / "modules" / "bsee" / "pub61121024711-manifest.yml"
REGISTRY = ROOT / "data" / "catalog" / "source-registry.yml"
CURATION = ROOT / "data" / "catalog" / "curation.yml"
DATASET_ID = "bsee_pub61121024711_well_samples"


@pytest.fixture(scope="module")
def manifest() -> dict:
    return yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))


def _registry_entry() -> dict:
    registry = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))
    found = []

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key == DATASET_ID:
                    found.append(value)
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(registry)
    assert len(found) == 1, f"{DATASET_ID} must appear once in the registry"
    return found[0]


def _curation_entry() -> dict:
    found = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("path") == MANIFEST.relative_to(ROOT).as_posix():
                found.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(yaml.safe_load(CURATION.read_text(encoding="utf-8")))
    assert len(found) == 1, "the manifest must appear once in curation.yml"
    return found[0]


def test_identity_source_and_licence(manifest):
    assert manifest["dataset_id"] == DATASET_ID
    assert manifest["request_id"] == "PUB61121024711"
    assert manifest["source_portal"].startswith("https://www.data.bsee.gov/")
    assert manifest["license"] == "US Government Public Domain"


def test_dates_are_ordered(manifest):
    submitted = date.fromisoformat(manifest["request_submitted_date"])
    retrieved = date.fromisoformat(manifest["retrieved_date"])
    assert submitted <= retrieved <= date(2026, 12, 31)


def test_archive_record_is_complete_and_consistent(manifest):
    archive = manifest["archive"]
    assert re.fullmatch(r"[0-9a-f]{64}", archive["sha256"])
    assert archive["filename"] == f"{manifest['request_id']}.zip"
    assert archive["member_count"] > 0
    assert 0 < archive["size_bytes"] <= archive["unpacked_size_bytes"]
    prefix = archive["top_level_prefix"]
    assert prefix.endswith("/")
    assert archive["index_files"]
    assert all(path.startswith(prefix) for path in archive["index_files"])


def test_archive_is_not_committed(manifest):
    assert manifest["storage"]["committed_to_git"] is False
    assert not (MANIFEST.parent / manifest["archive"]["filename"]).exists()


def test_registry_restates_the_manifest(manifest):
    entry = _registry_entry()
    notes = entry["notes"]
    archive = manifest["archive"]
    assert entry["source_url"] == manifest["source_portal"]
    assert archive["sha256"] in notes
    assert f"{archive['size_bytes']:,}" in notes
    assert f"{archive['member_count']} zip members" in notes
    assert f"retrieved {manifest['retrieved_date']}" in notes
    assert manifest["custom_set_name"] in notes


def test_curation_catalog_restates_the_manifest(manifest):
    entry = _curation_entry()
    wells = int(re.search(r"(\d+) wells", manifest["scope"]["selection"]).group(1))
    assert entry["row_count"] == wells
    assert entry["source"] == manifest["source_portal"]
    assert str(entry["last_refreshed"]) == manifest["retrieved_date"]
    assert entry["availability"] == "external"


def test_curation_review_matches_retrieval_date(manifest):
    review = ROOT / "docs/data-quality/curation-review-2026-12-18.md"
    (row,) = (
        line
        for line in review.read_text(encoding="utf-8").splitlines()
        if f"`{manifest['request_id'].lower()}`" in line
    )
    retrieved = date.fromisoformat(manifest["retrieved_date"])
    assert row.split("|")[3].strip() == retrieved.strftime("%d %b %Y")
