#!/usr/bin/env python3
"""ABOUTME: Generate per-field life-cycle "page 1" posters for Lower Tertiary fields.
ABOUTME: Reads per-field FACTS (dates/metrics) and stamps them into one shared HTML template.

Design
------
The presentation is single-sourced in ``lifecycle_template.html`` (CSS + the fixed
8-phase MODEL + the render script, with a ``__FIELD_JSON__`` placeholder). This
generator turns a small, human/agent-authored *facts* record per field into the
render-shaped ``FIELD`` object — computing the calendar axis, gate positions and
cycle-time spans deterministically in code so no layout math is invented by hand.

Facts come from ``_facts.json`` (a list of field-facts dicts). Run with no args to
self-test against the Big Foot tracer.

Usage
-----
    python scripts/lower_tertiary/build_lifecycle_posters.py            # build all in _facts.json
    python scripts/lower_tertiary/build_lifecycle_posters.py --self-test
"""

from __future__ import annotations

import argparse
import csv
import json
import numbers
import re
import sys
from functools import cache
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from worldenergydata.field_development.concept import build_concept  # noqa: E402
from worldenergydata.field_development.decommission_risk import (  # noqa: E402
    classify_decommissioning,
)
from worldenergydata.field_development.host_text_classifier import (  # noqa: E402
    classify_tree_type,
)
from worldenergydata.field_development.hpht_risk import classify_hpht  # noqa: E402
from worldenergydata.field_development.landman import (  # noqa: E402
    build_landman,
)
from worldenergydata.field_development.layout import render_layout  # noqa: E402
from worldenergydata.field_development.portfolio_concepts import (  # noqa: E402
    concept_for,
)
from worldenergydata.field_development.well_plugging import (  # noqa: E402
    well_plugging_by_field,
)

_SCRIPTS = Path(__file__).resolve().parents[1]
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import site_nav  # noqa: E402  (nav-spine helper, issue #850)
from field_atlas.build_leases_sidecar import build_lease_payload  # noqa: E402
from lower_tertiary.lifecycle_reference_date import reference_marker  # noqa: E402

from worldenergydata.bsee.analysis.annual_duration_summary import (  # noqa: E402
    _not_number,
)
from worldenergydata.common.fields_registry import load_fields  # noqa: E402

HERE = Path(__file__).resolve().parents[2] / "reports/lower_tertiary/lifecycle"
TEMPLATE = HERE / "lifecycle_template.html"
FACTS = HERE / "_facts.json"
# Facility decommissioning liabilities (#949 underwriting badge). Comment lines
# (leading '#') are the provenance header; skip them.
_DECOM_CSV = (
    Path(__file__).resolve().parents[2]
    / "reports/decommissioning/regional_liability.csv"
)


def _load_decom_rows() -> list[dict]:
    # The withdrawn inventory remains unavailable; it is not a zero-liability
    # input. Retained lifecycle inputs use the upstream UTF-8 readers below.
    return []


_DECOM_ROWS = _load_decom_rows()
REFERENCE_YEAR = 2026.5  # Legacy decimal-year fallback, independent of the clock.
FIELDS_REGISTRY = load_fields()


@cache
def _well_plugging() -> dict[str, dict]:
    """Read the public API12 snapshot once for the poster and Explorer build."""
    directory = _SRC.parent / "data/modules/bsee/borehole_status"
    depths = json.loads((directory / "lease_depths.json").read_text(encoding="utf-8"))
    with (_SRC.parent / "data/modules/cost/curated/abex_observations.csv").open(
        encoding="utf-8", newline=""
    ) as stream:
        observations = list(csv.DictReader(stream))
    return well_plugging_by_field(
        json.loads((directory / "attributed.json").read_text(encoding="utf-8")),
        json.loads((directory / "summary.json").read_text(encoding="utf-8")),
        FIELDS_REGISTRY,
        depths["water_depth_ft"],
        observations,
        field_ids={
            field.canonical_id
            for field in FIELDS_REGISTRY.fields
            if field.surfaces.get("lifecycle_poster")
        },
    )


# Use only the public snapshot for published lease attributes.
_LEASE_SNAPSHOT = _SRC.parent / "data/modules/bsee/leases"
_REGISTRY_PATH = _SRC.parent / "config/fields.yml"
_LEASE_INGEST_ISSUE = 959
# FDP-authoring backlog for the 7 LT fields without a portfolio page (#759).
_FDP_INGEST_ISSUE = 962

# Per-field caption for the architecture drawing (#969). cascade_chinook is drawn
# from the Chinook-only concept (2 wells / tieback) — captioned honestly, NOT
# "Cascade/Chinook" (r2 §3.3 decision). julia/stones caption their concept.
_ARCH_CAPTION = {
    "julia": "Julia subsea tieback",
    "stones": "Stones FPSO",
    "cascade_chinook": "Chinook subsea tieback",
}


def _architecture_for(field_id: str) -> dict:
    """Architecture-drawing payload for one field (#969, epic #942).

    Independently sourced concepts carry an inline plan-view SVG rendered from
    their FieldConcept. Missing or withheld inputs carry a visible placeholder
    linking the FDP-authoring issue. Injected ONCE here so the poster
    embed and the _explorer.json sidecar serialize the SAME object (identity gate).
    """
    concept = concept_for(field_id)
    if concept is None:
        return {"svg": None, "pending_issue": _FDP_INGEST_ISSUE}
    return {
        "svg": render_layout(concept),
        "source": "render_layout",
        "caption": _ARCH_CAPTION.get(field_id, concept.name),
    }


PHASE_KEYS = [
    "acquire",
    "explore",
    "appraise",
    "select",
    "define",
    "execute",
    "operate",
    "abandon",
]

STATUS = {  # status -> (pill label, CSS hue var for the status pill)
    "producing": ("Producing", "var(--good)"),
    "execution": ("Under construction", "var(--done)"),
    "sanctioned": ("Sanctioned · pre-first-oil", "var(--done)"),
    "appraisal": ("Appraisal", "var(--muted)"),
    "select": ("Concept select", "var(--muted)"),
    "explore": ("Exploration", "var(--muted)"),
    "abandoned": ("Abandoned", "var(--alert)"),
}


_GATE_DATE = re.compile(r"(\d{4})(?:-(0[1-9]|1[0-2]))?")


def _year(v):
    """Parse a gate date -> decimal year (mid-month), or None.

    Accepts None, an integer year (Python or NumPy integer, not bool) or the
    text 'YYYY' / 'YYYY-MM' (month 01-12). Anything else -- bool, float, NaN,
    complex, date/datetime/timedelta (np.datetime64 and np.timedelta64 too),
    masked values, padded or malformed text -- raises ValueError rather than
    placing a gate at a guessed year.
    """
    if v is None:
        return None
    # _not_number refuses bool and NumPy time scalars: np.timedelta64
    # subclasses np.signedinteger, so it passes numbers.Integral.
    if isinstance(v, numbers.Integral) and not _not_number(v):
        return float(int(v))
    m = _GATE_DATE.fullmatch(v) if isinstance(v, str) else None
    if m is None:
        raise ValueError(f"gate date must be YYYY or YYYY-MM, got {v!r}")
    if m.group(2) is None:
        return float(m.group(1))
    return int(m.group(1)) + (int(m.group(2)) - 0.5) / 12.0


def _pretty(v):
    if v is None:
        return None
    s = str(v)
    if "-" in s:
        y, m = s.split("-")[:2]
        months = [
            "Jan",
            "Feb",
            "Mar",
            "Apr",
            "May",
            "Jun",
            "Jul",
            "Aug",
            "Sep",
            "Oct",
            "Nov",
            "Dec",
        ]
        return f"{months[int(m) - 1]} {y}"
    return s


def _span_txt(a, b, label, extra=""):
    yrs = round(b - a)
    return f"{label} ~{yrs} yr{extra}"


# Timeline span labels (issue 770, second read): the template centres each
# label on its span, so two short adjacent spans can overprint. Labels are
# placed in rows at the narrowest track width the template allows (``.tl``
# min-width 760px): a pair kept apart there stays apart on any wider screen,
# because the label pixels are fixed while the gap between centres grows.
# Width per label = 10px monospace at ~0.62em per character, plus the
# template's 6px padding each side; GAP is the clear space kept between.
TL_MIN_PX = 760
SPAN_CHAR_PX = 6.2
SPAN_PAD_PX = 12
SPAN_GAP_PX = 8


def _place_rows(boxes: list[tuple[float, float]], gap: float) -> list[int]:
    """Greedy rows for labels given as (centre px, half-width px), in order.

    Each label takes the lowest row whose labels it clears by ``gap``.
    """
    rows: list[list[tuple[float, float]]] = []
    out = []
    for centre, half in boxes:
        for r, labels in enumerate(rows):
            if all(abs(centre - c) >= half + h + gap for c, h in labels):
                break
        else:
            r = len(rows)
            rows.append([])
        rows[r].append((centre, half))
        out.append(r)
    return out


def _track_px(year: float, start: float, end: float) -> float:
    """Pixel position of ``year`` on the narrowest track (template ``pos``)."""
    return (3 + ((year - start) / (end - start)) * 94) / 100 * TL_MIN_PX


def _assign_span_rows(spans: list[dict], start: float, end: float) -> list[dict]:
    """Give each span a ``row`` (0 = on the axis, 1+ = below the year ticks).

    Inputs are built by ``facts_to_field`` from values ``_year`` has already
    accepted (finite floats), so no further domain check is made here. Greedy:
    each label, left to right, takes the lowest row whose labels it clears.
    """
    boxes = [
        (
            _track_px((s["from"] + s["to"]) / 2, start, end),
            (len(s["txt"]) * SPAN_CHAR_PX + SPAN_PAD_PX) / 2,
        )
        for s in spans
    ]
    rows = _place_rows(boxes, SPAN_GAP_PX)
    return [{**s, "row": r} for s, r in zip(spans, rows)]


# Gate flags (second read, round 3): each flag is a 128px box centred on its
# gate, title in 12px bold sans over the date in 11px monospace, so close gates
# overprint when a long axis packs them together. Flags get rows the same way
# as span labels, at the 760px track; row 1+ is raised FLAG_LIFT_PX per row on
# a longer stem. Title width ~0.6em per character (12px bold sans; measured
# about 5.9px in Edge on Windows and 7.0px in Chromium on Linux), date width
# 0.62em of 11px; a title wider than the box wraps, so the box caps the width.
FLAG_BOX_PX = 128
FLAG_CHAR_PX = 7.2
FLAG_DT_CHAR_PX = 6.9
FLAG_GAP_PX = 8


def _assign_flag_rows(gates: list[dict], start: float, end: float) -> list[dict]:
    """Give each gate flag a ``row`` (0 = just above the axis, 1+ = raised).

    Gates are placed left to right by year (ties keep their order); the
    returned list keeps the input order. Inputs are the gates ``facts_to_field``
    builds, whose years ``_year`` has already accepted.
    """
    order = sorted(range(len(gates)), key=lambda i: gates[i]["year"])
    boxes = []
    for i in order:
        g = gates[i]
        width = max(len(g["lab"]) * FLAG_CHAR_PX, len(g["dt"]) * FLAG_DT_CHAR_PX)
        boxes.append((_track_px(g["year"], start, end), min(width, FLAG_BOX_PX) / 2))
    rows = dict(zip(order, _place_rows(boxes, FLAG_GAP_PX)))
    return [{**g, "row": rows[i]} for i, g in enumerate(gates)]


def facts_to_field(
    f: dict, *, reference_date: str | None = None, lease_panel: dict | None = None
) -> dict:
    """Transform an author-authored facts record into the render-shaped FIELD object."""
    reference = reference_marker(reference_date, fallback_year=REFERENCE_YEAR)
    # Issue 747: the field YAMLs flag combined allocations as unresolved;
    # entity ownership and partial per-field references are not a field split.
    unresolved_wi = f.get("working_interest_status") in ("contradicted", "unverified")
    if unresolved_wi:
        f = {**f, "working_interest": []}
    g = f.get("gates", {})
    disc = _year(g.get("discovery_year"))
    fid = _year(g.get("fid_year"))
    lease = _year(g.get("lease_year"))
    first = _year(g.get("first_oil"))
    cop = _year(g.get("projected_cop_year"))
    incident = g.get("incident")  # {"year":..,"label":..} or None

    known = [y for y in (lease, disc, fid, first) if y is not None]
    start = int((min(known) if known else REFERENCE_YEAR) - 2)
    if cop is not None:
        end = int(cop)
    elif first is not None:
        end = int(first + 20)
    elif fid is not None:
        end = int(fid + 12)
    elif disc is not None:
        end = int(disc + 25)
    else:
        end = start + 30
    start -= start % 5  # align to a 5-year grid start
    end += (5 - end % 5) % 5
    ticks = list(range(start, end + 1, 5))

    gates = []
    if disc is not None:
        gates.append(
            {
                "year": disc,
                "phase": "explore",
                "lab": "Discovery",
                "dt": str(g["discovery_year"]),
                "kind": "primary",
            }
        )
    if fid is not None:
        gates.append(
            {
                "year": fid,
                "phase": "define",
                "lab": "FID / Sanction",
                "dt": str(g["fid_year"]),
                "kind": "primary",
            }
        )
    if incident:
        # keep the flag terse — take the leading clause and cap length so a long
        # sentence (agents sometimes return a full description) can't break the timeline.
        lab = incident["label"].split("(")[0].split(";")[0].split(",")[0].strip()
        if len(lab) > 26:
            lab = lab[:24].rstrip() + "…"
        gates.append(
            {
                "year": _year(incident["year"]),
                "phase": "execute",
                "lab": lab,
                "dt": str(incident["year"]),
                "kind": "sec",
            }
        )
    if first is not None:
        gates.append(
            {
                "year": first,
                "phase": "operate",
                "lab": "First oil",
                "dt": _pretty(g["first_oil"]),
                "kind": "now",
            }
        )
    if (
        f.get("status") == "producing"
        and first is not None
        and start < reference["year"] < end
    ):
        gates.append(
            {
                **reference,
                "phase": "operate",
                "kind": "nowmark",
            }
        )

    if cop is not None:
        # Issue 770: the projected cessation of production is the Abandon
        # stage's gate. It is the facts' projection, not a filed date.
        gates.append(
            {
                "year": cop,
                "phase": "abandon",
                "lab": "Projected COP",
                "dt": str(g["projected_cop_year"]),
                "kind": "sec",
            }
        )

    spans = []
    if disc is not None and fid is not None:
        spans.append(
            {"from": disc, "to": fid, "txt": _span_txt(disc, fid, "Discovery→FID")}
        )
    if fid is not None and first is not None:
        extra = " (incl. delay)" if incident else ""
        spans.append(
            {
                "from": fid,
                "to": first,
                "txt": _span_txt(fid, first, "FID→first oil", extra),
            }
        )
    if first is not None and cop is not None:
        spans.append(
            {
                "from": first,
                "to": cop,
                "txt": _span_txt(first, cop, "Operating life", " proj."),
            }
        )

    spans = _assign_span_rows(spans, start, end)
    gates = _assign_flag_rows(gates, start, end)

    metrics = []
    if f.get("water_depth_ft") is not None:
        metrics.append({"k": "Water depth", "v": f"{f['water_depth_ft']:,}", "u": "ft"})
    if f.get("capex_bn_usd") is not None:
        metrics.append({"k": "Gross CAPEX", "v": f"${f['capex_bn_usd']:g}", "u": "B"})
    if f.get("plateau_mbopd") is not None:
        metrics.append(
            {"k": "Plateau rate", "v": f"{f['plateau_mbopd']:g}", "u": "mbopd"}
        )
    if f.get("gor_scf") is not None:
        metrics.append({"k": "GOR", "v": f"{f['gor_scf']:,}", "u": "scf/bbl"})
    if f.get("opex_boe") is not None:
        metrics.append({"k": "OPEX", "v": f"${f['opex_boe']:g}", "u": "/boe"})
    wi = f.get("working_interest", [])
    op = next((w for w in wi if w.get("operator")), None)
    if op:
        metrics.append({"k": "Operator WI", "v": f"{op['wi']:g}", "u": "%"})

    host_facts = []
    if unresolved_wi:
        host_facts.append(
            ["Working interests", "NOT_EVALUATED — field allocation not verified"]
        )
    if f.get("host_type"):
        host_facts.append(["Host type", f["host_type"]])
    if f.get("water_depth_ft") is not None:
        m = round(f["water_depth_ft"] * 0.3048)
        host_facts.append(["Water depth", f"{f['water_depth_ft']:,} ft ({m:,} m)"])
    if f.get("play"):
        host_facts.append(["Play", f["play"]])
    if g.get("first_oil"):
        host_facts.append(["First oil", _pretty(g["first_oil"])])
    elif fid is not None:
        host_facts.append(["Sanctioned", str(g["fid_year"])])
    if g.get("data_through"):
        host_facts.append(["Data through", _pretty(g["data_through"])])

    label, hue = STATUS.get(f.get("status", "producing"), STATUS["producing"])

    # Dry- vs wet-tree development-type badge (classified from the host text).
    tree_type, concept_label = classify_tree_type(f.get("host_type", ""))
    tree_label = None
    if tree_type is not None:
        tree_label = f"{'Dry' if tree_type == 'dry' else 'Wet'} tree · {concept_label}"

    region = f.get("region_block", "")
    if f.get("basin"):
        region = f"{region} · {f['basin']}" if region else f["basin"]

    # Drill-down to well-level timelines, if any were generated for this field.
    wells_dir = HERE / "wells"
    well_files = (
        sorted(wells_dir.glob(f"{f['id']}_*_well.html")) if wells_dir.exists() else []
    )
    assets_page = HERE / "assets" / f"{f['id']}_assets.html"
    registry_field = FIELDS_REGISTRY.by_id(f["id"])
    if registry_field is None:
        raise ValueError(f"Lifecycle facts id not in canonical registry: {f['id']}")
    if registry_field.leases:
        if lease_panel is None:
            lease_panel = build_lease_payload(
                _LEASE_SNAPSHOT, _REGISTRY_PATH, [f["id"]]
            )["fields"][f["id"]]
        for row in lease_panel["leases"]:
            if FIELDS_REGISTRY.by_lease(row["lease_num"]) != f["id"]:
                raise ValueError("Panel lease does not resolve to the poster field")
    economics_href = (
        f"../economics-{f['id']}.html"
        if registry_field.surfaces.get("economics_page")
        else None
    )

    return {
        "id": f["id"],
        "wellsHref": f"wells/{f['id']}_wells.html" if well_files else None,
        "wellsCount": len(well_files),
        "assetsHref": (
            f"assets/{f['id']}_assets.html" if assets_page.exists() else None
        ),
        "economics_href": economics_href,
        "benchmark_href": "../benchmark.html",
        "name": f["name"],
        "operator": f.get("operator", ""),
        "region": region,
        "host": f.get("host_type", ""),
        "statusLabel": label,
        "statusHue": hue,
        "treeType": tree_type,
        "treeLabel": tree_label,
        "currentPhase": f.get("current_phase", "operate"),
        "metrics": metrics,
        "axis": {"start": start, "end": end, "ticks": ticks},
        "gates": gates,
        "spans": spans,
        "workingInterest": [
            {
                "name": w["name"],
                "wi": w["wi"],
                **({"lead": True} if w.get("operator") else {}),
            }
            for w in wi
        ],
        "hostFacts": host_facts,
        "reservoir": f.get("reservoir"),
        "risk": {
            "hpht": classify_hpht(f.get("reservoir")),
            "well_plugging": _well_plugging().get(f["id"]),
            "decommissioning_status": "withheld_pending_redistribution_review",
            "decommissioning": classify_decommissioning(
                f.get("decommissioning_facility"), _DECOM_ROWS
            ),
        },
        "landman": build_landman(
            f,
            list(registry_field.leases),
            list(registry_field.area_blocks),
            {},
            _LEASE_INGEST_ISSUE,
            registry_field.bsee_block_note,
            lease_panel,
        ),
        "concept": build_concept(
            concept_label=concept_label,
            host_type=f.get("host_type"),
            play=f.get("play"),
            first_oil=_pretty(g["first_oil"]) if g.get("first_oil") else None,
            fid_year=g.get("fid_year"),
            fdp_slug=registry_field.fdp_slug,
            has_fdp=bool(registry_field.surfaces.get("fdp_page")),
            fdp_issue=_FDP_INGEST_ISSUE,
        ),
        "architecture": _architecture_for(f["id"]),
        "provenance": f.get(
            "provenance", "Data: field YAML + public disclosures + BSEE"
        ),
    }


def render(field: dict) -> str:
    tpl = TEMPLATE.read_text(encoding="utf-8")
    # JSON strings remain data when embedded in an HTML script element.
    payload = (
        json.dumps(field, indent=2, ensure_ascii=False)
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )
    if "/* LEASE_PANEL_RENDERER */" in tpl:
        renderer = (_SCRIPTS / "field_atlas/lease_panel.js").read_text(encoding="utf-8")
        tpl = tpl.replace("/* LEASE_PANEL_RENDERER */", renderer)
    html = tpl.replace("__FIELD_JSON__", payload)
    return site_nav.inject_for(
        html, "poster", {"field_id": field["id"], "field_name": field["name"]}
    )


def build_index(fields: list[dict]) -> str:
    order = {k: i for i, k in enumerate(PHASE_KEYS)}
    rows = "\n".join(
        f'      <li><a href="{fl["id"]}_lifecycle.html">{fl["name"]}</a>'
        f'<span>{fl["operator"]}</span><span>{fl["statusLabel"]}</span></li>'
        for fl in sorted(
            fields, key=lambda x: (order.get(x["currentPhase"], 9), x["name"])
        )
    )
    return f"""<meta charset="utf-8">
<title>Lower Tertiary — Field Life-Cycle Posters</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  body{{margin:0;font-family:system-ui,-apple-system,"Segoe UI",sans-serif;
       background:#eef2f6;color:#0c1a28}}
  @media (prefers-color-scheme:dark){{body{{background:#0a141f;color:#e8eef4}}}}
  .w{{max-width:720px;margin:0 auto;padding:40px 24px}}
  h1{{font-size:28px;letter-spacing:-.02em;margin:0 0 4px}}
  p.sub{{color:#5a6b7b;margin:0 0 28px}}
  ul{{list-style:none;padding:0;margin:0;display:grid;gap:8px}}
  li{{display:grid;grid-template-columns:1fr auto auto;gap:16px;align-items:center;
     background:#fff;border:1px solid #d6e0ea;border-radius:10px;padding:14px 18px}}
  @media (prefers-color-scheme:dark){{li{{background:#10202f;border-color:#24384b}}}}
  a{{font-weight:700;text-decoration:none;color:inherit;font-size:16px}}
  li span{{font-family:ui-monospace,monospace;font-size:12px;color:#5a6b7b}}
</style>
<div class="w">
  {site_nav.crumb_for("gallery")}
  <h1>Lower Tertiary field life-cycle posters</h1>
  <p class="sub">Stage-gate "page 1" summaries · draft tracers for wed #738 ·
    sorted by current phase</p>
  <ul>
{rows}
  </ul>
</div>
"""


# Projected COP 2053 is derived (2018 + 35), not a date Chevron states.
BIG_FOOT_COP_SOURCE = (
    "Projected COP 2053: Chevron's Nov 2018 first-oil release gives a projected "
    "production life of 35 years (as reported by Offshore, 21 Nov 2018, and OGJ, "
    "26 Nov 2018); Chevron FY2025 Form 10-K: remaining production life of more "
    "than 20 years"
)

BIG_FOOT_FACTS = {
    "id": "big_foot",
    "name": "Big Foot",
    "operator": "Chevron",
    "region_block": "Walker Ridge 29 (G16942)",
    "basin": "US Gulf of Mexico",
    "host_type": "Extended Tension-Leg Platform (eTLP)",
    "play": "Wilcox / Lower Tertiary",
    "water_depth_ft": 5200,
    "status": "producing",
    "current_phase": "operate",
    "capex_bn_usd": 5.2,
    "plateau_mbopd": 75,
    "gor_scf": 1100,
    "opex_boe": 15.0,
    "working_interest": [
        {"name": "Chevron", "wi": 60, "operator": True},
        {"name": "Equinor", "wi": 27.5},
        {"name": "Marubeni Oil & Gas", "wi": 12.5},
    ],
    "gates": {
        "discovery_year": 2006,
        "fid_year": 2010,
        "incident": {"year": 2015, "label": "Tendon incident"},
        "first_oil": "2018-11",
        "data_through": "2024-12",
        "projected_cop_year": 2053,
    },
    "sources": [
        "config/analysis/lower_tertiary/fields/big_foot.yml",
        "Chevron public disclosures",
        "BSEE",
        BIG_FOOT_COP_SOURCE,
    ],
    "provenance": (
        "Data: big_foot.yml + Chevron public disclosures + BSEE "
        "(dates to be reconciled in #375) · Projected COP 2053 = first oil "
        "2018 + Chevron's projected production life of 35 years"
    ),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument(
        "--reference-date",
        help="Explicit YYYY-MM-DD marker date; otherwise use the legacy reference year",
    )
    args = ap.parse_args()
    try:
        reference_marker(args.reference_date, fallback_year=REFERENCE_YEAR)
    except ValueError as error:
        ap.error(str(error))

    facts = (
        [BIG_FOOT_FACTS]
        if (args.self_test or not FACTS.exists())
        else json.loads(FACTS.read_text(encoding="utf-8"))
    )
    # Phase-norm chips (issue #848): attach per-field vs-norm strip data when
    # the norms contract exists (build_phase_norms.py writes it). Posters stay
    # buildable without it — the template hides the strip when norms is empty.
    norms_chips = {}
    norms_path = HERE / "_norms.json"
    if norms_path.exists():
        norms_chips = json.loads(norms_path.read_text(encoding="utf-8")).get(
            "chips", {}
        )

    # Field-performance stats (issue #756): attach the per-field BSEE
    # life-to-date contract when present. Only the 7 producing fields have a
    # record; None makes the template hide the card (honesty-gated).
    perf_fields = {}
    perf_path = HERE / "_performance.json"
    if perf_path.exists():
        perf_fields = json.loads(perf_path.read_text(encoding="utf-8")).get(
            "fields", {}
        )

    lease_ids = [
        f["id"]
        for f in facts
        if (registered := FIELDS_REGISTRY.by_id(f["id"])) and registered.leases
    ]
    leases = (
        build_lease_payload(_LEASE_SNAPSHOT, _REGISTRY_PATH, lease_ids)
        if lease_ids
        else None
    )
    fields = []
    for f in facts:
        field = facts_to_field(
            f,
            reference_date=args.reference_date,
            lease_panel=leases["fields"].get(f["id"]) if leases else None,
        )
        field["norms"] = norms_chips.get(f["id"], [])
        field["performance"] = perf_fields.get(f["id"])
        fields.append(field)

    if leases:
        (HERE / "_leases.json").write_text(
            json.dumps(leases, allow_nan=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    for field in fields:
        out = HERE / f"{field['id']}_lifecycle.html"
        out.write_text(render(field), encoding="utf-8", newline="\n")
        print(
            f"  wrote {out.name}  ({field['statusLabel']}, "
            f"phase={field['currentPhase']}, gates={len(field['gates'])})"
        )
    (HERE / "index.html").write_text(
        build_index(fields), encoding="utf-8", newline="\n"
    )
    print(f"  wrote index.html  ({len(fields)} fields)")

    # Explorer sidecar (issue #946): the SAME post-enrichment payloads the
    # posters embed (facts_to_field + norms + performance), keyed by id, plus
    # the wells contract verbatim — one fetch for the field-atlas shell.
    # Hrefs inside are lifecycle/-relative by contract; consumers outside
    # lifecycle/ must rebase against ../lifecycle/ (link-graph gate enforces).
    wells_contract = {}
    wells_facts = HERE / "wells" / "_wells.json"
    if wells_facts.exists():
        wells_contract = json.loads(wells_facts.read_text(encoding="utf-8"))
    (HERE / "_explorer.json").write_text(
        json.dumps(
            {
                "meta": {
                    "generated_by": "scripts/lower_tertiary/build_lifecycle_posters.py",
                    "issue": 946,
                },
                "fields": {fl["id"]: fl for fl in fields},
                "wells": wells_contract,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"  wrote _explorer.json  ({len(fields)} fields)")


if __name__ == "__main__":
    main()
