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
# Written here from the Completion Data Subscriptions manual (revised
# 2017-11-01), not read from the record: G-1 Data (PDF page 9) and W-2 Data
# (PDF page 13) list DRILLING_CONTRACTOR_NM. The permit master (OGA049M) has
# no contractor field. A record naming any other field fails.
PERMITTED_CONTRACTOR_FIELDS = {
    "drilling_permits": {},
    "completion_data": {
        "G-1": "DRILLING_CONTRACTOR_NM",
        "W-2": "DRILLING_CONTRACTOR_NM",
    },
}
# Operator fields each layout defines; the record must list them so none can
# pass as the contractor. OPERATOR_NO is the filing operator (Packet Data,
# PDF page 5); FRMR_OPERATOR_NAME is on PDF page 6.
REQUIRED_OPERATOR_FIELDS = {
    "drilling_permits": {
        "DA-OPERATOR-NUMBER",
        "DA-OPERATOR-NAME",
        "DA-PERMIT-OPERATOR-NUMBER",
    },
    "completion_data": {"OPERATOR_NO", "FRMR_OPERATOR_NAME"},
}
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
        family = s["source_family"]
        if family not in PERMITTED_CONTRACTOR_FIELDS:
            raise ValueError(f"no permitted contractor fields known for {family}")
        operators = set(s.get("operator_fields", []))
        missing = REQUIRED_OPERATOR_FIELDS[family] - operators
        if missing:
            raise ValueError(
                f"{family}: operator fields not recorded: {sorted(missing)}"
            )
        for name in s["contractor"]["native_fields"]:
            if name in operators:
                raise ValueError("an operator field is not a contractor field")
        permitted = PERMITTED_CONTRACTOR_FIELDS[family]
        per_table = {
            table: entry["field"]
            for table, entry in s["contractor"].get("per_table", {}).items()
        }
        if s["contractor"]["status"] == "absent":
            per_table_expected: dict = {}
        else:
            per_table_expected = permitted
        if per_table != per_table_expected:
            raise ValueError(
                f"{family}: contractor fields {per_table} are not the layout's "
                f"{per_table_expected}"
            )
        if set(s["contractor"]["native_fields"]) != set(per_table.values()):
            raise ValueError(f"{family}: native_fields differ from per_table")


def check_page(page: str, record: dict) -> None:
    """Raise ValueError when the HTML contractor cell differs from the layout."""
    page = html.unescape(page)
    for s in record["sources"]:
        family = s["source_family"]
        permitted = PERMITTED_CONTRACTOR_FIELDS.get(family, {})
        cell = re.search(
            rf'<span class="contractor-fields" data-source="{family}">(.*?)</span>',
            page,
            re.S,
        )
        if not permitted:
            if cell:
                raise ValueError(f"{family}: page names a contractor field")
            continue
        if cell is None:
            raise ValueError(f"{family}: page has no contractor field cell")
        shown = dict(re.findall(r"([A-Z]-\d+) <code>([A-Z0-9_\-]+)</code>", cell[1]))
        if shown != permitted:
            raise ValueError(f"{family}: page shows {shown}, layout has {permitted}")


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


@pytest.mark.parametrize("keep_operator_list", [True, False])
def test_filing_operator_cannot_replace_contractor(record, keep_operator_list):
    """Review round 2, point 5: OPERATOR_NO swapped in for the contractor."""
    text = json.dumps(record).replace("DRILLING_CONTRACTOR_NM", "OPERATOR_NO")
    broken = json.loads(text)
    if not keep_operator_list:
        for s in broken["sources"]:
            s["operator_fields"] = list(REQUIRED_OPERATOR_FIELDS[s["source_family"]])
    with pytest.raises(ValueError):
        check(broken)
    page = PAGE.read_text(encoding="utf-8").replace(
        "DRILLING_CONTRACTOR_NM", "OPERATOR_NO"
    )
    with pytest.raises(ValueError, match="layout has"):
        check_page(page, record)


def test_completion_operator_fields_are_recorded(record):
    completion = {s["source_family"]: s for s in record["sources"]}["completion_data"]
    assert {"OPERATOR_NO", "FRMR_OPERATOR_NAME"} <= set(completion["operator_fields"])
    broken = copy.deepcopy(record)
    broken["sources"][1]["operator_fields"] = []
    with pytest.raises(ValueError, match="operator fields not recorded"):
        check(broken)


def test_html_matches_record(record):
    check_page(PAGE.read_text(encoding="utf-8"), record)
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


def test_permit_operator_numbers_are_distinct(record):
    permits = next(
        s for s in record["sources"] if s["source_family"] == "drilling_permits"
    )
    evidence = permits["rig_identity"]["evidence"]
    assert (
        "DA-OPERATOR-NUMBER and DA-OPERATOR-NAME are reported on Form W-1 "
        "(OGA049M, PDF page 14)" in evidence
    )
    assert (
        "DA-PERMIT-OPERATOR-NUMBER is approved by the RRC for the permit "
        "and can differ from the reported number (OGA049M, PDF page 29)" in evidence
    )
    assert evidence in html.unescape(PAGE.read_text(encoding="utf-8"))
