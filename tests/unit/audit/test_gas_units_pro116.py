"""PRO-116 item 3 regressions (#2506): gas-to-BOE factors without a basis.

Each test fails on origin/main 0c3fe171. Inputs are synthetic; expected
values are hand calculations stated beside each assertion.

- texas_rrc multiplied gas MCF by 0.1714. No source, comment, document or
  test in the repository names its basis (the texas_rrc agent-pack, section 3,
  records it as UNVERIFIED), so the conversion is refused.
- sodir ``create_production_dataset`` divided ``gas_production`` by 6000.
  Neither production column declares a unit and no repository source names
  one, so the conversion is refused.
"""

from __future__ import annotations

import math

import pandas as pd

from worldenergydata.sodir.datasets import DatasetGenerator
from worldenergydata.texas_rrc.processors.production_processor import (
    ProductionProcessor,
)
from worldenergydata.texas_rrc.production_atlas import (
    build_production_atlas,
    normalize_production_frame,
)


def test_texas_rrc_refuses_gas_to_boe_and_keeps_prefix_factors():
    conversions = ProductionProcessor.UNIT_CONVERSIONS
    assert "mcf_to_boe" not in conversions  # main: 0.1714, basis not named
    assert conversions == {"mcf_to_mmcf": 0.001, "bbl_to_mbbl": 0.001}
    assert "not established" in ProductionProcessor.BOE_NOT_EVALUATED

    record = ProductionProcessor()._process_record(
        {"oil_production": "100", "gas_production": "500"}
    )
    assert record["boe_total"] is None  # main: 100 + 500 * 0.1714 = 185.7
    assert record["boe_status"] == ProductionProcessor.BOE_NOT_EVALUATED


def test_texas_rrc_frame_boe_is_not_evaluated_where_gas_is_reported():
    processor = ProductionProcessor()
    frame = pd.DataFrame(
        {
            "DISTRICT_NAME": ["01", "01"],
            "OIL_BBL": ["100", "40"],
            "GAS_MCF": ["500", "0"],
        }
    )
    processed = processor.process(frame, validate=False)
    assert math.isnan(processed.loc[0, "boe_total"])  # main: 185.7
    assert processed.loc[1, "boe_total"] == 40.0  # oil only: 1 bbl = 1 boe
    assert processed.attrs["boe_status"] == ProductionProcessor.BOE_NOT_EVALUATED

    district = processor.aggregate_by_district(processed)
    # main summed 185.7 + 40 = 225.7; a NaN member now makes the total NaN
    # instead of pandas skipping it and reporting 40.
    assert math.isnan(district.loc[0, "boe_total"])
    assert district.loc[0, "oil_production"] == 140.0


def _atlas_rows() -> pd.DataFrame:
    base = {
        "DISTRICT_NAME": "08",
        "OG_OPER_NO": "300001",
        "OG_OPER_NAME": "ALPHA",
        "OG_COND_PROD": "0",
    }
    return pd.DataFrame(
        [
            # Field 1001: a gas-only month, then an oil month.
            {
                **base,
                "OG_FIELD_NO": "1001",
                "OG_LEASE_NO": "1",
                "OG_CYCLE": "202301",
                "OG_OIL_PROD": "0",
                "OG_GAS_PROD": "900",
            },
            {
                **base,
                "OG_FIELD_NO": "1001",
                "OG_LEASE_NO": "1",
                "OG_CYCLE": "202302",
                "OG_OIL_PROD": "50",
                "OG_GAS_PROD": "0",
            },
            # Field 1002: oil and condensate only.
            {
                **base,
                "OG_FIELD_NO": "1002",
                "OG_LEASE_NO": "2",
                "OG_CYCLE": "202302",
                "OG_OIL_PROD": "70",
                "OG_GAS_PROD": "0",
                "OG_COND_PROD": "5",
            },
        ]
    )


def test_texas_rrc_atlas_refuses_gas_boe_and_keeps_activity():
    atlas = build_production_atlas(normalize_production_frame(_atlas_rows()))
    fields = atlas[atlas["aggregation_level"] == "field"].set_index("field_number")

    gas_field = fields.loc["1001"]
    assert pd.isna(gas_field["cumulative_boe"])  # main: 50 + 900 * 0.1714
    assert pd.isna(gas_field["peak_boe"])
    assert gas_field["top_operator_number"] == ""  # BOE ranking not evaluated
    # The gas-only month still counts as production: 2023-01 to 2023-02.
    assert gas_field["first_production_month"] == "2023-01"
    assert gas_field["production_month_count"] == 2
    assert gas_field["cumulative_gas_mcf"] == 900.0

    oil_field = fields.loc["1002"]
    assert oil_field["cumulative_boe"] == 75.0  # 70 oil + 5 condensate, no gas
    assert oil_field["top_operator_number"] == "300001"
    assert oil_field["top_operator_share"] == 1.0


def test_sodir_production_dataset_refuses_undeclared_gas_unit():
    dataset = DatasetGenerator().create_production_dataset(
        pd.DataFrame(
            [{"field_id": "F1", "oil_production": 1000, "gas_production": 6000}]
        ),
        pd.DataFrame({"field_id": [], "field_name": []}),
    )
    # main: 1000 + 6000 / 6000 = 1001 with no unit declared for either column.
    assert math.isnan(dataset.loc[0, "boe_production"])
    from worldenergydata.sodir.datasets import BOE_NOT_EVALUATED

    assert dataset.attrs["boe_status"] == BOE_NOT_EVALUATED
    assert dataset.loc[0, "cumulative_gas"] == 6000  # volumes are kept


# Review notes on #2514 -------------------------------------------------------


def test_bsee_csv_analysis_accepts_the_synthetic_dates_opt_in():
    from worldenergydata.bsee.bsee import bsee

    cfg = {
        "data": {"source": "csv"},
        "analysis": {
            "flag": True,
            "type": "x",
            "allow_synthetic_production_dates": True,
        },
    }
    bsee._check_csv_keys(cfg)  # must not raise: the analysis reads this opt-in


def test_portfolio_total_boe_is_nan_when_a_field_has_no_boe():
    from worldenergydata.texas_rrc.architecture_portfolio.models import (
        summarize_architecture_classes,
    )

    queue = pd.DataFrame(
        {
            "architecture_signal_class": ["a", "a", "b"],
            "cumulative_boe": [100.0, float("nan"), 50.0],
        }
    )
    summary = summarize_architecture_classes(queue).set_index(
        "architecture_signal_class"
    )
    assert math.isnan(
        summary.loc["a", "total_cumulative_boe"]
    )  # not 100 (an understated sum)
    assert summary.loc["b", "total_cumulative_boe"] == 50.0


def test_atlas_index_total_boe_is_not_available_when_a_field_has_no_boe():
    from worldenergydata.texas_rrc.reports.html import _index_metrics

    page = _index_metrics([{"cumulative_boe": 100.0}, {"cumulative_boe": float("nan")}])
    boe_cell = page.split("Cumulative BOE</div>", 1)[1].split("</div>", 1)[0]
    assert "Not available" in boe_cell and "100" not in boe_cell
    page = _index_metrics([{"cumulative_boe": 100.0}, {"cumulative_boe": 50.0}])
    assert "150" in page.split("Cumulative BOE</div>", 1)[1].split("</div>", 1)[0]
