"""Synthetic date-to-payload contracts for lifecycle posters (issue #738).

Hand calculation: discovery 2020 to FID 2022 takes two years; FID 2022
to first oil 2025 takes three. July's midpoint is 6.5 of twelve months,
or 13/24 of a year. Applying that offset to all gates preserves both spans.
No published field facts or engineering-overlay template are loaded here.
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import re
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from worldenergydata.common import fields_registry

PROJECT_ROOT = Path(__file__).resolve().parents[3]
BUILDER_PATH = PROJECT_ROOT / "scripts/lower_tertiary/build_lifecycle_posters.py"

# Literal expectations from the synthetic years and hand calculation above.
DISCOVERY = {
    "year": 2020,
    "phase": "explore",
    "lab": "Discovery",
    "dt": "2020",
    "kind": "primary",
    "row": 0,
}
FID = {
    "year": 2022,
    "phase": "define",
    "lab": "FID / Sanction",
    "dt": "2022",
    "kind": "primary",
    "row": 0,
}
FIRST_OIL = {
    "year": 2025,
    "phase": "operate",
    "lab": "First oil",
    "dt": "2025",
    "kind": "now",
    "row": 0,
}
DISCOVERY_TO_FID = {
    "from": 2020,
    "to": 2022,
    "txt": "Discovery→FID ~2 yr",
    "row": 0,
}
FID_TO_FIRST_OIL = {
    "from": 2022,
    "to": 2025,
    "txt": "FID→first oil ~3 yr",
    "row": 0,
}


@pytest.fixture
def builder(monkeypatch, tmp_path):
    """Redirect import-time and runtime data paths before loading the builder."""
    registry_field = SimpleNamespace(
        surfaces={}, leases=(), area_blocks=(), bsee_block_note="", fdp_slug=""
    )
    registry = SimpleNamespace(
        by_id=lambda field_id: registry_field if field_id == "synthetic" else None
    )
    monkeypatch.setattr(fields_registry, "load_fields", lambda: registry)
    # The loader still reads production code, while __file__ redirects its data
    # roots, including import-time lease/decommissioning reads, to empty folders.
    # syspath_prepend also restores the builder's sys.path edits on teardown.
    monkeypatch.syspath_prepend(str(PROJECT_ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("gate_payload_builder", BUILDER_PATH)
    module = importlib.util.module_from_spec(spec)
    module.__file__ = str(tmp_path / "scripts/lower_tertiary" / BUILDER_PATH.name)
    spec.loader.exec_module(module)

    monkeypatch.setattr(module, "_architecture_for", lambda field_id: {})
    # Timeline-only fixtures have no borehole dataset. Production builds require it.
    monkeypatch.setattr(module, "_well_plugging", lambda: {})
    monkeypatch.setattr(module, "classify_tree_type", lambda host: (None, None))
    monkeypatch.setattr(module, "classify_hpht", lambda reservoir: {})
    monkeypatch.setattr(module, "classify_decommissioning", lambda *args: {})
    monkeypatch.setattr(module, "build_landman", lambda *args: {})
    monkeypatch.setattr(module, "build_concept", lambda **kwargs: {})
    monkeypatch.setattr(module.site_nav, "inject_for", lambda html, *args: html)
    module.TEMPLATE.parent.mkdir(parents=True)
    module.TEMPLATE.write_text(
        "<script>\nconst FIELD = __FIELD_JSON__;\n</script>\n", encoding="utf-8"
    )
    return module


@pytest.fixture
def facts():
    return {
        "id": "synthetic",
        "name": "Synthetic field",
        "status": "execution",
        "current_phase": "execute",
        "working_interest": [],
        "gates": {"discovery_year": 2020, "fid_year": 2022, "first_oil": 2025},
    }


@pytest.mark.parametrize("date_format", ["year-number", "year-string", "year-month"])
def test_gate_spans_match_hand_dates(builder, facts, date_format):
    if date_format == "year-string":
        facts["gates"] = {
            "discovery_year": "2020",
            "fid_year": "2022",
            "first_oil": "2025",
        }
    elif date_format == "year-month":
        facts["gates"] = {
            "discovery_year": "2020-07",
            "fid_year": "2022-07",
            "first_oil": "2025-07",
        }
    original = deepcopy(facts)

    field = builder.facts_to_field(facts)

    expected_gates = deepcopy([DISCOVERY, FID, FIRST_OIL])
    expected_spans = deepcopy([DISCOVERY_TO_FID, FID_TO_FIRST_OIL])
    # Axis 2015-2045. Midpoints 2021 and 2023.5 sit at 3 + 6/30 x 94 = 21.8 %
    # and 3 + 8.5/30 x 94 = 29.63 %, 59.5 px apart on the 760 px track; two
    # 19-character labels need (19 x 6.2 + 12) + 8 = 137.8 px, so the second
    # drops to row 1. (Month form shifts both by the same 13/24 yr.)
    expected_spans[1]["row"] = 1
    # Flags on the same axis: 2020, 2022 and 2025 sit at 18.67 %, 24.93 % and
    # 34.33 % = 141.9, 189.5 and 260.9 px. "Discovery" (9 x 7.2 = 64.8 px) and
    # "FID / Sanction" (14 x 7.2 = 100.8 px) need 32.4 + 50.4 + 8 = 90.8 px but
    # are 47.6 apart, so FID rises to row 1; "First oil" is 119.1 px from
    # Discovery (72.8 needed) and stays on row 0.
    expected_gates[1]["row"] = 1
    if date_format == "year-month":
        # Independent midpoint arithmetic, with twelve months per year.
        for gate, date in zip(expected_gates, ["2020-07", "2022-07", "Jul 2025"]):
            gate["year"] += 13 / 24
            gate["dt"] = date
        for span in expected_spans:
            span["from"] += 13 / 24
            span["to"] += 13 / 24
    assert field["gates"] == expected_gates
    assert field["spans"] == expected_spans
    assert facts == original


@pytest.mark.parametrize("missing_form", ["omitted", "null"])
@pytest.mark.parametrize(
    "present, expected_gates, expected_spans",
    [
        ((), [], []),
        (("discovery_year",), [DISCOVERY], []),
        (("fid_year",), [FID], []),
        (("first_oil",), [FIRST_OIL], []),
        # Axis 2015-2035: 2020 and 2022 sit 71.4 px apart, 90.8 needed.
        (
            ("discovery_year", "fid_year"),
            [DISCOVERY, {**FID, "row": 1}],
            [DISCOVERY_TO_FID],
        ),
        # Axis 2020-2045: 2022 and 2025 sit 85.7 px apart, 90.8 needed.
        (
            ("fid_year", "first_oil"),
            [FID, {**FIRST_OIL, "row": 1}],
            [FID_TO_FIRST_OIL],
        ),
        (("discovery_year", "first_oil"), [DISCOVERY, FIRST_OIL], []),
    ],
)
def test_missing_gates_are_not_invented(
    builder, facts, missing_form, present, expected_gates, expected_spans
):
    facts["gates"] = {
        key: value if key in present else None
        for key, value in facts["gates"].items()
        if key in present or missing_form == "null"
    }
    if not present and missing_form == "omitted":
        del facts["gates"]
    original = deepcopy(facts)

    field = builder.facts_to_field(facts)

    assert field["gates"] == expected_gates
    assert field["spans"] == expected_spans
    assert facts == original


@pytest.mark.parametrize(
    "dates, expected_dates, expected_years",
    [
        (("2020", "2022", "2025"), ["2020", "2022", "2025"], [2020, 2022, 2025]),
        (
            ("2020-07", "2022-07", "2025-07"),
            ["2020-07", "2022-07", "Jul 2025"],
            [2020 + 13 / 24, 2022 + 13 / 24, 2025 + 13 / 24],
        ),
        (
            ("2020", "2022-07", "2025"),
            ["2020", "2022-07", "2025"],
            [2020, 2022 + 13 / 24, 2025],
        ),
    ],
)
def test_render_preserves_gate_payload(
    builder, facts, dates, expected_dates, expected_years
):
    facts["gates"] = dict(zip(("discovery_year", "fid_year", "first_oil"), dates))
    original = deepcopy(facts)
    field = builder.facts_to_field(facts)
    field_before_render = deepcopy(field)

    html = builder.render(field)

    assert "__FIELD_JSON__" not in html
    embedded = re.search(r"const FIELD = (\{.*?\n\});", html, re.DOTALL)
    assert embedded is not None
    payload = json.loads(embedded.group(1))
    assert payload == field_before_render
    assert [gate["dt"] for gate in payload["gates"]] == expected_dates
    assert [gate["year"] for gate in payload["gates"]] == expected_years
    assert field == field_before_render
    assert facts == original


# --- Projected COP gate on the Abandon stage (issue #770) ---
# COP was used only to end the timeline and size the Operating life span;
# these cases pin the Abandon gate and the date inputs the parser refuses.
COP_GATE = {
    "year": 2038,
    "phase": "abandon",
    "lab": "Projected COP",
    "dt": "2038",
    "kind": "sec",
    "row": 0,
}


@pytest.mark.parametrize("cop", [2038, "2038", np.int32(2038), np.int64(2038)])
def test_projected_cop_adds_abandon_gate(builder, facts, cop):
    facts["gates"]["projected_cop_year"] = cop
    original = deepcopy(facts)

    field = builder.facts_to_field(facts)

    assert field["gates"][-1] == COP_GATE
    assert [g["phase"] for g in field["gates"]].count("abandon") == 1
    # Timeline still ends at COP; 2038 rounds up to the 5-year grid (2040).
    assert field["axis"]["end"] == 2040
    assert facts == original


def test_projected_cop_year_month_uses_mid_month(builder, facts):
    facts["gates"]["projected_cop_year"] = "2038-07"

    gate = builder.facts_to_field(facts)["gates"][-1]

    # July midpoint: 2038 + 6.5 / 12 = 2038 + 13/24.
    assert gate == {**COP_GATE, "year": 2038 + 13 / 24, "dt": "2038-07"}


@pytest.mark.parametrize("missing_form", ["omitted", "null"])
def test_no_cop_means_no_abandon_gate(builder, facts, missing_form):
    if missing_form == "null":
        facts["gates"]["projected_cop_year"] = None

    field = builder.facts_to_field(facts)

    assert all(g["phase"] != "abandon" for g in field["gates"])


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(True),
        float("nan"),
        2038.0,
        2038 + 0j,
        dt.datetime(2038, 1, 1),
        dt.date(2038, 1, 1),
        dt.timedelta(days=1),
        np.timedelta64(2038, "Y"),  # subclasses np.signedinteger
        np.timedelta64(2038),
        np.datetime64("2038"),
        np.float64("nan"),
        np.ma.masked,
        "",
        "20x8",
        "2038-13",
        "2038-00",
        "2038-07-15",
        " 2038",
    ],
    ids=repr,
)
def test_malformed_gate_dates_are_refused(builder, facts, bad):
    facts["gates"]["projected_cop_year"] = bad

    with pytest.raises(ValueError, match="gate date"):
        builder.facts_to_field(facts)


@pytest.mark.parametrize("key", ["discovery_year", "fid_year", "first_oil"])
def test_other_gates_refuse_booleans_too(builder, facts, key):
    facts["gates"][key] = True

    with pytest.raises(ValueError, match="gate date"):
        builder.facts_to_field(facts)


def test_published_big_foot_cop_matches_its_source(builder, facts):
    """Pin Big Foot's published COP to the operator's stated field life.

    Chevron's first-oil release (Nov 2018, as reported by Offshore and OGJ)
    gives a projected production life of 35 years: 2018 + 35 = 2053.
    Chevron's FY2025 10-K gives a remaining life of more than 20 years from
    end-2025, i.e. past 2045; 2053 satisfies that and 2038 did not.
    """
    published = json.loads(
        (PROJECT_ROOT / "reports/lower_tertiary/lifecycle/_facts.json").read_text(
            encoding="utf-8"
        )
    )
    big_foot = next(f for f in published if f["id"] == "big_foot")
    for record in (big_foot, builder.BIG_FOOT_FACTS):
        cop = record["gates"]["projected_cop_year"]
        assert cop == 2018 + 35
        assert cop > 2025 + 20
        assert any("35 years" in s for s in record["sources"])

    # Big Foot's published gates on the synthetic (registry-free) record.
    facts["gates"] = deepcopy(big_foot["gates"])
    field = builder.facts_to_field(facts)
    gate = next(g for g in field["gates"] if g["phase"] == "abandon")
    assert (gate["year"], gate["dt"]) == (2053, "2053")
    # Axis: 2053 rounds up to the 5-year grid, 2055.
    assert (field["axis"]["start"], field["axis"]["end"]) == (2000, 2055)
    # Operating life: 2053 - (2018 + 10.5/12) = 34.125, shown as ~34 yr.
    assert any(s["txt"].startswith("Operating life ~34 yr") for s in field["spans"])


def _label_box(builder, field, span):
    """Pixel centre and half-width of a span label on the narrowest track."""
    start, end = field["axis"]["start"], field["axis"]["end"]
    mid = 3 + (((span["from"] + span["to"]) / 2 - start) / (end - start)) * 94
    half = (len(span["txt"]) * builder.SPAN_CHAR_PX + builder.SPAN_PAD_PX) / 2
    return mid / 100 * builder.TL_MIN_PX, half


def test_big_foot_span_labels_do_not_overprint(builder, facts):
    """Second read, round 2: on axis 2000-2055 Big Foot's first two labels
    collide. Midpoints 2008 and 2014.4375 sit at 16.67 % and 27.67 %, 83.6 px
    apart at 760 px; 19 + 33 characters need (129.8 + 216.6) / 2 + 8 = 181.2 px.
    So "FID→first oil" drops to row 1; "Operating life" (64.4 %) stays on row 0.
    """
    published = json.loads(
        (PROJECT_ROOT / "reports/lower_tertiary/lifecycle/_facts.json").read_text(
            encoding="utf-8"
        )
    )
    big_foot = next(f for f in published if f["id"] == "big_foot")
    facts["gates"] = deepcopy(big_foot["gates"])
    field = builder.facts_to_field(facts)
    assert [(s["txt"], s["row"]) for s in field["spans"]] == [
        ("Discovery→FID ~4 yr", 0),
        ("FID→first oil ~9 yr (incl. delay)", 1),
        ("Operating life ~34 yr proj.", 0),
    ]


def test_published_span_labels_in_one_row_never_overlap(builder):
    """Every published record: labels sharing a row clear each other."""
    published = json.loads(
        (PROJECT_ROOT / "reports/lower_tertiary/lifecycle/_facts.json").read_text(
            encoding="utf-8"
        )
    )
    for record in published:
        rec = {**record, "id": "synthetic"}
        field = builder.facts_to_field(rec)
        spans = field["spans"]
        for i, a in enumerate(spans):
            for b in spans[i + 1 :]:
                if a["row"] != b["row"]:
                    continue
                (ca, ha), (cb, hb) = (_label_box(builder, field, s) for s in (a, b))
                assert abs(ca - cb) >= ha + hb + builder.SPAN_GAP_PX, record["id"]


def _flag_box(builder, field, gate):
    """Pixel centre and half-width of a gate flag on the narrowest track."""
    start, end = field["axis"]["start"], field["axis"]["end"]
    mid = 3 + ((gate["year"] - start) / (end - start)) * 94
    width = max(
        len(gate["lab"]) * builder.FLAG_CHAR_PX,
        len(gate["dt"]) * builder.FLAG_DT_CHAR_PX,
    )
    return mid / 100 * builder.TL_MIN_PX, min(width, builder.FLAG_BOX_PX) / 2


def test_big_foot_flag_titles_do_not_overprint(builder, facts):
    """Second read, round 3: on axis 2000-2055 the first four flag titles ran
    together at 760 px. Gates 2006, 2010, 2015, 2018.875, 2026.5 (reference)
    and 2053 sit at 100.7, 152.7, 217.6, 268.0, 367.0 and 711.2 px.
    Discovery-FID: 52.0 apart, 32.4 + 50.4 + 8 = 90.8 needed -> FID row 1.
    Tendon incident (15 x 7.2 = 108 px) is 116.9 from Discovery, 94.4 needed
    -> row 0. First oil is 50.3 from Tendon (94.4 needed) but 115.3 from FID
    (90.8 needed) -> row 1. Reference year is 149.4 from Tendon, 112.4 needed
    -> row 0; COP is far from all -> row 0.
    """
    published = json.loads(
        (PROJECT_ROOT / "reports/lower_tertiary/lifecycle/_facts.json").read_text(
            encoding="utf-8"
        )
    )
    big_foot = next(f for f in published if f["id"] == "big_foot")
    facts["gates"] = deepcopy(big_foot["gates"])
    facts["status"] = "producing"  # adds the reference-year flag, as published
    field = builder.facts_to_field(facts)
    assert [(g["lab"], g["row"]) for g in field["gates"]] == [
        ("Discovery", 0),
        ("FID / Sanction", 1),
        ("Tendon incident", 0),
        ("First oil", 1),
        ("Reference year", 0),
        ("Projected COP", 0),
    ]


def test_published_flag_titles_in_one_row_never_overlap(builder):
    """Every published record: flags sharing a row clear each other."""
    published = json.loads(
        (PROJECT_ROOT / "reports/lower_tertiary/lifecycle/_facts.json").read_text(
            encoding="utf-8"
        )
    )
    for record in published:
        rec = {**record, "id": "synthetic"}
        field = builder.facts_to_field(rec)
        gates = field["gates"]
        for i, a in enumerate(gates):
            for b in gates[i + 1 :]:
                if a["row"] != b["row"]:
                    continue
                (ca, ha), (cb, hb) = (_flag_box(builder, field, g) for g in (a, b))
                assert abs(ca - cb) >= ha + hb + builder.FLAG_GAP_PX, record["id"]


def _gate(year, lab="Gate", dt="2020"):
    return {"year": year, "lab": lab, "dt": dt}


@pytest.mark.parametrize(
    "gates, rows",
    [
        ([], []),
        ([_gate(2020)], [0]),
        # Three on one year stack; first, middle and last all placed.
        ([_gate(2020), _gate(2020), _gate(2020)], [0, 1, 2]),
        # Out of year order: placement is by year, output keeps input order.
        ([_gate(2030), _gate(2020), _gate(2020.1)], [0, 0, 1]),
        # NumPy integer year (int32) is placed like an int.
        ([_gate(np.int32(2020)), _gate(2040)], [0, 0]),
        # A title wider than the 128 px box wraps, so the box caps the width:
        # 64 + 64 + 8 = 136 px needed. On a 2000-2050 axis a year is
        # 0.94 x 760 / 50 = 14.288 px: 10 years = 142.9 px, 9 years = 128.6.
        ([_gate(2020, "x" * 40), _gate(2030, "y" * 40)], [0, 0]),
        ([_gate(2020, "x" * 40), _gate(2029, "y" * 40)], [0, 1]),
    ],
)
def test_flag_rows_edge_cases(builder, gates, rows):
    before = deepcopy(gates)
    placed = builder._assign_flag_rows(gates, 2000, 2050)
    assert [g["row"] for g in placed] == rows
    assert gates == before
