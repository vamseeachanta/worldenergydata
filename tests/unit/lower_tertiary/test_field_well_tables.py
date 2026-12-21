"""Per-field well tables and the field-grouped wells index (#758).

Synthetic facts check the grouping and cell rules; the committed pages are
checked against the builder so they cannot drift from ``_wells.json``.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
WELLS_DIR = REPO / "reports/lower_tertiary/lifecycle/wells"


def _load():
    spec = importlib.util.spec_from_file_location(
        "field_well_tables_test",
        REPO / "scripts/lower_tertiary/build_well_timelines.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def builder():
    return _load()


def _well(field_id, slot, **kw):
    base = {
        "api": f"API-{slot}",
        "slot": slot,
        "field_id": field_id,
        "spud_date": "2020-01-15",
        "td_date": "2020-03-01",
        "drilling_rig_days": 40,
        "completion_rig_days": 60,
        "first_oil": "2021-06-01",
        "workovers": [],
        "cum_oil_mmbbl": 1.5,
        "status": "producing",
    }
    base.update(kw)
    return base


DATA = {
    "fields": {
        "zeta": {"display_name": "Zeta <A&B>", "block": "Block 1"},
        "alpha": {"display_name": "Alpha", "operator": "Op"},
    },
    "wells": [
        _well("zeta", "Z2", spud_date="2019-05-01", cum_oil_mmbbl=9.0),
        _well("alpha", "A1"),
        _well("zeta", "Z1", spud_date="2018-01-01"),
        _well(
            "alpha",
            "A2",
            spud_date=None,
            td_date=None,
            drilling_rig_days=0,
            completion_rig_days=0,
            cum_oil_mmbbl=None,
            workovers=[
                {"date": "2022-01-01", "type": "Recompletion"},
                {"date": "2023-01-01", "type": "Sidetrack"},
                {"date": "2024-01-01", "type": "Temporary abandonment"},
                {"date": "2025-01-01", "type": "Plug & abandon"},
            ],
        ),
    ],
}


def test_wells_grouped_by_field_in_name_order(builder):
    groups = builder.wells_by_field(DATA)
    assert list(groups) == ["alpha", "zeta"]
    assert [w["slot"] for w in groups["zeta"]] == ["Z2", "Z1"]


def test_unknown_field_fails_closed(builder):
    bad = {"fields": {}, "wells": [_well("ghost", "G1")]}
    with pytest.raises(ValueError, match="ghost"):
        builder.wells_by_field(bad)


def test_missing_and_zero_values_show_a_dash_not_zero(builder):
    gap = DATA["wells"][3]
    for key in ("spud_date", "td_date", "drilling_rig_days", "completion_rig_days"):
        assert builder.table_cell(gap, key) == builder.MISSING
    assert builder.table_cell(gap, "cum_oil_mmbbl") == builder.MISSING
    assert builder.table_cell(gap, "workovers") == "2"
    full = DATA["wells"][1]
    assert builder.table_cell(full, "drilling_rig_days") == "40"
    assert builder.table_cell(full, "spud_date") == "Jan 2020"
    assert builder.table_cell(full, "workovers") == "0"


def test_field_table_rows_links_and_escaping(builder):
    html = builder.build_field_table(
        "zeta", DATA["fields"]["zeta"], builder.wells_by_field(DATA)["zeta"]
    )
    assert "Zeta &lt;A&amp;B&gt; wells" in html
    assert "<A&B>" not in html
    assert html.count("<tr><td>") == 2
    # Sorted by spud date: Z1 (2018) before Z2 (2019).
    assert html.index('href="zeta_Z1_well.html"') < html.index(
        'href="zeta_Z2_well.html"'
    )
    assert 'href="../zeta_lifecycle.html"' in html  # breadcrumb to the field page
    assert 'href="index.html"' in html


def test_index_groups_wells_and_links_each_field_table(builder):
    html = builder.build_index(DATA)
    for fid in DATA["fields"]:
        assert f'href="{fid}_wells.html"' in html
        assert f'id="{fid}"' in html
    for w in DATA["wells"]:
        assert f'href="{w["field_id"]}_{w["slot"]}_well.html"' in html
    assert html.index('id="alpha"') < html.index('id="zeta"')


def test_committed_pages_match_the_facts(builder):
    facts = json.loads((WELLS_DIR / "_wells.json").read_text(encoding="utf-8"))
    assert (WELLS_DIR / "index.html").read_text(
        encoding="utf-8"
    ) == builder.build_index(facts)
    groups = builder.wells_by_field(facts)
    for fid, wells in groups.items():
        page = WELLS_DIR / builder.field_table_file(fid)
        assert page.read_text(encoding="utf-8") == builder.build_field_table(
            fid, facts["fields"][fid], wells
        ), f"{page.name} is stale; run build_well_timelines.py --tables-only"
    assert sum(len(w) for w in groups.values()) == len(facts["wells"])


def test_field_posters_link_their_own_well_table():
    for page in (REPO / "reports/lower_tertiary/lifecycle").glob("*_lifecycle.html"):
        fid = page.name.removesuffix("_lifecycle.html")
        text = page.read_text(encoding="utf-8")
        assert '"wellsHref": "wells/"' not in text, page.name
        if f'"wellsHref": "wells/{fid}_wells.html"' in text:
            assert (WELLS_DIR / f"{fid}_wells.html").exists()
