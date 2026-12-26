"""Every in-repository file the cost-map manifest pins must match its digest.

Refs #1038. The full regenerate check in test_big_foot_cost_outputs.py needs
the private FDAS V30 workbooks and is skipped in CI, so a code change to
evidence_pack.py (#2231) left a stale digest in the manifest unnoticed. This
check needs only the public files: each pinned path present in the checkout
must hash to the recorded SHA-256 of its raw bytes, as
evidence_pack.digest computes it. Paths held outside the repository are
skipped.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
MANIFEST = ROOT / "data/modules/cost/curated/cost_map_contract_manifest.v1.json"

# The manifest and the outputs it pins are kept in a private repository.
pytestmark = pytest.mark.skipif(
    not MANIFEST.is_file(), reason="cost-map manifest is kept in a private repository"
)


def _pins(node, found):
    if isinstance(node, dict):
        if isinstance(node.get("path"), str) and isinstance(node.get("sha256"), str):
            found.append((node["path"], node["sha256"]))
        for value in node.values():
            _pins(value, found)
    elif isinstance(node, list):
        for value in node:
            _pins(value, found)
    return found


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_in_repo_pins_match_current_files():
    pins = _pins(json.loads(MANIFEST.read_text(encoding="utf-8")), [])
    present = [(path, sha) for path, sha in pins if (ROOT / path).is_file()]
    # Inputs, producer code and the two published outputs are in the checkout.
    assert len(present) >= 18
    stale = [path for path, sha in present if _digest(ROOT / path) != sha]
    assert stale == [], (
        "Manifest digests are stale; rebuild with "
        "scripts/cost/build_big_foot_cost_map.py: " + ", ".join(stale)
    )


def test_builder_digest_matches_producer_record():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    producer = manifest["producer"]
    assert _digest(ROOT / producer["builder_path"]) == producer["builder_sha256"]
