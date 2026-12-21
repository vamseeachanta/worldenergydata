"""Walker Ridge blocks requested in #37, using the retained BOEM response."""

import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

DATA = Path(__file__).resolve().parents[3] / "docs/data"
BLOCKS = DATA / "walker-ridge.geojson"
SVG = "{http://www.w3.org/2000/svg}"


def test_walker_ridge_map_matches_boem_and_requested_fields():
    from scripts.bsee.build_walker_ridge_map import build_map

    raw = BLOCKS.read_bytes()
    # SHA-256 of the original BOEM query response, before decoding.
    digest = "38efdafeb6e6be0934a3789ed028f568ab2904cc334e3a657e520c30082f71a9"
    assert hashlib.sha256(raw).hexdigest() == digest
    page = (DATA / "walker-ridge.svg").read_text(encoding="utf-8")
    assert build_map(raw) == page
    root = ET.fromstring(page)
    source = json.loads(root.findtext(SVG + "metadata"))
    assert source["sha256"] == digest
    assert source["crs"] == "EPSG:4326"
    assert "NG15-06" in source["source_id"]
    expected = {
        "Jack": {"758", "759"},
        "St. Malo": {"678"},
        "Julia": {"540", "583", "584", "627", "628"},
    }
    groups = root.findall(SVG + "g")
    assert len(groups) == 8
    for field, blocks in expected.items():
        selected = [g for g in groups if g.get("data-group") == field]
        assert {g.get("data-block") for g in selected} == blocks
        assert {g.findtext(SVG + "text") for g in selected} == {
            f"WR {number}" for number in blocks
        }
    # Independent location check from the BOEM coordinates, rounded to degrees.
    rings = {
        f["properties"]["BLOCK_NUMBER"].strip(): f["geometry"]["coordinates"][0]
        for f in json.loads(raw)["features"]
    }
    assert len(rings) == 8
    assert all(-92 < x < -91 and 26 < y < 27 for r in rings.values() for x, y in r)
    assert len(set(map(tuple, rings["758"])) & set(map(tuple, rings["759"]))) == 2


def test_rejects_wrong_protraction_or_changed_extract():
    from scripts.bsee.build_walker_ridge_map import build_map

    raw = BLOCKS.read_bytes()
    with pytest.raises(ValueError):
        build_map(raw.replace(b"NG15-06", b"NG15-05", 1))
    with pytest.raises(ValueError):
        build_map(raw.replace(b"26.445", b"26.444", 1))
