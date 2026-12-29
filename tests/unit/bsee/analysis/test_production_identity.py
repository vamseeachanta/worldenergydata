"""Two wellbores can share a name, a completion label and a reporting month."""

from pathlib import Path

import pandas as pd
import pytest

from worldenergydata.bsee.analysis.financial.data_loader import SMEDataLoader
from worldenergydata.bsee.analysis.financial.drilling_completion import (
    DrillingCompletionProcessor,
    build_dc_day_maps,
)
from worldenergydata.bsee.analysis.financial.lease_grouper import (
    LeaseGrouper,
    aggregate_production_by_lease,
    map_wells_to_leases,
)
from worldenergydata.bsee.analysis.forecasting.monthly_dca import prepare_monthly
from worldenergydata.bsee.analysis.production_api10 import ProductionAPI10Analysis
from worldenergydata.bsee.data.production_duplicates import DuplicateProductionError

APIS = ["001000000001", "002000000001"]


@pytest.fixture
def wells():
    return pd.DataFrame(
        {"WELL_NAME": ["A", "A"], "API_WELL_NUMBER": APIS, "LEASE_NUM": ["G1", "G2"]}
    )


def test_api10_retains_each_well_completion_once_across_both_tables(wells):
    data = wells.assign(
        COMPLETION_NAME="S",
        PRODUCTION_DATETIME="2024-01-31",
        O_PROD_RATE_BOPD=[1, 2],
        MON_O_PROD_VOL=[31, 62],
    )
    # A second completion on the first well. Input order must not choose the result.
    extra = data.iloc[:1].assign(
        COMPLETION_NAME="T", O_PROD_RATE_BOPD=3, MON_O_PROD_VOL=93
    )
    data = pd.concat([data, extra], ignore_index=True)
    analysis = ProductionAPI10Analysis()
    for frame in (data, data.iloc[::-1]):
        analysis.prepare_production_data({}, frame)
        oil = analysis.output_data_field_production_df.set_index("PRODUCTION_DATETIME")
        rates = analysis.output_data_field_production_rate_df.set_index(
            "PRODUCTION_DATETIME"
        )
        assert oil.shape == rates.shape == (1, 3)
        assert sorted(oil.iloc[0]) == [31, 62, 93]
        assert sorted(rates.iloc[0]) == [1, 2, 3]
        assert oil.columns.equals(rates.columns)


def test_field_total_does_not_skip_missing_interval():
    data = pd.DataFrame(
        {"PRODUCTION_DATETIME": ["2024-01-31"] * 2, "MON_O_PROD_VOL": [31, None]}
    )
    analysis = ProductionAPI10Analysis()
    analysis.prepare_field_production(data, "A")
    assert pd.isna(analysis.output_data_field_production_df["A"].iloc[0])


def test_long_production_uses_api_for_same_name_on_two_leases(wells):
    production = wells.drop(columns="LEASE_NUM").assign(
        YearMonth="2024-01", OIL_BBL=[31, 62]
    )
    leases = wells[["LEASE_NUM"]]
    for metadata in (wells, wells.iloc[::-1]):
        result = aggregate_production_by_lease(production, metadata, leases)
        assert result.set_index("LEASE_NUM").OIL_BBL.to_dict() == {"G1": 31, "G2": 62}
        lookup = map_wells_to_leases(metadata, leases)
        assert [lookup[api]["lease_num"] for api in APIS] == ["G1", "G2"]


def test_wide_production_uses_api_or_refuses_ambiguous_name(wells):
    production = pd.DataFrame({"YearMonth": ["2024-01"], APIS[0]: [31], APIS[1]: [62]})
    result = aggregate_production_by_lease(production, wells, pd.DataFrame())
    assert result.iloc[0].to_dict() == {"YearMonth": "2024-01", "G1": 31, "G2": 62}
    with pytest.raises(ValueError, match="ambiguous.*A"):
        aggregate_production_by_lease(
            production.rename(columns={APIS[0]: "A"}), wells, pd.DataFrame()
        )


def test_ambiguous_name_only_cannot_assign_a_lease(wells):
    production = pd.DataFrame(
        {"YearMonth": ["2024-01"], "WELL_NAME": ["A"], "OIL_BBL": [31]}
    )
    with pytest.raises(ValueError, match="ambiguous.*A"):
        aggregate_production_by_lease(production, wells, pd.DataFrame())


def test_matrix_keeps_api_even_when_name_column_is_first(wells):
    matrix = wells.assign(**{"2024-01": [1, 2]})
    rows = SMEDataLoader()._matrix_to_timeseries(matrix)
    assert "API_WELL_NUMBER" in rows
    assert rows.set_index("API_WELL_NUMBER").OIL_BBL.to_dict() == dict(
        zip(APIS, [31, 62])
    )


def test_drilling_days_same_name_do_not_overwrite_each_other(wells):
    data = wells.assign(YearMonth="2024-01-01", DRILL_DAYS=[2, 3], COMP_DAYS=[1, 4])
    drill, comp, totals = build_dc_day_maps(pd.DataFrame(), data)
    assert drill["2024-01"] == dict(zip(APIS, [2, 3]))
    assert comp["2024-01"] == dict(zip(APIS, [1, 4]))
    assert len(totals) == 2
    processor = DrillingCompletionProcessor()
    assert processor.calculate_efficiency_metrics(data)["well_count"] == 2
    activities = data.assign(Date=data.YearMonth, DRILL_ACTIVITY=data.DRILL_DAYS)
    days = processor.build_monthly_dc_map(activities)
    assert [days["2024-01", api, "DRILL"] for api in APIS] == [2, 3]


@pytest.mark.parametrize("wide", [True, False])
def test_missing_well_volume_does_not_become_a_lease_total(wells, wide):
    wells = wells.assign(WELL_NAME=["A", "B"], LEASE_NUM="G1", STATUS="ACTIVE")
    leases = pd.DataFrame(
        {"LEASE_NUM": ["G1", "G2"], "LEASE_NAME": ["L", "M"], "DEV_NAME": "D"}
    )
    production = pd.DataFrame(
        {"YearMonth": ["2024-01"], "A": [31], "B": [float("nan")]}
    )
    if not wide:
        production = production.melt(
            "YearMonth", var_name="WELL_NAME", value_name="OIL_BBL"
        )
    summary = LeaseGrouper().create_lease_summary(leases, wells, production)
    assert summary.TOTAL_PRODUCTION.isna().all()


@pytest.mark.parametrize(
    "part", ["UNIT_AGT_NUMBER", "UNIT_ALOC_SUFFIX", "PRODUCT_CODE"]
)
def test_forecast_respects_allocations_and_counts_exact_copies(part):
    data = pd.DataFrame(
        {
            "API_WELL_NUMBER": APIS[0],
            "LEASE_NUMBER": "L",
            "COMPLETION_NAME": "A",
            "PRODUCTION_DATE": "202401",
            "PROD_INTERVAL_CD": "S01",
            "UNIT_AGT_NUMBER": "1",
            "UNIT_ALOC_SUFFIX": "1",
            "PRODUCT_CODE": "O",
            "DAYS_ON_PROD": 31,
            "MON_O_PROD_VOL": [31, 62],
        }
    )
    data.loc[1, part] = "G" if part == "PRODUCT_CODE" else "2"
    repeated = pd.concat([data, data.iloc[:1]], ignore_index=True)
    history = prepare_monthly(repeated, "API_WELL_NUMBER", APIS[0])
    assert history.frame.oil_bbl.tolist() == [93]
    assert history.frame.attrs["duplicate_rows_dropped"] == 1
    # Changing the reported product or allocation between months does
    # not imply that a completion failed to report in the intervening month.
    series = pd.concat([data.iloc[:1], data.iloc[1:], data.iloc[:1]], ignore_index=True)
    series["PRODUCTION_DATE"] = ["202401", "202402", "202403"]
    series["DAYS_ON_PROD"] = [31, 29, 31]
    assert not prepare_monthly(series, "API_WELL_NUMBER", APIS[0]).frame.partial.any()
    repeated.loc[2, "MON_O_PROD_VOL"] = 99
    with pytest.raises(DuplicateProductionError, match="MON_O_PROD_VOL"):
        prepare_monthly(repeated, "API_WELL_NUMBER", APIS[0])


def test_missing_report_prevents_field_total_and_subsequent_cumulative():
    analysis = ProductionAPI10Analysis()
    analysis.cfg = {"custom_parameters": {"field_nickname": "F", "boem_fields": "F"}}
    analysis.field_summary = {}
    analysis.output_data_field_production_df = pd.DataFrame(
        {
            "PRODUCTION_DATETIME": ["2024-01-31", "2024-02-29"],
            "A": [31, 29],
            "B": [None, 0],
        }
    )
    analysis.output_data_field_production_rate_df = (
        analysis.output_data_field_production_df.copy()
    )
    analysis.add_production_from_all_wells()
    summary = analysis.production_summary_df
    assert pd.isna(summary["Production Rate, BOPD"].iloc[0])
    assert summary["CUMULATIVE_MONTLY_PRODUCTION_MMbbl"].isna().all()


@pytest.mark.parametrize("header_type", [int, float])
def test_numeric_api_headers_keep_gc478_oil_on_lease(header_type):
    source = (
        Path(__file__).resolve().parents[4]
        / "examples/workflows/bsee-production-summary"
    )
    data = pd.read_csv(source / "ogora2024_GC478.csv")
    wide = (
        data.pivot_table(
            index="PROD_DATE",
            columns="API_WELL_NUMBER",
            values="OIL_PRODUCTION",
            aggfunc="sum",
            fill_value=0,
        )
        .rename(columns=header_type)
        .rename_axis("YearMonth")
        .reset_index()
    )
    wells = data.rename(columns={"LEASE_NUMBER": "LEASE_NUM"})
    result = aggregate_production_by_lease(wide, wells, pd.DataFrame())
    assert result.columns.tolist() == ["YearMonth", "G35662"]
    assert result.G35662.sum() == 10_010_908


def test_drilling_alias_across_sheets_and_first_oil(tmp_path):
    path = tmp_path / "days.xlsx"
    days = pd.DataFrame({"WELL_NAME": ["A"], "DRILL_DAYS": [2], "COMP_DAYS": [1]})
    api = "608124003301"
    month = pd.Timestamp("2024-01-01")
    with pd.ExcelWriter(path) as writer:
        days.assign(
            API_WELL_NUMBER=int(api), WELL_SPUD_DATE=month, TOTAL_DEPTH_DATE=month
        ).to_excel(writer, sheet_name="Totals", index=False)
        days.assign(YearMonth=month).to_excel(writer, sheet_name="Monthly", index=False)

    monthly, totals = SMEDataLoader().load_drilling_completion_data(path)
    assert monthly.API_WELL_NUMBER.tolist() == [api]
    assert totals.WELL_NAME.tolist() == ["A"]
    processor = DrillingCompletionProcessor()
    records, has_monthly = processor.process_dc_totals(totals, monthly)
    assert records == {api: (2, 1, month, month)}
    assert has_monthly == {api: True}
    drill, comp, _ = build_dc_day_maps(totals, monthly)
    assert drill == {"2024-01": {api: 2}}
    assert comp == {"2024-01": {api: 1}}
    production = pd.DataFrame({"YearMonth": [month], "A": [31]})
    assert processor.calculate_first_oil_dates(totals, production) == {api: month}


def test_name_only_totals_match_monthly_api(wells):
    monthly = wells.iloc[:1].assign(YearMonth="2024-01", DRILL_DAYS=2, COMP_DAYS=1)
    totals = monthly.drop(columns=["YearMonth", "API_WELL_NUMBER"])
    records, flags = DrillingCompletionProcessor().process_dc_totals(totals, monthly)
    assert list(records) == [APIS[0]]
    assert flags == {APIS[0]: True}


def test_ambiguous_drilling_name_cannot_identify_monthly_days(wells):
    monthly = pd.DataFrame(
        {
            "WELL_NAME": ["A"],
            "YearMonth": ["2024-01"],
            "DRILL_DAYS": [2],
            "COMP_DAYS": [1],
        }
    )
    with pytest.raises(ValueError, match="ambiguous.*A"):
        build_dc_day_maps(wells, monthly)


def test_ambiguous_production_name_cannot_identify_first_oil(wells):
    production = pd.DataFrame({"YearMonth": ["2024-01"], "A": [31]})
    with pytest.raises(ValueError, match="ambiguous.*A"):
        DrillingCompletionProcessor().calculate_first_oil_dates(wells, production)
