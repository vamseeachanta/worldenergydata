"""UKCS NSTA reference-chain tests (#717)."""

import json
import math
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from worldenergydata.fdas.adapters.contract import FDAS_PRODUCTION_COLUMNS
from worldenergydata.production.unified.adapters.ukcs_adapter import UkcsAdapter
from worldenergydata.ukcs.production.field_production import UKCSFieldProductionLoader
from worldenergydata.ukcs.reference_chain import (
    build_uk_field_concept,
    run_ukcs_reference_chain,
)


class FixtureNstaLoader:
    def load_field_production(self, field_name):
        normalized = _normalized_nsta_frame()
        return normalized[normalized["field"] == field_name.upper().strip()].copy()

    def load_all_production(self):
        return _normalized_nsta_frame()


def _normalized_nsta_frame():
    raw = pd.DataFrame(
        [
            {
                "FIELDNAME": "FORTIES",
                "PERIODYR": 1975,
                "PERIODMNTH": 9,
                "OILPRODMAS": 1000.0,
                "AGASPROKSM": 25.0,
                "DGASPROKSM": 5.0,
                "WATPRODVOL": 100.0,
            },
            {
                "FIELDNAME": "FORTIES",
                "PERIODYR": 1975,
                "PERIODMNTH": 10,
                "OILPRODMAS": 1100.0,
                "AGASPROKSM": 28.0,
                "DGASPROKSM": 6.0,
                "WATPRODVOL": 120.0,
            },
        ]
    )
    return UKCSFieldProductionLoader().load(raw)


def _field_meta():
    return {
        "field_name": "FORTIES",
        "water_depth_m": 128.0,
        "source": "NSTA",
    }


@pytest.fixture
def chain_inputs():
    meta = _field_meta()
    return {
        "adapter": UkcsAdapter(loader=FixtureNstaLoader()),
        "field_meta": meta,
        "field_name": meta["field_name"],
        "start": "1975-09",
        "end": "1975-10",
        "drilling_timeline": {"drilling_monthly": {"1975-08": 2, "1975-09": 1.5}},
    }


def test_uk_field_meta_mapping_builds_sparse_concept():
    concept = build_uk_field_concept(_field_meta())

    assert concept.name == "Forties"
    assert concept.region == "uk"
    assert concept.water_depth_m == 128.0
    assert concept.data_source == "NSTA"


def test_sparse_uk_concept_screen_is_deterministic(chain_inputs):
    first = run_ukcs_reference_chain(**chain_inputs)
    second = run_ukcs_reference_chain(**chain_inputs)

    assert first["field_concept"] == build_uk_field_concept(_field_meta())
    assert [r.concept_type for r in first["ranked_concepts"]]
    assert [r.concept_type for r in first["ranked_concepts"]] == [
        r.concept_type for r in second["ranked_concepts"]
    ]


def test_reference_chain_returns_labeled_finite_pre_tax_metrics_and_zero_royalty(
    chain_inputs,
):
    result = run_ukcs_reference_chain(**chain_inputs, oil_price_usd_bbl=75.0)

    assert result["economics_label"] == "chain_plumbing_pre_tax"
    assert list(result["fdas_production"].columns) == list(FDAS_PRODUCTION_COLUMNS)
    assert result["pre_tax_metrics"]["months"] >= 2
    assert result["pre_tax_metrics"]["royalty_usd"] == pytest.approx(0.0)
    assert result["pre_tax_metrics"]["gross_revenue_usd"] > 0.0
    assert math.isfinite(result["pre_tax_metrics"]["gross_revenue_usd"])
    assert math.isfinite(result["pre_tax_metrics"]["net_cashflow_usd"])
    assert result["ranked_concepts"]


def test_drilling_cost_includes_months_before_first_oil(chain_inputs):
    result = run_ukcs_reference_chain(**chain_inputs, oil_price_usd_bbl=75.0)
    basis = result["cashflow_basis"]
    assert basis["assumed_first_oil"] == "1975-09"
    assert basis["cashflow_window"] == {
        "first_period": "1975-08",
        "last_period": "1975-10",
        "row_count": 3,
    }
    # FDAS dry defaults are 0.6 million USD per day and 8 USD/bbl opex.
    drilling = (2 + 1.5) * 600_000
    assert basis["applied_costs_usd"]["drilling_capex"] == pytest.approx(drilling)
    barrels = result["fdas_production"]["MONTHLY_OIL_BBL"].sum()
    # PRO-106: dry fixed OPEX of 10 million USD/year over the producing months.
    producing = (result["fdas_production"]["MONTHLY_OIL_BBL"] > 0).sum()
    fixed = producing * 10.0e6 / 12.0
    assert basis["applied_costs_usd"]["fixed_opex"] == pytest.approx(fixed)
    assert result["pre_tax_metrics"]["net_cashflow_usd"] == pytest.approx(
        barrels * (75 - 8) - drilling - fixed
    )


@pytest.mark.parametrize(
    "timeline",
    [
        None,
        {},
        {"drilling_monthly": {}},
        {"drilling_monthly": {"1975-08": 0}},
        {"drilling_monthly": {"1975-08": 2, "1975-09": -1}},
        {"drilling_monthly": {"1975-08": float("nan")}},
        {"drilling_monthly": {"1975-08": True}},
        {"drilling_monthly": {"1975-8": 1}},
        {"drilling_monthly": {"1975-13": 1}},
    ],
)
def test_reference_chain_requires_drilling_activity(chain_inputs, timeline):
    chain_inputs["drilling_timeline"] = timeline
    with pytest.raises(ValueError, match="drilling"):
        run_ukcs_reference_chain(**chain_inputs)


def test_reference_chain_rejects_empty_production(chain_inputs):
    chain_inputs.update(start="1976-01", end="1976-12")
    with pytest.raises(ValueError, match="No production observations"):
        run_ukcs_reference_chain(**chain_inputs)


def _synthetic_fields_metadata():
    """Fields-theme record from an invented snapshot (#795); not NSTA values."""
    from worldenergydata.ukcs.field_metadata import read_fields_theme_metadata

    raw = (
        b'{"features": [{"attributes": {"OBJECTID": 11, "FIELDNAME": "FORTIES",'
        b' "CURR_OPER": "Synthetic Operator Ltd", "STATUS": "PRODUCING"}}]}'
    )
    return read_fields_theme_metadata(
        raw,
        "FORTIES",
        source_url="https://example.invalid/nsta/fields/0/query",
        retrieved_at="2026-12-19T19:30:00+00:00",
    )


def test_sparse_chain_has_no_field_metadata(chain_inputs):
    result = run_ukcs_reference_chain(**chain_inputs)
    assert result["field_metadata"] is None
    assert result["field_concept"].operator is None


def test_enriched_chain_keeps_region_economics_and_ranking(chain_inputs):
    sparse = run_ukcs_reference_chain(**chain_inputs)
    first = run_ukcs_reference_chain(
        **chain_inputs, fields_metadata=_synthetic_fields_metadata()
    )
    second = run_ukcs_reference_chain(
        **chain_inputs, fields_metadata=_synthetic_fields_metadata()
    )

    concept = first["field_concept"]
    assert concept.operator == "Synthetic Operator Ltd"
    assert concept.region == "uk"
    assert concept.water_depth_m == 128.0
    assert concept.data_source == "NSTA"
    assert first["economics_label"] == "chain_plumbing_pre_tax"
    assert first["pre_tax_metrics"] == sparse["pre_tax_metrics"]
    assert set(first["unified_production"]["region"]) == {"ukcs"}

    meta = first["field_metadata"]
    assert meta["label"] == "metadata_screening_only"
    assert meta["field_status"] == "PRODUCING"
    assert meta["recommendation_ready"] is False
    assert meta["source"]["object_ids"] == [11]
    assert meta == second["field_metadata"]
    assert [r.concept_type for r in first["ranked_concepts"]] == [
        r.concept_type for r in second["ranked_concepts"]
    ]
    assert [r.concept_type for r in first["ranked_concepts"]] == [
        r.concept_type for r in sparse["ranked_concepts"]
    ]


def _synthetic_wells_depth(depth_m=140.0, field="FORTIES"):
    """Wells-theme record from an invented snapshot (#795); not NSTA values."""
    from worldenergydata.ukcs.field_metadata import read_wells_theme_water_depth

    raw = json.dumps(
        {
            "features": [
                {
                    "attributes": {
                        "OBJECTID": 21,
                        "WELLORIGIN": "21/10- 1",
                        "TARGETFLD": field,
                        "WATDEP_M": depth_m,
                    }
                }
            ]
        }
    ).encode()
    return read_wells_theme_water_depth(
        raw,
        field,
        source_url="https://example.invalid/nsta/wells/0/query",
        retrieved_at="2026-12-24T12:00:00+00:00",
    )


def test_sparse_chain_has_no_wells_depth(chain_inputs):
    assert run_ukcs_reference_chain(**chain_inputs)["wells_depth"] is None


def test_wells_depth_fills_missing_depth_and_sets_dev_system(chain_inputs):
    chain_inputs["field_meta"] = {"field_name": "FORTIES", "source": "NSTA"}
    unknown = run_ukcs_reference_chain(**chain_inputs)
    assert unknown["cashflow_basis"]["development_system_basis"] == (
        "fallback: water depth unknown"
    )

    # 200 m = 656.2 ft: subsea15 by the 500-6000 ft band, same as the fallback,
    # so economics match; only the basis changes.
    result = run_ukcs_reference_chain(
        **chain_inputs, wells_depth=_synthetic_wells_depth(200.0)
    )
    assert result["field_concept"].water_depth_m == 200.0
    basis = result["cashflow_basis"]
    assert basis["development_system"] == "subsea15"
    assert basis["development_system_basis"] == (
        "classified from wells-theme median water depth"
    )
    assert result["pre_tax_metrics"] == unknown["pre_tax_metrics"]
    assert result["wells_depth"]["label"] == "metadata_screening_only"
    assert result["wells_depth"]["source"]["object_ids"] == [21]
    assert set(result["unified_production"]["region"]) == {"ukcs"}


def test_field_depth_wins_over_wells_depth(chain_inputs):
    sparse = run_ukcs_reference_chain(**chain_inputs)
    result = run_ukcs_reference_chain(
        **chain_inputs, wells_depth=_synthetic_wells_depth(2000.0)
    )
    assert result["field_concept"].water_depth_m == 128.0
    assert result["cashflow_basis"] == sparse["cashflow_basis"]
    assert result["wells_depth"]["water_depth_m"] == 2000.0


def test_unmatched_wells_depth_keeps_fallback(chain_inputs):
    chain_inputs["field_meta"] = {"field_name": "FORTIES", "source": "NSTA"}
    record = _synthetic_wells_depth(field="BRENT")
    record = {**record, "field_name": "FORTIES", "matched": False}
    record["water_depth_m"] = None
    result = run_ukcs_reference_chain(**chain_inputs, wells_depth=record)
    assert result["cashflow_basis"]["development_system_basis"] == (
        "fallback: water depth unknown"
    )


def test_wells_depth_for_another_field_is_refused(chain_inputs):
    with pytest.raises(ValueError, match="BRENT"):
        run_ukcs_reference_chain(
            **chain_inputs, wells_depth=_synthetic_wells_depth(field="BRENT")
        )


@pytest.mark.parametrize("record", [True, np.bool_(True), "140", 140.0, [], ()])
def test_wells_depth_must_be_a_record(chain_inputs, record):
    with pytest.raises(TypeError, match="wells_depth must be a record"):
        run_ukcs_reference_chain(**chain_inputs, wells_depth=record)


@pytest.mark.parametrize("record", [True, "x", 1, []])
def test_fields_metadata_must_be_a_record(chain_inputs, record):
    with pytest.raises(TypeError, match="fields_metadata must be a record"):
        run_ukcs_reference_chain(**chain_inputs, fields_metadata=record)


@pytest.mark.parametrize(
    "depth",
    [
        True,
        np.bool_(True),
        float("nan"),
        float("inf"),
        -1.0,
        "140",
        complex(140, 0),
        datetime(2026, 1, 1),
        timedelta(days=1),
        # np.timedelta64 subclasses np.signedinteger, so it passes numbers.Real;
        # float() of an ns, ps or unitless value is the raw count.
        np.timedelta64(140, "ns"),
        np.timedelta64(2000, "ps"),
        np.timedelta64(140),
        np.timedelta64(140, "s"),
        np.timedelta64("NaT"),
        np.datetime64("2026-01-01"),
        pytest.param(10**400, id="int-10e400"),
        np.ma.masked,
    ],
)
def test_bad_wells_depth_value_is_refused(chain_inputs, depth):
    chain_inputs["field_meta"] = {"field_name": "FORTIES", "source": "NSTA"}
    record = {**_synthetic_wells_depth(), "water_depth_m": depth}
    with pytest.raises(ValueError, match="water_depth_m"):
        run_ukcs_reference_chain(**chain_inputs, wells_depth=record)


@pytest.mark.parametrize(
    "depth, system",
    [
        (np.int32(100), "dry"),
        (np.float64(200.0), "subsea15"),
        (0.0, "dry"),
        # Just past the 500 ft (152.4 m) and 6000 ft (1828.8 m) band edges; the
        # exact edges are classifier issue #2734.
        (152.5, "subsea15"),
        (1829.0, "subsea20"),
    ],
)
def test_wells_depth_numeric_types_and_edges(chain_inputs, depth, system):
    chain_inputs["field_meta"] = {"field_name": "FORTIES", "source": "NSTA"}
    record = {**_synthetic_wells_depth(), "water_depth_m": depth}
    result = run_ukcs_reference_chain(**chain_inputs, wells_depth=record)
    assert result["cashflow_basis"]["development_system"] == system


def test_combined_theme_screen_and_report_keep_evidence(chain_inputs):
    from io import BytesIO

    from worldenergydata.ukcs.field_metadata import (
        read_fdp_consents,
        read_fields_theme_metadata,
    )
    from worldenergydata.ukcs.report import build_report_facts, render_report_html

    # Synthetic workbook and ArcGIS feature, including a similarly named field.
    book = BytesIO()
    pd.DataFrame(
        {
            "Field": ["Forties East", " forties ", "FORTIES"],
            "Consent": ["1998-03", "1999-04", "2001-01"],
        }
    ).to_excel(book, sheet_name="New FDPs", index=False, engine="openpyxl")
    stamp = "2026-12-25T00:00:00+00:00"
    consents = read_fdp_consents(
        book.getvalue(),
        "FORTIES",
        source_url="https://example.invalid/fdp.xlsx",
        retrieved_at=stamp,
        sheet="New FDPs",
        field_column="Field",
        date_column="Consent",
    )
    assert consents["dates"] == ["1999-04", "2001-01"]
    assert consents["source"]["rows"] == [3, 4]
    raw = b'{"features":[{"attributes":{"OBJECTID":7,"FIELDNAME":"forties","FIELDTYPE":"GAS","CURR_OPER":"<Synthetic>","CURRLIC":"A","PROD_DATE":"2002-01"}}]}'
    args = dict(
        source_url="https://example.invalid/fields",
        retrieved_at=stamp,
        fdp_consents=consents,
    )
    with pytest.raises(ValueError, match="field"):
        read_fields_theme_metadata(raw, "OTHER", **args)
    fields = read_fields_theme_metadata(raw, "Forties", **args)
    chain_inputs["field_meta"] = {"field_name": "FORTIES"}
    sparse = run_ukcs_reference_chain(**chain_inputs)
    assert sparse["metadata_coverage"]["water_depth_m"] == "unknown"
    chain_inputs.update(fields_metadata=fields, wells_depth=_synthetic_wells_depth())
    first = run_ukcs_reference_chain(**chain_inputs)
    second = run_ukcs_reference_chain(**chain_inputs)
    assert first["ranked_concepts"] == second["ranked_concepts"]
    assert first["recommendation_ready"] is False
    assert first["field_concept"].region == "uk"
    assert set(first["unified_production"]["region"]) == {"ukcs"}
    assert first["field_concept"].fluid_type == "gas"
    assert first["field_concept"].water_depth_m == 140
    assert first["field_concept"].year_fid is None
    assert first["metadata_coverage"]["water_depth_m"] == "inferred from wells"
    assert first["metadata_coverage"]["field_status"] == "unknown"
    assert first["metadata_coverage"]["fdp_consent"] == "published"
    facts = build_report_facts(
        first,
        source_url="https://example.invalid/pprs",
        licence="fixture",
        input_echo={},
    )
    assert facts["field_metadata"]["fdp_consents"] == consents
    assert facts["wells_depth"]["source"]["object_ids"] == [21]
    html = render_report_html(facts)
    assert "inferred from wells" in html and "https://example.invalid/fdp.xlsx" in html
    assert "<Synthetic>" not in html


def test_production_and_metadata_must_refer_to_the_same_field(chain_inputs):
    chain_inputs["field_meta"]["field_name"] = "OTHER"
    with pytest.raises(ValueError, match="field"):
        run_ukcs_reference_chain(
            **chain_inputs, wells_depth=_synthetic_wells_depth(field="OTHER")
        )


def test_report_rejects_another_fields_consent(chain_inputs):
    from io import BytesIO

    from worldenergydata.ukcs.field_metadata import read_fdp_consents
    from worldenergydata.ukcs.report import build_report_facts, render_report_html

    book = BytesIO()
    pd.DataFrame(
        {"Field": ["Forties", "Brent"], "Consent": ["1999-04", "2001-01"]}
    ).to_excel(book, sheet_name="FDP", index=False, engine="openpyxl")
    args = dict(
        source_url="https://example.invalid/fdp.xlsx",
        retrieved_at="2026-12-25T00:00:00+00:00",
        sheet="FDP",
        field_column="Field",
        date_column="Consent",
    )
    fields = _synthetic_fields_metadata()
    forties = read_fdp_consents(book.getvalue(), "Forties", **args)
    brent = read_fdp_consents(book.getvalue(), "Brent", **args)
    assert brent["dates"] == ["2001-01"]

    def report_for(consents):
        result = run_ukcs_reference_chain(
            **chain_inputs, fields_metadata={**fields, "fdp_consents": consents}
        )
        facts = build_report_facts(
            result,
            source_url="https://example.invalid/pprs",
            licence="x",
            input_echo={},
        )
        return render_report_html(facts)

    html = report_for({**forties, "field_name": "  fOrTiEs  "})
    assert "<td>fdp_consent</td><td>published</td>" in html
    with pytest.raises(ValueError, match="FDP consent record.*Brent"):
        report_for(brent)


@pytest.mark.parametrize(
    "identity",
    [
        {},
        {"field_name": None},
        {"field_name": "  "},
        {"field_name": "Forties East"},
        {"field_name": "For ties"},
        {"field_name": True},
        {"field_name": np.bool_(True)},
        {"field_name": np.ma.masked},
        {"field_name": float("nan")},
        {"field_name": np.int32(1)},
        {"field_name": timedelta(days=1)},
        {"field_name": datetime(2001, 1, 1)},
        {"field_name": np.timedelta64(1, "ns")},
        {"field_name": np.datetime64("2001-01")},
        {"field_name": 1 + 2j},
        {"field_name": b"Forties"},
    ],
)
def test_nested_consent_requires_matching_field_name(chain_inputs, identity):
    fields = _synthetic_fields_metadata()
    fields["fdp_consents"] = {**identity, "dates": ["2001-01"]}
    with pytest.raises(ValueError, match="FDP consent record"):
        run_ukcs_reference_chain(**chain_inputs, fields_metadata=fields)


def test_nonfinite_sparse_depth_does_not_claim_coverage(chain_inputs):
    chain_inputs["field_meta"]["water_depth_m"] = float("nan")
    result = run_ukcs_reference_chain(**chain_inputs)
    assert result["field_concept"].water_depth_m is None
    assert result["metadata_coverage"]["water_depth_m"] == "unknown"
    assert result["cashflow_basis"]["development_system_basis"] == (
        "fallback: water depth unknown"
    )


def test_source_label_alone_does_not_establish_publication(chain_inputs):
    record = {
        "field_name": "Forties",
        "operator": "Synthetic",
        "source": "NSTA",
        "fdp_consent": "PUBLISHED",
        "recommendation_ready": True,
    }
    result = run_ukcs_reference_chain(**chain_inputs, fields_metadata=record)
    assert result["metadata_coverage"]["operator"] == "supplied"
    assert result["metadata_coverage"]["fdp_consent"] == "unknown"
    assert result["field_metadata"]["recommendation_ready"] is False


@pytest.mark.parametrize("text", ["N/A", "TBC", "-", "11:23"])
def test_undated_consent_text_is_not_reported_published(chain_inputs, text):
    from io import BytesIO

    from worldenergydata.ukcs.field_metadata import (
        read_fdp_consents,
        read_fields_theme_metadata,
    )
    from worldenergydata.ukcs.report import build_report_facts, render_report_html

    book = BytesIO()
    pd.DataFrame({"Field": ["Forties"], "Consent": [text]}).to_excel(
        book, sheet_name="FDP", index=False, engine="openpyxl"
    )
    stamp = "2026-12-25T00:00:00+00:00"
    consents = read_fdp_consents(
        book.getvalue(),
        "Forties",
        source_url="https://example.invalid/fdp.xlsx",
        retrieved_at=stamp,
        sheet="FDP",
        field_column="Field",
        date_column="Consent",
    )
    raw = b'{"features":[{"attributes":{"OBJECTID":7,"FIELDNAME":"FORTIES","CURR_OPER":"Op"}}]}'
    fields = read_fields_theme_metadata(
        raw,
        "Forties",
        source_url="https://example.invalid/fields",
        retrieved_at=stamp,
        fdp_consents=consents,
    )
    assert fields["fdp_consent"] == "UNKNOWN"
    assert consents["raw_values"] == [text]
    chain_inputs.update(fields_metadata=fields)
    result = run_ukcs_reference_chain(**chain_inputs)
    assert result["metadata_coverage"]["fdp_consent"] == "unknown"
    facts = build_report_facts(
        result, source_url="https://example.invalid/pprs", licence="x", input_echo={}
    )
    html = render_report_html(facts)
    assert facts["metadata_coverage"]["fdp_consent"] == "unknown"
    row = html.split("fdp_consent", 1)[1].split("</tr>", 1)[0]
    assert "unknown" in row and "published" not in row


def test_hand_built_undated_consents_with_source_stay_unknown(chain_inputs):
    record = {
        "field_name": "Forties",
        "operator": "Synthetic",
        "source": {"url": "https://example.invalid/f", "sha256": "0" * 64},
        "fdp_consents": {
            "field_name": "Forties",
            "dates": ["N/A", "11:23"],
            "source": {
                "url": "https://example.invalid/c",
                "retrieved_at": "2026-12-25T00:00:00+00:00",
                "sha256": "0" * 64,
            },
        },
    }
    result = run_ukcs_reference_chain(**chain_inputs, fields_metadata=record)
    assert result["metadata_coverage"]["fdp_consent"] == "unknown"
