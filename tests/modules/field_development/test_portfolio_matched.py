# ABOUTME: Tests for the BSEE-matched FDP portfolio builder.
# ABOUTME: Issue #567 — crosswalk→FieldConcept mapping, probe integrity, match rate.
"""Tests for ``worldenergydata.field_development.portfolio_matched``.

Covers the pure mapping logic (crosswalk row → :class:`FieldConcept`), the
probe-stripping that keeps the recommendation engine blind to the answer, and the
top-1 match-rate aggregation — without rendering any HTML.
"""

from __future__ import annotations

import numpy as np
import pytest

from worldenergydata.field_development import ConceptType, FieldConcept
from worldenergydata.field_development.portfolio_matched import (
    CrosswalkMatch,
    PortfolioRow,
    build_portfolio,
    load_matched_crosswalk,
    probe_of,
    summarize,
    to_concept_from_crosswalk,
    top_recommendation,
)
from worldenergydata.private_data import PrivateDataMissing


def _match(name="Synthetic Alpha", concept=ConceptType.TLP):
    return CrosswalkMatch(
        og_field_name=name,
        block="Green Canyon 254",
        bsee_block_code="GC254",
        host_concept=concept,
        operator="Synthetic operator",
    )


# --------------------------------------------------------------------------- #
# Crosswalk loading
# --------------------------------------------------------------------------- #
def test_default_matched_crosswalk_is_withheld(missing_private_data):
    with pytest.raises(PrivateDataMissing):
        load_matched_crosswalk()


@pytest.mark.parametrize("argument", ["crosswalk_path", "fields_path"])
def test_invalid_portfolio_paths_rejected_before_loading(argument):
    for invalid in (
        False,
        np.bool_(True),
        np.int32(1),
        np.ma.masked,
        np.nan,
        np.timedelta64(1, "D"),
        np.datetime64("2020-01-01"),
        1j,
        "  ",
    ):
        with pytest.raises(ValueError, match="CSV path"):
            build_portfolio(**{argument: invalid})


# --------------------------------------------------------------------------- #
# Mapping: crosswalk row -> FieldConcept
# --------------------------------------------------------------------------- #
def test_to_concept_carries_actual_concept_and_inputs():
    base = FieldConcept(
        name="Synthetic Alpha",
        region="US",
        water_depth_m=1234.0,
    )
    c = to_concept_from_crosswalk(_match(), base=base)
    assert c.name == "Synthetic Alpha"
    assert c.concept_type == ConceptType.TLP  # the actual/as-built concept
    assert c.operator == "Synthetic operator"
    assert c.region == "US"
    assert c.water_depth_m == 1234.0


def test_to_concept_without_base_has_no_depth():
    c = to_concept_from_crosswalk(_match(), base=None)
    assert c.water_depth_m is None
    assert c.concept_type == ConceptType.TLP


def test_to_concept_no_host_concept_is_none():
    c = to_concept_from_crosswalk(_match(concept=None), base=None)
    assert c.concept_type is None


# --------------------------------------------------------------------------- #
# Probe integrity — the engine must not see the answer
# --------------------------------------------------------------------------- #
def test_probe_strips_concept_type_and_operator():
    c = FieldConcept(
        name="x",
        water_depth_m=1500.0,
        concept_type=ConceptType.SPAR,
        operator="Acme",
    )
    p = probe_of(c)
    assert p.concept_type is None
    assert p.operator is None
    # Inputs the engine is allowed to see survive.
    assert p.water_depth_m == 1500.0


def test_recommendation_is_blind_to_the_actual_concept():
    # Same inputs, different (or absent) actual concept must yield the same pick:
    # proves the engine never reads concept_type.
    base = dict(name="x", region="US", water_depth_m=1500.0)
    as_spar = FieldConcept(concept_type=ConceptType.SPAR, **base)
    as_fpso = FieldConcept(concept_type=ConceptType.FPSO, **base)
    as_none = FieldConcept(**base)
    assert (
        top_recommendation(as_spar)
        == top_recommendation(as_fpso)
        == top_recommendation(as_none)
    )


def test_satellite_label_does_not_supply_portfolio_inputs(tmp_path, monkeypatch):
    from tests.modules.field_development.test_host_enrichment import _registry
    from worldenergydata.field_development import host_enrichment
    from worldenergydata.field_development.calibration import backtest_fields

    monkeypatch.setattr(host_enrichment, "load_host_registry", _registry)
    crosswalk = tmp_path / "crosswalk.csv"
    crosswalk.write_text(
        "og_field_name,matched,host_concept\nSynthetic Satellite,1,spar\n"
    )
    fields = tmp_path / "fields.csv"
    fields.write_text(
        "FIELD_NAME,COUNTRY,WATER_DEPTH_M\nSynthetic Satellite,Gulf of Mexico,1000\n"
    )

    rows = build_portfolio(crosswalk, fields)
    (row,) = rows
    assert row.actual == ConceptType.SUBSEA_TIEBACK
    baseline = to_concept_from_crosswalk(row.match, base=row.concept)
    report = backtest_fields([baseline], enrich=True)
    assert report.n == 1
    assert summarize(rows)["top1_match_rate"] == report.top1_acc == 0.0
    assert row.concept.distance_to_host_km is None
    assert row.concept.host_spare_capacity is None
    assert row.concept.num_wells is None


@pytest.mark.parametrize(
    "country,code,expected",
    [
        ("US", "AC903", ConceptType.SUBSEA_TIEBACK),
        ("US", "", ConceptType.TLP),
        ("US", "XX903", ConceptType.TLP),
        ("US", "AC903?", ConceptType.TLP),
        ("Angola", "AC903", ConceptType.TLP),
    ],
)
def test_gulf_block_evidence_for_satellite_correction(
    tmp_path, monkeypatch, country, code, expected
):
    from tests.modules.field_development.test_host_enrichment import _registry
    from worldenergydata.field_development import host_enrichment
    from worldenergydata.field_development.development_comparison import (
        canonical_fields,
    )

    monkeypatch.setattr(host_enrichment, "load_host_registry", _registry)
    crosswalk = tmp_path / "crosswalk.csv"
    crosswalk.write_text(
        "og_field_name,matched,block,bsee_block_code,host_concept\n"
        f"Synthetic Satellite,1,Alaminos Canyon 903,{code},tlp\n"
    )
    fields = tmp_path / "fields.csv"
    fields.write_text(
        "FIELD_NAME,COUNTRY,WATER_DEPTH_M,US_GOM_FLAG,RESERVE_TYPE\n"
        f"Synthetic Satellite,{country},1000,Y,Oil\n"
    )
    rows = build_portfolio(crosswalk, fields)
    (row,) = rows
    assert row.actual == expected
    assert row.concept.distance_to_host_km is None
    assert row.concept.host_spare_capacity is None
    assert row.concept.num_wells is None
    if expected == ConceptType.SUBSEA_TIEBACK:
        (record,) = canonical_fields(rows)
        assert record["region"] == "US Gulf of Mexico"
        assert record["tree_type"] == "wet"
        assert row.recommended == ConceptType.TLP
        summary = summarize(rows)
        assert summary["n_with_actual"] == 1
        assert summary["n_matched"] == summary["top1_match_rate"] == 0


# --------------------------------------------------------------------------- #
# Aggregation
# --------------------------------------------------------------------------- #
def test_summarize_match_rate_counts_only_known_actuals():
    rows = [
        # actual == recommended -> match
        PortfolioRow(
            concept=FieldConcept(name="a", concept_type=ConceptType.SPAR),
            match=_match("a", ConceptType.SPAR),
            recommended=ConceptType.SPAR,
        ),
        # actual != recommended -> miss
        PortfolioRow(
            concept=FieldConcept(name="b", concept_type=ConceptType.FPSO),
            match=_match("b", ConceptType.FPSO),
            recommended=ConceptType.SPAR,
        ),
        # no actual -> excluded from the denominator
        PortfolioRow(
            concept=FieldConcept(name="c"),
            match=_match("c", None),
            recommended=ConceptType.SPAR,
        ),
    ]
    s = summarize(rows)
    assert s["n_total"] == 3
    assert s["n_with_actual"] == 2
    assert s["n_matched"] == 1
    assert s["top1_match_rate"] == 0.5
    # per-field record shape
    rec = {r["name"]: r for r in s["fields"]}
    assert rec["a"]["actual"] == "spar" and rec["a"]["match"] is True
    assert rec["b"]["match"] is False
    assert rec["c"]["actual"] is None and rec["c"]["match"] is None


def test_portfolio_row_is_match_property():
    r = PortfolioRow(
        concept=FieldConcept(name="a", concept_type=ConceptType.SPAR),
        match=_match("a", ConceptType.SPAR),
        recommended=ConceptType.SPAR,
    )
    assert r.is_match is True
    r_none = PortfolioRow(
        concept=FieldConcept(name="a"),
        match=_match("a", None),
        recommended=ConceptType.SPAR,
    )
    assert r_none.is_match is None


# --------------------------------------------------------------------------- #
# End-to-end build over the real curated data
# --------------------------------------------------------------------------- #
def test_default_portfolio_matches_curated_crosswalk():
    try:
        rows = build_portfolio()
    except PrivateDataMissing as exc:
        pytest.skip(str(exc))
    assert [row.match for row in rows] == load_matched_crosswalk()
