"""Facility level of the field drill-down: each structure and the segments naming it.

A segment is placed under a structure only when one of its published endpoints
(``origin_*`` or ``destination_*`` in ``pipeline_segments.csv``) carries the
structure's name and the same area code and block number. The BSEE source tables
name the endpoint; this module compares text and does not infer ownership, flow
direction or a connection to a particular well. Links are ``inferred`` evidence
and need engineering review (bundle contract,
``docs/data-sources/bsee/data/field_infrastructure_bundle_contract.md``).
"""

from __future__ import annotations

import html
from collections import defaultdict
from typing import Any

import pandas as pd

from worldenergydata.bsee.pipeline.field_component_details import (
    _key,
    _text,
    segment_anchor_ids,
)
from worldenergydata.bsee.pipeline.field_facility_symbols import (
    PLATFORM_STRUCTURE,
    structure_symbol,
)

_ENDPOINTS = ("origin", "destination")


def _name(value: Any) -> str:
    return " ".join(_text(value).casefold().split())


def _place(name: Any, area: Any, block: Any) -> tuple[str, str, str] | None:
    """Name, area and block, or None when any of the three is blank."""
    place = (_name(name), _text(area).casefold(), _key(block))
    return place if all(place) else None


def _esc(value: Any) -> str:
    return html.escape(_text(value), quote=True)


def render_facility_details(
    structures: pd.DataFrame, pipeline_segments: pd.DataFrame
) -> str:
    """List every structure row with the segment endpoints that name it.

    Rows of one structure (same name, area and block, and one nonblank complex
    ID) share their links. When a place matches rows with more than one complex
    ID, or rows without a complex ID, the endpoint is listed as unresolved and
    linked to none of them.
    """
    structure_rows = structures.to_dict("records")
    by_place: dict[tuple[str, str, str], list[int]] = defaultdict(list)
    for number, row in enumerate(structure_rows, start=1):
        place = _place(
            row.get("structure_name"), row.get("area_code"), row.get("block_number")
        )
        if place:
            by_place[place].append(number)

    anchors = segment_anchor_ids(pipeline_segments)
    links: dict[int, list[tuple[str, str]]] = defaultdict(list)
    unresolved: list[tuple[str, str]] = []
    matched: set[int] = set()
    unplaced = 0
    for row in pipeline_segments.to_dict("records"):
        key = _key(row.get("segment_number"))
        placed = False
        for endpoint in _ENDPOINTS:
            name = row.get(f"{endpoint}_name")
            area = row.get(f"{endpoint}_area")
            block = row.get(f"{endpoint}_block")
            place = _place(name, area, block)
            numbers = by_place.get(place, []) if place else []
            if not numbers:
                continue
            placed = True
            matched.update(numbers)
            if not key:
                label = f"{endpoint} at {name}, {area} {block} (missing segment number)"
                unresolved.append(("", label))
                continue
            label = f"Segment {key} ({endpoint})"
            link = (anchors[key], label)
            identities = {
                _text(structure_rows[n - 1].get("complex_id")) for n in numbers
            }
            if "" in identities or len(identities) != 1:
                if link not in unresolved:
                    unresolved.append(link)
                continue
            for number in numbers:
                if link not in links[number]:
                    links[number].append(link)
        unplaced += not placed

    def anchor(link: tuple[str, str]) -> str:
        if not link[0]:
            return f"<li>{html.escape(link[1])}</li>"
        return f'<li><a href="#{link[0]}">{html.escape(link[1])}</a></li>'

    parts = [
        '<section id="facility-segments" class="panel">',
        "<h2>Facilities and Pipeline Segments</h2>",
        "<p>A segment is listed under a structure when a published segment endpoint "
        "matches its name, area code and block number, all matches share one "
        "nonblank complex ID and the segment has a number. The link is "
        "inferred evidence and needs engineering review; it does not establish "
        "ownership, flow direction or a connection to a particular well.</p>",
    ]
    for number, row in enumerate(structure_rows, start=1):
        summary = " ".join(
            part
            for part in (
                _esc(row.get("structure_name")) or "unnamed",
                f"({_esc(row.get('structure_type')) or 'type unavailable'})",
                _esc(row.get("area_code")),
                _esc(row.get("block_number")),
            )
            if part
        )
        listed = links.get(number, [])
        if listed:
            body = "<ul>" + "".join(anchor(link) for link in listed) + "</ul>"
        elif number in matched:
            body = "<p>Matching endpoints are unresolved.</p>"
        else:
            body = "<p>No segment endpoint names this facility.</p>"
        # A table without an asset_type column holds structure rows only.
        symbol = structure_symbol(
            row.get("structure_type"), row.get("asset_type", PLATFORM_STRUCTURE)
        )
        parts.append(
            f'<details class="facility" id="facility-{number}">'
            f"<summary>{symbol} Facility {number}: {summary}</summary>"
            f"<p>Source: {_esc(row.get('source_table')) or 'unavailable'}; "
            f"complex ID {_esc(row.get('complex_id')) or 'unavailable'}.</p>"
            f"{body}</details>"
        )
    if unresolved:
        parts.append(
            '<details class="unresolved" id="facility-unresolved">'
            "<summary>Unresolved endpoints</summary>"
            "<p>These endpoints match by name, area and block but need source review. "
            "A match may involve more than one structure, a missing structure complex ID "
            "or a missing segment number.</p>"
            "<ul>" + "".join(anchor(link) for link in unresolved) + "</ul></details>"
        )
    if not structure_rows:
        parts.append("<p>No structure records in this bundle.</p>")
    if unplaced:
        parts.append(
            f"<p>{unplaced} segment records name no structure of this bundle at either "
            "endpoint, or publish no endpoint name (the scanned pipeline-map index "
            "publishes none).</p>"
        )
    return "\n".join(parts) + "\n</section>\n"
