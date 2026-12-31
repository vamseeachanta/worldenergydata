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
        "bad\x00path",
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
        "og_field_name,matched,host_concept,bsee_block_code\nSynthetic Satellite,1,spar,AC903\n"
    )
    fields = tmp_path / "fields.csv"
    fields.write_text(
        "FIELD_NAME,COUNTRY,WATER_DEPTH_M,BLOCK\nSynthetic Satellite,US,1000,AC903\n"
    )

    rows = build_portfolio(crosswalk, fields)
    (row,) = rows
    assert row.actual == ConceptType.SUBSEA_TIEBACK
    assert row.is_scored and row.recommended == ConceptType.TLP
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
        "FIELD_NAME,COUNTRY,WATER_DEPTH_M,US_GOM_FLAG,RESERVE_TYPE,BLOCK\n"
        f"Synthetic Satellite,{country},1000,Y,Oil,Alaminos Canyon 0903\n"
    )
    rows = build_portfolio(crosswalk, fields)
    (row,) = rows
    assert row.actual == expected
    assert row.is_scored == (code != "XX903")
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


@pytest.mark.parametrize(
    "country,block,expected",
    [
        ("US", "Alaminos Canyon 903", ConceptType.SUBSEA_TIEBACK),
        ("Angola", "Alaminos Canyon 903", ConceptType.SPAR),
        ("US", "Green Canyon 903", ConceptType.SPAR),
        ("US", "", ConceptType.SPAR),
        ("Unknown region", "Alaminos Canyon 903", ConceptType.SPAR),
    ],
)
def test_crosswalk_can_identify_satellite_without_joining_measurements(
    tmp_path, monkeypatch, country, block, expected
):
    monkeypatch.setenv("WORLDENERGYDATA_OFFSHORE_ASSETS_DIR", str(tmp_path))
    curated = tmp_path / "curated"
    curated.mkdir()
    (curated / "fields.csv").write_text(
        "FIELD_NAME,COUNTRY,WATER_DEPTH_M,US_GOM_FLAG,RESERVE_TYPE\n"
        f"Synthetic Satellite,{country},1000,Y,Oil\n"
    )
    (curated / "subseaiq_bsee_block_crosswalk.csv").write_text(
        "og_field_name,matched,block,bsee_block_code,host_concept\n"
        f"Synthetic Satellite,1,{block},AC903,spar\n"
    )
    (curated / "subseaiq_hosts.csv").write_text(
        "host_name,host_concept,general_location,bsee_block_key,tieback_fields\n"
        "Synthetic Beta,spar,GOM,AC903,Synthetic Satellite (30)\n"
    )
    [row] = build_portfolio()
    assert row.actual == expected
    assert row.concept.water_depth_m is None
    assert row.recommended is None and row.is_match is None
    assert summarize([row])["n_scored"] == 0


def test_missing_block_cannot_borrow_a_namesakes_country(tmp_path, monkeypatch):
    from tests.modules.field_development.test_host_enrichment import _registry
    from worldenergydata.field_development import host_enrichment

    monkeypatch.setattr(host_enrichment, "load_host_registry", _registry)
    crosswalk = tmp_path / "crosswalk.csv"
    crosswalk.write_text(
        "og_field_name,matched,block,bsee_block_code,host_concept\n"
        "Synthetic Satellite,1,Alaminos Canyon 903,AC903,spar\n"
    )
    fields = tmp_path / "fields.csv"
    fields.write_text(
        "FIELD_NAME,COUNTRY\nSynthetic Satellite,Angola\nSynthetic Satellite,US\n"
    )
    [row] = build_portfolio(crosswalk, fields)
    assert row.concept.region is None
    assert row.actual == ConceptType.SPAR and not row.is_scored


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


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    monkeypatch.setenv("WORLDENERGYDATA_OFFSHORE_ASSETS_DIR", str(tmp_path))
    curated = tmp_path / "curated"
    curated.mkdir()

    def write(fields, matches, satellites=""):
        (curated / "fields.csv").write_text(
            "FIELD_NAME,COUNTRY,BLOCK,WATER_DEPTH_M\n" + fields
        )
        (curated / "subseaiq_bsee_block_crosswalk.csv").write_text(
            "og_field_name,bsee_block_code,host_concept,matched\n" + matches
        )
        (curated / "subseaiq_hosts.csv").write_text(
            f"host_name,host_concept,general_location,tieback_fields\nBravo,tlp,GOM,{satellites}\n"
        )

    return write


def test_portfolio_joins_name_and_normalized_block(catalog, tmp_path, monkeypatch):
    from scripts.field_development import build_fdp_portfolio_matched as report

    fields = ["Alpha,US,Green Canyon 0254,100\n", "Alpha,US,MC123,1000\n"]
    for order in (fields, reversed(fields)):
        catalog("".join(order), "Alpha,GC254,fixed_jacket,1\nAlpha,MC123,tlp,1\n")
        rows = build_portfolio()
        assert [row.concept.water_depth_m for row in rows] == [100, 1000]
        assert summarize(rows)["top1_match_rate"] == 1
    monkeypatch.setattr(report, "OUT_DIR", tmp_path)
    monkeypatch.setattr(report, "build_fdp_html", lambda c, **kw: str(c.water_depth_m))
    report.main()
    index = (tmp_path / "index.html").read_text()
    for page, depth in [("alpha-gc254.html", "100.0"), ("alpha-mc123.html", "1000.0")]:
        assert page in index and (tmp_path / page).read_text() == depth


def test_portfolio_rejects_ambiguous_block(catalog):
    catalog("Alpha,US,GC254,100\nAlpha,US,GC0254,1000\n", "Alpha,GC254,tlp,1\n")
    with pytest.raises(ValueError, match="ambiguous"):
        build_portfolio()


def test_satellite_registry_only_corrects_actual(catalog):
    for satellites, actual in [
        ("", "subsea_tieback"),
        ("Alpha (5)", "subsea_tieback"),
        ("Alpha (5)", "tlp"),
    ]:
        catalog("Alpha,US,MC123,1000\n", f"Alpha,MC123,{actual},1\n", satellites)
        [row] = build_portfolio()
        assert row.actual == ConceptType.SUBSEA_TIEBACK
        assert row.recommended == ConceptType.TLP
        assert row.concept.distance_to_host_km is None
        assert row.concept.host_spare_capacity is None
        assert summarize([row])["top1_match_rate"] == 0


def test_authored_concept_is_isolated(monkeypatch):
    from worldenergydata.field_development.portfolio_concepts import concept_for

    field = concept_for("julia")
    monkeypatch.setattr(field, "host_spare_capacity", False)
    monkeypatch.setattr(field, "water_depth_m", float("nan"))
    fresh = concept_for("julia")
    assert fresh is not None and fresh.water_depth_m == 2160
    assert fresh.host_spare_capacity is True
    assert top_recommendation(fresh) == ConceptType.SUBSEA_TIEBACK


@pytest.mark.parametrize(
    ("fields", "evidence"),
    [
        ("Alpha,US,MC124,1000\n", "no catalog record"),
        ("Alpha,US,,1000\n", "no catalog record"),
    ],
)
def test_failed_block_join_is_listed_but_not_scored(catalog, fields, evidence):
    catalog(fields, "Alpha,MC123,fixed_jacket,1\n")
    [row] = build_portfolio()
    assert row.actual == ConceptType.FIXED_JACKET
    assert row.recommended is None and row.is_match is None
    assert evidence in row.missing[0]
    s = summarize([row])
    assert (s["n_scored"], s["n_unscored"], s["n_matched"]) == (0, 1, 0)
    assert s["top1_match_rate"] == 0.0 and s["fields"][0]["missing"] == list(
        row.missing
    )


def test_blank_crosswalk_block_is_not_scored(catalog):
    catalog("Alpha,US,MC123,1000\n", "Alpha,,tlp,1\n")
    [row] = build_portfolio()
    assert row.recommended is None and "crosswalk block" in row.missing[0]


def test_unscored_row_renders_missing_evidence(catalog):
    from scripts.field_development import build_fdp_portfolio_matched as report

    catalog("Alpha,US,MC124,1000\n", "Alpha,MC123,fixed_jacket,1\n")
    [row] = build_portfolio()
    assert "not scored" in report._actuals(row)["Match"]
    assert "not scored" in report._narrative(row)
    assert 'class="na">n/a' in report._row_html(row, "alpha.html")


@pytest.mark.parametrize("second_matched", ["1", "0"])
@pytest.mark.parametrize("second_name", ["Alpha", "Al-pha"])
def test_satellite_correction_needs_a_catalog_unique_name(
    catalog, second_matched, second_name
):
    catalog(
        f"Alpha,US,MC123,1000\n{second_name},US,GC254,100\n",
        f"Alpha,MC123,tlp,1\n{second_name},GC254,fixed_jacket,{second_matched}\n",
        "Alpha (5)",
    )
    rows = build_portfolio()
    assert rows[0].actual == ConceptType.TLP
    s = summarize(rows)
    assert s["n_matched"] == s["n_scored"] == len(rows)


def test_catalog_without_block_column_is_not_scored(tmp_path, monkeypatch):
    monkeypatch.setenv("WORLDENERGYDATA_OFFSHORE_ASSETS_DIR", str(tmp_path))
    curated = tmp_path / "curated"
    curated.mkdir()
    (curated / "fields.csv").write_text("FIELD_NAME,WATER_DEPTH_M\nAlpha,1000\n")
    (curated / "subseaiq_bsee_block_crosswalk.csv").write_text(
        "og_field_name,bsee_block_code,host_concept,matched\nAlpha,MC123,tlp,1\n"
    )
    (curated / "subseaiq_hosts.csv").write_text(
        "host_name,host_concept,tieback_fields\nBravo,tlp,Alpha (5)\n"
    )
    [row] = build_portfolio()
    assert row.actual == ConceptType.TLP and row.recommended is None
    assert summarize([row])["n_scored"] == 0


@pytest.mark.parametrize("actual", ["fixed_jacket", ""])
def test_failed_join_page_omits_shortlist(catalog, tmp_path, monkeypatch, actual):
    from scripts.field_development import build_fdp_portfolio_matched as report

    catalog(
        "Alpha,US,MC124,1000\nBeta,US,GC200,100\n",
        f"Alpha,MC123,{actual},1\nBeta,GC200,fixed_jacket,1\n",
    )
    monkeypatch.setattr(report, "OUT_DIR", tmp_path)
    report.main()
    page = (tmp_path / "alpha.html").read_text()
    assert "Recommended concept shortlist" not in page
    assert "No recommendation" in page and "no catalog record" in page
    assert "Recommended concept shortlist" in (tmp_path / "beta.html").read_text()
