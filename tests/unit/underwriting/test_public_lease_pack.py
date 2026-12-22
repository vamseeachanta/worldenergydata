"""Reproduce the BLM diligence pack from the public lease extract (#916)."""

import ast
import json
from pathlib import Path

from worldenergydata.underwriting.diligence import write_pack
from worldenergydata.underwriting.evidence_bundle import build_from_bundle

ROOT = Path(__file__).resolve().parents[3]
EXAMPLE = ROOT / "examples/underwriting/blm-nm"


def test_public_lease_report_traces_to_published_fields(tmp_path):
    fixture = ROOT / "tests/unit/landman/test_blm_capture.py"
    lease = next(
        ast.literal_eval(node.value)
        for node in ast.parse(fixture.read_text(encoding="utf-8")).body
        if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "LEASE"
    )
    verified = tmp_path / "verified"
    receipt = build_from_bundle(EXAMPLE / "bundle.json", verified)
    report = tmp_path / "report"
    write_pack(
        verified / "input.json",
        report,
        repository_url="https://github.com/vamseeachanta/worldenergydata/blob/main/",
    )
    for path in (
        verified / "receipt.json",
        report / "index.html",
        report / "summary.json",
    ):
        assert path.read_bytes() == (EXAMPLE / path.name).read_bytes()
    summary = json.loads((report / "summary.json").read_bytes())
    assert summary["input_sha256"] == receipt["normalized_input_sha256"]
    sections = summary["sections"]
    observations = [
        row for section in sections.values() for row in section["observations"]
    ]
    assert len(observations) == 4
    assert {row["subject"] for row in observations} == {lease["CSE_NR"]}
    assert {row["locator"].split("=")[-1]: row["value"] for row in observations} == {
        key: lease[key] for key in ("GEO_STATE", "CSE_DISP", "RCRD_ACRS", "PRDCNG")
    }
    for key in (
        "wells",
        "production",
        "pressure",
        "permits_completions",
        "infrastructure",
        "hse",
    ):
        assert sections[key]["status"] == "NOT_EVALUATED"
        assert sections[key]["gaps"]
    assert all(ref["status"] == "AVAILABLE" for ref in summary["references"])
