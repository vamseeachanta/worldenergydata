"""Unreported inputs must not turn into measured zeros or complete NPVs."""

import pandas as pd
import pytest

from worldenergydata.bsee.analysis.financial.cash_flow_calculator import (
    CashFlowCalculator,
    DevelopmentType,
)
from worldenergydata.bsee.analysis.financial.data_loader import SMEDataLoader
from worldenergydata.bsee.analysis.production_api12 import ProductionAPI12Analysis
from worldenergydata.bsee.data.production.production_data_sources import (
    ProductionDataFromSources,
)


@pytest.mark.parametrize("column", ["Revenue (USD)", "Monthly Oil Production"])
@pytest.mark.parametrize("missing", [None, "not reported", ""])
def test_api12_npv_names_unreported_month_and_accepts_zero(column, missing):
    data = pd.DataFrame(
        {
            "Month": [202401, 202402, ""],
            "Monthly Oil Production": [10, 0, ""],
            "Revenue (USD)": [10, 0, 10],
        }
    )
    analysis = ProductionAPI12Analysis()
    config = {"economics": {"cost": {"CAPEX": 0, "OPEX": 0, "discount_rate_annual": 0}}}
    assert analysis.calculate_npv(config, data) == pytest.approx(10)
    data[column] = data[column].astype(object)
    data.loc[1, column] = missing
    with pytest.raises(ValueError, match="202402"):
        analysis.calculate_npv(config, data)


def test_csv_blank_oil_does_not_become_zero_before_duplicate_check():
    data = pd.DataFrame(
        {
            "API_WELL_NUMBER": ["W", "W"],
            "PROD_DATE": [202401, 202402],
            "OIL_PRODUCTION": [0, None],
        }
    )
    with pytest.raises(ValueError, match="MON_O_PROD_VOL.*202402"):
        ProductionDataFromSources()._normalize_production_csv(data)


def test_missing_daily_rate_does_not_create_a_zero_volume():
    data = pd.DataFrame({"WELL_NAME": ["W"], "2024-01": [0], "2024-02": [None]})
    with pytest.raises(ValueError, match="2024-02"):
        SMEDataLoader()._matrix_to_timeseries(data)


@pytest.mark.parametrize("omit_row", [False, True])
def test_monthly_cash_flow_refuses_missing_oil_or_interior_month(omit_row):
    dates = pd.date_range("2024-01-01", periods=3, freq="MS", name="YearMonth")
    data = pd.DataFrame({"W": [1, None, 0]}, index=dates)
    if omit_row:
        data = data.drop(dates[1])
    with pytest.raises(ValueError, match="2024-02"):
        CashFlowCalculator().calculate_monthly_cash_flow(
            data, {}, DevelopmentType.SUBSEA
        )


@pytest.mark.parametrize("column", ["Gross_Oil_bbls", "OPEX", "Net_Cash_Flow"])
def test_partial_cash_flow_does_not_establish_financial_metrics(column):
    dates = pd.date_range("2024-01-01", periods=2, freq="MS", name="YearMonth")
    data = pd.DataFrame({"W": [1, 0]}, index=dates)
    calc = CashFlowCalculator()
    flows = calc.calculate_monthly_cash_flow(data, {}, DevelopmentType.SUBSEA)
    flows.loc[dates[1], column] = None
    with pytest.raises(ValueError, match="2024-02"):
        calc.calculate_financial_metrics(flows)


def test_repeated_block_groups_collect_each_api_once():
    cfg = {
        "data": {
            "groups": [
                {"bottom_block": {"number": "1"}, "api12": ["A", "B"]},
                {"bottom_block": {"number": "1"}, "api12": ["B", "C"]},
            ]
        }
    }
    production = pd.DataFrame({"date": ["2024-01"], "A": [1], "B": [2], "C": [3]})
    block = ProductionAPI12Analysis().convert_well_df_to_block_df(cfg, production)
    assert block["block_1"].tolist() == [6]


@pytest.mark.parametrize("missing_column", [False, True])
def test_block_total_needs_all_requested_wells(missing_column):
    cfg = {"data": {"groups": [{"bottom_block": {"number": "1"}, "api12": ["A", "B"]}]}}
    production = pd.DataFrame({"date": ["2024-01"], "A": [1], "B": [float("nan")]})
    if missing_column:
        production = production.drop(columns="B")
    block = ProductionAPI12Analysis().convert_well_df_to_block_df(cfg, production)
    assert block["block_1"].isna().all()


def test_field_total_needs_all_blocks():
    blocks = pd.DataFrame(
        {"date": ["2024-01"], "block_1": [1], "block_2": [float("nan")]}
    )
    field = ProductionAPI12Analysis().convert_block_to_field(blocks)
    assert pd.isna(field.iloc[0, 1])


def test_missing_well_month_does_not_reduce_api12_cumulative():
    well = pd.DataFrame(
        {
            "MON_O_PROD_VOL": [31, None],
            "DAYS_ON_PROD": [31, 29],
            "PRODUCTION_DATETIME": pd.to_datetime(["2024-01-31", "2024-02-29"]),
            "O_PROD_RATE_BOPD": [1, None],
        }
    )
    with pytest.raises(ValueError, match="2024-02"):
        ProductionAPI12Analysis().get_summary_df_api12("A", "S", well)


def test_month_column_survives_monthly_alignment():
    data = pd.DataFrame(
        {"YearMonth": pd.to_datetime(["2024-01-31", "2024-02-29"]), "W": [31, 29]}
    )
    result = CashFlowCalculator().calculate_monthly_cash_flow(
        data, {}, DevelopmentType.SUBSEA
    )
    assert result.Gross_Oil_bbls.tolist() == [31, 29]
    assert result.index.strftime("%Y-%m").tolist() == ["2024-01", "2024-02"]


def test_same_month_is_not_two_discount_periods():
    data = pd.DataFrame(
        {"YearMonth": pd.to_datetime(["2024-01-01", "2024-01-31"]), "W": [1, 2]}
    ).set_index("YearMonth")
    with pytest.raises(ValueError, match="duplicate.*2024-01"):
        CashFlowCalculator().calculate_monthly_cash_flow(
            data, {}, DevelopmentType.SUBSEA
        )


def test_no_operating_month_does_not_establish_npv():
    subtotal = pd.DataFrame(
        {"Month": [""], "Revenue (USD)": [0], "Monthly Oil Production": [""]}
    )
    with pytest.raises(ValueError, match="operating month"):
        ProductionAPI12Analysis().calculate_npv({}, subtotal)


def test_one_well_cannot_contribute_to_multiple_blocks():
    groups = [
        {"bottom_block": {"number": 1}, "api12": ["A", "B"]},
        {"bottom_block": {"number": 1}, "api12": ["C"]},
        {"bottom_block": {"number": 2}, "api12": ["A", "B"]},
    ]
    production = pd.DataFrame({"date": ["2024-01"], "A": [1], "B": [2], "C": [3]})
    with pytest.raises(ValueError, match="A.*blocks.*1.*2"):
        ProductionAPI12Analysis().convert_well_df_to_block_df(
            {"data": {"groups": groups}}, production
        )
