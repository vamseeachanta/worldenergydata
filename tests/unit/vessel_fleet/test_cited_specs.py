"""Cited draft, displacement and water-depth rating for named floating rigs (digitalmodel #4872)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from worldenergydata.vessel_fleet import cited_specs


@pytest.fixture(scope="module")
def table():
    return cited_specs.load()


def test_committed_table_matches_a_fresh_build(table):
    fresh = cited_specs.build()
    committed = table.copy()
    assert list(committed.columns) == cited_specs.COLUMNS
    assert len(committed) == len(fresh)
    assert (
        committed["VALUE"].astype(float).tolist()
        == fresh["VALUE"].astype(float).tolist()
    )
    assert committed["USED"].tolist() == fresh["USED"].tolist()


def test_every_row_is_cited(table):
    cited_specs.validate(table)
    assert set(table["RIG_TYPE"]) <= set(cited_specs.FLOATING)
    assert (table["SOURCE_SHA256"].str.len().isin([0, 64])).all()


def test_transocean_sheet_values_are_carried(table):
    aquila = table[table["HULL_NAME"] == "Deepwater Aquila"].set_index("FIELD")
    assert aquila.loc["operating_draft_m", "VALUE"] == 12.0
    assert aquila.loc["operating_draft_m", "VALUE_AS_PRINTED"] == "39.4"
    assert aquila.loc["water_depth_rating_ft", "VALUE"] == 12000.0
    assert aquila.loc["water_depth_rating_ft", "SOURCE_URL"].startswith(
        "https://www.deepwater.com/"
    )
    assert aquila.loc["water_depth_rating_ft", "DATE_READ"] == "2026-07-12"


def test_sheet_disagreeing_with_itself_keeps_both_and_uses_none_when_far_apart(table):
    barents = table[
        (table["HULL_NAME"] == "Transocean Barents")
        & (table["FIELD"] == "operating_draft_m")
    ]
    assert sorted(barents["VALUE"].astype(float)) == [22.86, 24.0]
    assert not barents["USED"].any()


def test_rounded_metric_figure_is_used_over_a_conversion_made_here(table):
    invictus = table[
        (table["HULL_NAME"] == "Deepwater Invictus")
        & (table["FIELD"] == "operating_draft_m")
    ]
    assert len(invictus) == 2
    used = invictus[invictus["USED"]]
    assert used["VALUE"].tolist() == [12.0]
    assert used["UNIT_AS_PRINTED"].tolist() == ["m"]


def test_sheet_under_a_former_name_resolves_to_its_hull(table):
    assert "Noble GreatWhite" not in set(table["HULL_NAME"])
    bachmann = table[table["HULL_NAME"] == "Noble Claus Bachmann"]
    assert set(bachmann["SHEET_NAME"]) == {"Noble GreatWhite"}
    assert {"operating_draft_m", "displacement_t", "water_depth_rating_ft"} <= set(
        bachmann["FIELD"]
    )


def test_unlabelled_draft_is_not_an_operating_draft(table):
    don = table[table["HULL_NAME"] == "Stena Don"]
    assert "operating_draft_m" not in set(don["FIELD"])
    assert "draft_condition_not_stated_m" in set(don["FIELD"])


def test_inline_qualifiers_are_kept(table):
    scarabeo = table[
        (table["HULL_NAME"] == "Scarabeo 8")
        & (table["FIELD"] == "water_depth_rating_ft")
    ]
    assert "lower bound" in scarabeo["NOTE"].iloc[0]
    assert scarabeo["CONVERSION"].iloc[0] == "converted from metres by the extraction"


def test_outfitted_rating_is_used_over_designed(table):
    tux = table[
        (table["HULL_NAME"] == "Tungsten Explorer")
        & (table["FIELD"] == "water_depth_rating_ft")
    ]
    assert sorted(tux["VALUE"].astype(float)) == [11000.0, 12000.0]
    assert tux[tux["USED"]]["VALUE"].tolist() == [11000.0]


def test_at_most_one_used_value_per_hull_and_field(table):
    counts = table[table["USED"]].groupby(["HULL_NAME", "FIELD"]).size()
    assert (counts == 1).all()
    wide = cited_specs.used_values(table)
    assert wide["HULL_NAME"].is_unique


def test_load_line_draft_is_not_labelled_operating(tmp_path: Path):
    spec = tmp_path / "spec" / "acme"
    spec.mkdir(parents=True)
    (spec / "manifest.yaml").write_text(
        "retrieved: '2026-07-13'\nfiles:\n  a.pdf:\n    url: https://example.org/a.pdf\n    sha256: ''\n"
    )
    (spec / "extracted_specs.yaml").write_text(
        "vessels:\n"
        "  Acme One:\n"
        "    pdf: a.pdf\n"
        "    rig_type: drillship\n"
        "    specs:\n"
        "      DRAFT_M: 12.0\n"
        "      RAW_DRAFT_OPERATING_FT: 39.4\n"
        "      RAW_DRAFT_LOAD_LINE_FT: 39.4\n"
        "      WATER_DEPTH_RATING_FT: 3000.0  # 914 m\n"
    )
    curated = tmp_path / "curated"
    curated.mkdir()
    pd.DataFrame(columns=["HULL_NAME", "IMO_NUMBER", "OWNER"]).to_csv(
        curated / "rig_hulls.csv", index=False
    )
    built = cited_specs.build(tmp_path / "spec", curated).set_index("FIELD")
    assert "operating_draft_m" not in built.index
    assert "Load-line" in built.loc["draft_condition_not_stated_m", "NOTE"]
    assert built.loc["water_depth_rating_ft", "VALUE_AS_PRINTED"] == "914"
    assert built.loc["water_depth_rating_ft", "DATE_READ"] == "2026-07-13"
