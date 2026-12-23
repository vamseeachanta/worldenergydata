"""PRO-127 regressions (#2515): gas to BOE on the recorded basis.

Desk decision on the two conversions PRO-116 (#2514) refused:

- texas_rrc: gas volumes are in Mcf (RRC Production Data Query Dump Manual,
  OG_LEASE_CYCLE, pp. 12-13, field descriptions LEASE_GAS_PROD_VOL and
  LEASE_CSGD_PROD_VOL, cited in ``operator_screen/io.py``). BOE uses
  ``MCF_PER_BOE_REPORTING`` (6 Mcf/boe) and every BOE value carries
  ``BOE_BASIS_REPORTING``. Each test fails on origin/main 80e15e48, where the
  BOE is not evaluated.
- sodir ``create_production_dataset``: no code fills ``oil_production`` or
  ``gas_production`` from the Sodir columns (``prfPrdOilNetMillSm3``,
  ``prfPrdGasNetBillSm3``); callers supply them without a unit, so the refusal
  stays.

Inputs are synthetic; expected values are hand calculations beside each assertion.
"""

from __future__ import annotations

import math

import pandas as pd
import pytest

from worldenergydata.common.units import BOE_BASIS_REPORTING
from worldenergydata.sodir.datasets import BOE_NOT_EVALUATED, DatasetGenerator
from worldenergydata.texas_rrc.opportunities.scoring import (
    BOE_BASIS_NOT_RECORDED,
    build_field_opportunity_rankings,
)
from worldenergydata.texas_rrc.opportunities.sources import FieldOpportunityInputs
from worldenergydata.texas_rrc.processors.production_processor import (
    ProductionProcessor,
)
from worldenergydata.texas_rrc.production_atlas import (
    build_production_atlas,
    normalize_production_frame,
)

BASIS = "reporting convention, 6 Mcf/boe"


def test_texas_rrc_record_boe_uses_six_mcf_per_boe():
    record = ProductionProcessor()._process_record(
        {"oil_production": "100", "gas_production": "600"}
    )
    # 100 bbl + 600 Mcf / 6 = 200 boe. The old 0.1714 gave 100 + 102.84 =
    # 202.84; the gas part is 100 / 102.84 - 1 = -2.76 %.
    assert record["boe_total"] == pytest.approx(200.0)
    assert record["boe_basis"] == BOE_BASIS_REPORTING == BASIS
    assert "boe_status" not in record


def test_texas_rrc_frame_and_district_boe_carry_the_basis():
    processor = ProductionProcessor()
    frame = pd.DataFrame(
        {
            "DISTRICT_NAME": ["01", "01"],
            "OIL_BBL": ["100", "40"],
            "GAS_MCF": ["600", "0"],
        }
    )
    processed = processor.process(frame, validate=False)
    assert processed["boe_total"].tolist() == pytest.approx([200.0, 40.0])
    assert set(processed["boe_basis"]) == {BASIS}
    district = processor.aggregate_by_district(processed)
    assert district.loc[0, "boe_total"] == pytest.approx(240.0)  # 140 + 600 / 6
    assert district.loc[0, "boe_basis"] == BASIS


def _atlas_rows() -> pd.DataFrame:
    base = {"DISTRICT_NAME": "08", "OG_OPER_NAME": "ALPHA", "OG_COND_PROD": "0"}
    return pd.DataFrame(
        [
            {
                **base,
                "OG_OPER_NO": "300001",
                "OG_FIELD_NO": "1001",
                "OG_LEASE_NO": "1",
                "OG_CYCLE": "202301",
                "OG_OIL_PROD": "0",
                "OG_GAS_PROD": "900",
            },
            {
                **base,
                "OG_OPER_NO": "300001",
                "OG_FIELD_NO": "1001",
                "OG_LEASE_NO": "1",
                "OG_CYCLE": "202302",
                "OG_OIL_PROD": "50",
                "OG_GAS_PROD": "0",
            },
            {
                **base,
                "OG_OPER_NO": "300002",
                "OG_FIELD_NO": "1002",
                "OG_LEASE_NO": "2",
                "OG_CYCLE": "202302",
                "OG_OIL_PROD": "70",
                "OG_GAS_PROD": "0",
                "OG_COND_PROD": "5",
            },
        ]
    )


def test_texas_rrc_atlas_boe_counts_gas_and_names_the_basis():
    atlas = build_production_atlas(normalize_production_frame(_atlas_rows()))
    fields = atlas[atlas["aggregation_level"] == "field"].set_index("field_number")
    gas_field = fields.loc["1001"]
    # 50 bbl + 900 Mcf / 6 = 200 boe; the gas-only month peaks at 150 boe.
    assert gas_field["cumulative_boe"] == pytest.approx(200.0)
    assert gas_field["peak_boe"] == pytest.approx(150.0)
    assert gas_field["top_operator_number"] == "300001"
    assert gas_field["top_operator_share"] == pytest.approx(1.0)
    assert fields.loc["1002", "cumulative_boe"] == pytest.approx(75.0)  # 70 + 5
    assert set(atlas["boe_basis"]) == {BASIS}
    statewide = atlas[atlas["aggregation_level"] == "statewide"].iloc[0]
    assert statewide["cumulative_boe"] == pytest.approx(275.0)  # 200 + 75


def test_texas_rrc_opportunity_ranking_carries_the_basis_beside_boe():
    from tests.unit.texas_rrc.test_field_opportunity_scoring import _summary_frame

    summary = _summary_frame()
    summary["boe_basis"] = BASIS
    rankings = _rank(summary)
    # Every ranked BOE value states the basis its summary records (main had
    # no basis column).
    assert set(rankings["boe_basis"]) == {BASIS}
    columns = list(rankings.columns)
    assert columns.index("boe_basis") == columns.index("production_per_well_boe") + 1


def test_texas_rrc_opportunity_ranking_marks_a_summary_without_a_basis():
    """A summary built before PRO-127 has no basis column; its BOE values may
    use 0.1714 Mcf/boe, so the ranking must not label them 6 Mcf/boe."""
    from tests.unit.texas_rrc.test_field_opportunity_scoring import _summary_frame

    summary = _summary_frame()
    assert "boe_basis" not in summary.columns
    rankings = _rank(summary)
    assert set(rankings["boe_basis"]) == {BOE_BASIS_NOT_RECORDED}
    assert BASIS not in set(rankings["boe_basis"])

    summary["boe_basis"] = None
    assert set(_rank(summary)["boe_basis"]) == {BOE_BASIS_NOT_RECORDED}


def test_texas_rrc_field_atlas_summary_carries_the_basis():
    from worldenergydata.texas_rrc.reports.field_atlas import SUMMARY_COLUMNS

    assert "boe_basis" in SUMMARY_COLUMNS
    assert SUMMARY_COLUMNS.index("boe_basis") == (
        SUMMARY_COLUMNS.index("production_per_well_boe") + 1
    )


def _rank(summary):
    return build_field_opportunity_rankings(
        FieldOpportunityInputs(
            field_atlas_summary=summary,
            input_paths=(),
            source_gaps=(),
            upstream_manifests=(),
        )
    )


def test_sodir_production_dataset_keeps_the_refusal_without_a_unit():
    dataset = DatasetGenerator().create_production_dataset(
        pd.DataFrame(
            [{"field_id": "F1", "oil_production": 1.0, "gas_production": 1.0}]
        ),
        pd.DataFrame({"field_id": [], "field_name": []}),
    )
    # The Sodir rule (1,000 Sm3 gas = 1 Sm3 o.e.) needs the columns' units,
    # which no code or source in the repository records for these inputs.
    assert math.isnan(dataset.loc[0, "boe_production"])
    assert dataset.attrs["boe_status"] == BOE_NOT_EVALUATED


@pytest.mark.parametrize(
    "volumes, expected",
    [
        ({"GAS_MCF": "600"}, 100),
        ({"CASINGHEAD_GAS_MCF": "60"}, 10),
        (
            {
                "OIL_BBL": "20",
                "GAS_MCF": "60",
                "CASINGHEAD_GAS_MCF": "30",
                "COND_BBL": "5",
            },
            40,
        ),
    ],
)
def test_processor_routes_agree_on_each_reported_stream(volumes, expected):
    # The mixed row is 20 + 5 barrels of liquids plus (60 + 30) / 6 BOE.
    processor = ProductionProcessor()
    rows = [{"DISTRICT_NAME": "08", **volumes}]
    frame = processor.process(pd.DataFrame(rows), validate=False)
    records = processor.process(rows, validate=False)
    for result in (frame, records):
        district = processor.aggregate_by_district(result)
        assert district["boe_total"].tolist() == [expected]
        assert district["boe_basis"].tolist() == [BASIS]


def test_lease_streams_match_the_normalized_atlas_and_carry_basis():
    row = {
        "DISTRICT_NAME": "08",
        "LEASE_OIL_PROD_VOL": "20",
        "LEASE_COND_PROD_VOL": "5",
        "LEASE_GAS_PROD_VOL": "60",
        "LEASE_CSGD_PROD_VOL": "30",
    }
    data = pd.DataFrame([row])
    normalized = normalize_production_frame(data)
    assert normalized.loc[0, "boe"] == 40
    processor = ProductionProcessor()
    assert processor.process(data, validate=False).loc[0, "boe_total"] == 40
    assert processor.process([row], validate=False)[0]["boe_total"] == 40
    assert normalized.loc[0, "boe_basis"] == BASIS


def test_og_stream_fields_count_on_both_routes():
    # PDQ OG_* spellings: 20 bbl oil + 5 bbl condensate + 60 Mcf / 6 = 35 BOE.
    row = {
        "DISTRICT_NAME": "08",
        "OG_OIL_PROD": "20",
        "OG_COND_PROD": "5",
        "OG_GAS_PROD": "60",
    }
    processor = ProductionProcessor()
    assert (
        processor.process(pd.DataFrame([row]), validate=False).loc[0, "boe_total"] == 35
    )
    assert processor.process([row], validate=False)[0]["boe_total"] == 35


@pytest.mark.parametrize(
    "row",
    [
        {"gas_production": 600, "GAS_MCF": None},
        {"GAS_MCF": 600, "OG_GAS_PROD": None},
        {"OG_GAS_PROD": None, "GAS_MCF": 600},
        {"GAS_MCF": "", "LEASE_GAS_PROD_VOL": "600", "OG_GAS_PROD": "600.0"},
    ],
)
def test_blank_or_equal_gas_alias_keeps_the_reported_volume(row):
    # One reported volume in any key order: 600 Mcf / 6 = 100 BOE. Equal
    # values (600 and "600.0") count once, not 1,200 Mcf.
    processor = ProductionProcessor()
    frame = processor.process(pd.DataFrame([row]), validate=False)
    assert list(frame.columns).count("gas_production") == 1
    assert frame.loc[0, "gas_production"] == 600
    assert frame.loc[0, "boe_total"] == pytest.approx(100.0)
    record = processor.process([row], validate=False)[0]
    assert record["gas_production"] == 600
    assert record["boe_total"] == pytest.approx(100.0)
    assert record["boe_basis"] == BASIS


def test_conflicting_gas_aliases_are_rejected_on_both_routes():
    # 600 and 900 Mcf for one row: either choice would hide the other.
    row = {"DISTRICT_NAME": "08", "GAS_MCF": "600", "OG_GAS_PROD": "900"}
    processor = ProductionProcessor()
    with pytest.raises(ValueError, match="gas_production has 1 row"):
        processor.process(pd.DataFrame([row]), validate=False)
    with pytest.raises(ValueError, match="conflicting volumes"):
        processor._process_record(row)
    assert processor.process([row], validate=False) == []
    assert processor.stats["records_invalid"] == 1
