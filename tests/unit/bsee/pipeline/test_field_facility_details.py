"""Facility level of the field drill-down: structures to pipeline segments (#768)."""

import json
from xml.etree import ElementTree as ET

import pandas as pd
import pytest

from worldenergydata.bsee.pipeline.field_facility_details import (
    render_facility_details,
)
from worldenergydata.bsee.pipeline.field_package import build_field_package


def _structure(name, area="WR", block="508", complex_id="1001", **extra):
    return {
        "asset_type": "platform_structure",
        "structure_name": name,
        "structure_type": "FPSO",
        "area_code": area,
        "block_number": block,
        "complex_id": complex_id,
        "structure_number": "1",
        "source_table": "platstruc/mv_platstruc_structures.bin",
        "join_key": "field_code|lease|area_block",
        "evidence_confidence": "direct",
        **extra,
    }


def _segment(number, origin=("", "", ""), destination=("", "", ""), **extra):
    return {
        "segment_number": number,
        "origin_name": origin[0],
        "origin_area": origin[1],
        "origin_block": origin[2],
        "destination_name": destination[0],
        "destination_area": destination[1],
        "destination_block": destination[2],
        "source_table": "pipeline/decom_pipe.bin",
        "join_key": "lease|area_block",
        "evidence_confidence": "inferred",
        **extra,
    }


def _section(structures, segments):
    html = render_facility_details(pd.DataFrame(structures), pd.DataFrame(segments))
    root = ET.fromstring(html)
    ids = [e.attrib["id"] for e in root.iter() if "id" in e.attrib]
    assert len(ids) == len(set(ids))
    return html, root


def _links(root, facility_number):
    facility = root.find(f".//details[@id='facility-{facility_number}']")
    assert facility is not None
    return [(a.attrib["href"], a.text) for a in facility.iter("a")]


def test_endpoint_name_and_block_link_a_facility_to_its_segments():
    structures = [_structure("Stones FPSO"), _structure("Other Host", block="509")]
    segments = [
        _segment("101", origin=("STONES  fpso", "wr", "0508")),
        _segment("202", destination=("Stones FPSO", "WR", "508")),
        _segment("303", origin=("Other Host", "WR", "509")),
    ]
    _, root = _section(structures, segments)
    assert _links(root, 1) == [
        ("#pipeline-segment-1", "Segment 101 (origin)"),
        ("#pipeline-segment-2", "Segment 202 (destination)"),
    ]
    assert _links(root, 2) == [("#pipeline-segment-3", "Segment 303 (origin)")]


def test_a_name_match_in_another_block_does_not_link():
    structures = [_structure("Stones FPSO")]
    segments = [
        _segment("101", origin=("Stones FPSO", "WR", "551")),
        _segment("202", origin=("Stones FPSO", "", "")),
        _segment("303", origin=("", "WR", "508")),
    ]
    html, root = _section(structures, segments)
    assert _links(root, 1) == []
    assert "No segment endpoint names this facility" in html
    assert "3 segment records" in html


def test_two_structures_with_one_name_and_block_are_ambiguous_not_linked():
    structures = [
        _structure("A", complex_id="1001"),
        _structure("A", complex_id="2002"),
    ]
    segments = [_segment("101", origin=("A", "WR", "508"))]
    html, root = _section(structures, segments)
    assert _links(root, 1) == [] and _links(root, 2) == []
    unresolved = root.find(".//details[@id='facility-unresolved']")
    assert unresolved is not None
    assert "Segment 101 (origin)" in ET.tostring(unresolved, encoding="unicode")
    assert "more than one structure" in html


@pytest.mark.parametrize("complex_id", ["", "  ", None, float("nan")])
def test_missing_complex_id_leaves_endpoint_unresolved(complex_id):
    html, root = _section(
        [_structure("A", complex_id=complex_id)],
        [_segment("101", origin=("A", "WR", "508"))],
    )
    assert _links(root, 1) == []
    assert (
        root.findtext(".//details[@id='facility-unresolved']//a")
        == "Segment 101 (origin)"
    )
    assert "No segment endpoint names this facility" not in html


def test_missing_segment_number_keeps_matching_endpoint_without_an_anchor():
    html, root = _section(
        [_structure("A & B")],
        [_segment("", origin=("A & B", "WR", "508")), _segment("102")],
    )
    unresolved = root.find(".//details[@id='facility-unresolved']")
    assert unresolved is not None and unresolved.find(".//a") is None
    evidence = "".join(unresolved.itertext())
    assert "missing segment number" in evidence
    assert "origin" in evidence and "A & B" in evidence
    assert _links(root, 1) == []
    assert "No segment endpoint names this facility" not in html
    assert "1 segment records name no structure" in html


def test_repeated_rows_of_one_structure_still_link():
    """Platform and decommissioning rows of one complex are one facility."""
    structures = [
        _structure("A"),
        _structure("A", source_table="platstruc/decom_platform.bin"),
    ]
    segments = [_segment("101", destination=("A", "WR", "508"))]
    _, root = _section(structures, segments)
    assert _links(root, 1) == [("#pipeline-segment-1", "Segment 101 (destination)")]
    assert _links(root, 2) == [("#pipeline-segment-1", "Segment 101 (destination)")]


def test_anchor_numbers_follow_the_component_details_grouping():
    structures = [_structure("A")]
    segments = [
        _segment("7"),
        _segment("007.0", origin=("A", "WR", "508")),
        _segment(None),
        _segment("9", origin=("A", "WR", "508")),
    ]
    _, root = _section(structures, segments)
    assert _links(root, 1) == [
        ("#pipeline-segment-1", "Segment 7 (origin)"),
        ("#pipeline-segment-2", "Segment 9 (origin)"),
    ]


def test_markup_is_escaped_and_empty_inputs_say_so():
    html, _ = _section([_structure("<b>x</b>")], [])
    assert "<b>x</b>" not in html and "&lt;b&gt;x&lt;/b&gt;" in html
    html, _ = _section([], [])
    assert "No structure records in this bundle." in html


@pytest.mark.parametrize("structure_name", ["Host A", "01"])
def test_package_links_facility_to_the_rendered_segment_anchor(
    tmp_path, structure_name
):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    for name in ("field_context", "engineering_summary"):
        (bundle / f"{name}.json").write_text(json.dumps({"field_name": "Synthetic"}))
    tables = {
        "structures": [_structure(structure_name)],
        "pipeline_segments": [
            _segment(
                "55",
                origin=(structure_name, "WR", "508"),
                destination=("1", "WR", "508"),
            )
        ],
        "appurtenances": [],
        "documents": [],
    }
    for name, rows in tables.items():
        frame = pd.DataFrame(rows) if rows else pd.DataFrame(columns=["segment_number"])
        frame.to_csv(bundle / f"{name}.csv", index=False)
    page = build_field_package(bundle, tmp_path / "out")["html_report"].read_text()
    assert '<section id="facility-segments"' in page
    assert 'href="#pipeline-segment-1">Segment 55 (origin)</a>' in page
    assert 'href="#pipeline-segment-1">Segment 55 (destination)' not in page
    assert 'id="pipeline-segment-1"' in page
    assert "<summary>Segment 55</summary>" in page
    assert page.index('id="facility-segments"') < page.index('id="pipeline-components"')
