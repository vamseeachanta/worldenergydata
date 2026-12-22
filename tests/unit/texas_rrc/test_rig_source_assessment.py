"""Contract for the Texas RRC rig and contractor source assessment (#127).

The packet records what the official layouts show; it never qualifies a
rig or contractor field without named native fields and evidence, and the
HTML page must match the JSON record.
"""

from __future__ import annotations

import copy
import html
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
FOLDER = ROOT / "docs" / "data-sources" / "onshore" / "texas-rrc"
RECORD = FOLDER / "rig-source-assessment.json"
PAGE = FOLDER / "rig-source-assessment.html"

DISPOSITIONS = {"unqualified", "qualified_for_contractor_only", "qualified"}
FIELD_STATUS = {"absent", "present_unverified", "present_verified"}
CATALOG = (
    ROOT
    / "packages/worldenergydata-texas_rrc/src/worldenergydata/texas_rrc/data"
    / "source_catalog.yml"
)


def check(record: dict) -> None:
    """Raise ValueError when the packet breaks the evidence contract."""
    sources = record.get("sources") or []
    if not 1 <= len(sources) <= 2:
        raise ValueError("assess one or two source families")
    for s in sources:
        doc = s["layout_document"]
        if not doc["url"].startswith("https://www.rrc.texas.gov/"):
            raise ValueError("layout must be an official RRC document")
        if not re.fullmatch(r"[0-9a-f]{64}", doc["sha256"]):
            raise ValueError("layout digest missing")
        if not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", doc["retrieved_at"]
        ):
            raise ValueError("retrieval time must be UTC")
        if doc["http_status"] != 200 or doc["size_bytes"] <= 0 or not doc["revision"]:
            raise ValueError("incomplete layout provenance")
        for kind in ("rig_identity", "contractor"):
            field = s[kind]
            if field["status"] not in FIELD_STATUS or not field["evidence"].strip():
                raise ValueError(f"{kind} needs a status and evidence")
            if field["status"] == "absent" and field["native_fields"]:
                raise ValueError(f"{kind} absent but lists fields")
            if field["status"] != "absent" and not field["native_fields"]:
                raise ValueError(f"{kind} present without a native field")
            if field["status"] == "present_verified" and not s["sample_inspected"]:
                raise ValueError(f"{kind} verified without a sample")
        if s["disposition"] not in DISPOSITIONS:
            raise ValueError("unknown disposition")
        rig = s["rig_identity"]["status"] != "absent"
        contractor = s["contractor"]["status"] != "absent"
        expected = (
            "qualified"
            if rig and contractor
            else "qualified_for_contractor_only" if contractor else "unqualified"
        )
        if s["disposition"] != expected:
            raise ValueError(f"{s['source_family']}: disposition must be {expected}")
        for name in s.get("operator_fields", []):
            if name in s["contractor"]["native_fields"]:
                raise ValueError("an operator field is not a contractor field")


@pytest.fixture(scope="module")
def record():
    return json.loads(RECORD.read_text(encoding="utf-8"))


def test_packet_meets_contract(record):
    check(record)


def test_families_come_from_the_catalog(record):
    catalog = CATALOG.read_text(encoding="utf-8")
    for s in record["sources"]:
        assert f"  {s['catalog_key']}:" in catalog
        assert s["data_page"] in catalog


def test_no_rig_identity_is_claimed(record):
    assert all(s["rig_identity"]["status"] == "absent" for s in record["sources"])
    assert record["conclusion"].startswith("coverage_gap")


def test_next_slice_uses_a_qualified_field(record):
    nxt = record["next_parser_slice"]
    source = {s["source_family"]: s for s in record["sources"]}[nxt["source_family"]]
    assert source["disposition"] != "unqualified"
    assert set(source["contractor"]["native_fields"]) <= set(nxt["native_fields"])


@pytest.mark.parametrize(
    "path, value",
    [
        (("rig_identity", "status"), "present_unverified"),  # no native field
        (("contractor", "status"), "present_verified"),  # no sample read
        (("contractor", "evidence"), " "),
        (("layout_document", "sha256"), "abc"),
        (("layout_document", "url"), "https://example.com/manual.pdf"),
        (("disposition",), "qualified"),
    ],
)
def test_incomplete_evidence_is_refused(record, path, value):
    broken = copy.deepcopy(record)
    target = broken["sources"][1]
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    with pytest.raises(ValueError):
        check(broken)


def test_operator_cannot_stand_in_for_contractor(record):
    broken = copy.deepcopy(record)
    permits = broken["sources"][0]
    permits["contractor"] = {
        "status": "present_unverified",
        "native_fields": ["DA-OPERATOR-NAME"],
        "evidence": "operator name",
    }
    permits["disposition"] = "qualified_for_contractor_only"
    with pytest.raises(ValueError, match="operator"):
        check(broken)


def test_html_matches_record(record):
    page = html.unescape(PAGE.read_text(encoding="utf-8"))
    assert f'<span id="conclusion">{record["conclusion"]}</span>' in page
    for s in record["sources"]:
        doc = s["layout_document"]
        for text in (doc["url"], doc["sha256"], doc["retrieved_at"], s["disposition"]):
            assert text in page
        for name in s["contractor"]["native_fields"]:
            assert name in page
    for item in record["still_open"]:
        assert item in page
