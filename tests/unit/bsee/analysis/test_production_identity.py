"""Two wellbores can share a name, a completion label and a reporting month."""

from pathlib import Path

import numpy as np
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


API = "608114068000"
JAN = pd.Timestamp("2024-01-01")
FEB = pd.Timestamp("2024-02-01")


def _read_days(tmp_path, *sheets):
    path = tmp_path / "drilling.xlsx"
    with pd.ExcelWriter(path) as writer:
        for i, sheet in enumerate(sheets):
            sheet.to_excel(writer, sheet_name=f"Sheet{i}", index=False)
    return SMEDataLoader().load_drilling_completion_data(path)


@pytest.fixture
def well_a():
    return pd.DataFrame({"WELL_NAME": ["A"], "DRILL_DAYS": [2], "COMP_DAYS": [1]})


@pytest.mark.parametrize(
    "lease, development", [("G22222", "Beta"), ("G22222", "Alpha"), ("G11111", "Beta")]
)
def test_conflicting_scope_keeps_name_separate(tmp_path, well_a, lease, development):
    total = well_a.assign(
        API=int(API),
        LEASE_NUM="G11111",
        DEV_NAME="Alpha",
        WELL_SPUD_DATE=JAN,
        TOTAL_DEPTH_DATE=JAN,
    )
    days = well_a.assign(
        YearMonth=JAN, LEASE_NUM=lease, DEV_NAME=development, DRILL_DAYS=7
    )
    monthly, totals = _read_days(tmp_path, total, days)
    for summary, detail in [(totals, monthly), (total, days)]:
        records, flags = DrillingCompletionProcessor().process_dc_totals(
            summary, detail
        )
        assert flags == {API: False, "A": True}
        assert records[API][:2] == (2, 1)
        assert records["A"][:2] == (7, 1)
        assert build_dc_day_maps(summary, detail)[0] == {"2024-01": {"A": 7}}


def test_scope_can_disambiguate_a_shared_name(wells):
    monthly = pd.DataFrame(
        {
            "WELL": ["A"],
            "LEASE_NUM": [np.int32(2)],
            "YearMonth": [JAN],
            "DRILL_DAYS": [np.int32(7)],
            "COMP_DAYS": [0],
        }
    )
    assert build_dc_day_maps(wells, monthly)[0] == {"2024-01": {APIS[1]: 7}}


@pytest.mark.parametrize("with_api", [False, True])
def test_split_and_combined_monthly_sheets_agree(tmp_path, well_a, with_api):
    total = well_a.assign(API=int(API), WELL_SPUD_DATE=JAN, TOTAL_DEPTH_DATE=JAN)
    jan = well_a.assign(YearMonth=JAN)
    feb = well_a.assign(YearMonth=FEB, WELL_NAME="B", DRILL_DAYS=7)
    sheets = [jan.assign(API=int(API)) if with_api else jan, feb]
    for parts in (sheets, sheets[::-1], [pd.concat([jan, feb])]):
        monthly, totals = _read_days(tmp_path, total, *parts)
        records, flags = DrillingCompletionProcessor().process_dc_totals(
            totals, monthly
        )
        assert flags == {API: True, "B": True}
        assert records["B"][:2] == (7, 1)
        assert build_dc_day_maps(totals, monthly)[0] == {
            "2024-01": {API: 2},
            "2024-02": {"B": 7},
        }


@pytest.mark.parametrize("reverse", [False, True])
def test_duplicate_resolved_well_month_refused(tmp_path, well_a, reverse):
    sheets = [
        well_a.assign(API=int(API), YearMonth=JAN, DRILL_DAYS=3),
        well_a.assign(YearMonth="2024-01-31"),
    ]
    monthly, totals = _read_days(tmp_path, *(sheets[::-1] if reverse else sheets))
    with pytest.raises(ValueError, match=f"duplicate.*{API}.*2024-01"):
        build_dc_day_maps(totals, monthly)
    with pytest.raises(ValueError, match=f"duplicate.*{API}.*2024-01"):
        DrillingCompletionProcessor().process_dc_totals(totals, monthly)


def test_first_oil_csv_float_api(tmp_path, well_a):
    path = tmp_path / "oil.csv"
    pd.DataFrame({"YearMonth": [JAN], float(API): [31]}).to_csv(path, index=False)
    prod = pd.read_csv(path, parse_dates=["YearMonth"])
    processor = DrillingCompletionProcessor()
    assert processor.calculate_first_oil_dates(well_a.assign(API=float(API)), prod) == {
        API: JAN
    }


@pytest.mark.parametrize("header", [int(API), float(API), API + ".0"])
def test_first_oil_prefers_api_in_either_order(well_a, header):
    totals = well_a.assign(API=float(API))
    prod = pd.DataFrame(
        {
            "YearMonth": [JAN, FEB],
            header: np.array([31, 0], dtype=np.int32),
            "A": [0, 31],
        }
    )
    first_oil = DrillingCompletionProcessor().calculate_first_oil_dates
    for frame in [prod, prod.iloc[:, ::-1]]:
        assert first_oil(totals, frame) == {API: JAN}
    prod[header] = [0, 31]
    prod["A"] = [31, 0]
    assert first_oil(totals, prod) == {API: FEB}
    prod[header] = np.nan
    assert first_oil(totals, prod) == {}


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(True),
        np.ma.masked,
        np.nan,
        None,
        np.timedelta64(1, "D"),
        np.datetime64("2024-01-01"),
        1 + 2j,
        "broken",
        np.inf,
    ],
)
def test_invalid_well_inputs_refused(well_a, bad):
    monthly = well_a.assign(YearMonth=JAN)
    value = pd.Series([bad], dtype=object)
    for field in ("API", "DRILL_DAYS", "COMP_DAYS", "YearMonth"):
        if field == "YearMonth" and isinstance(bad, np.datetime64):
            continue  # Dates are valid in the date column.
        with pytest.raises(ValueError, match=field):
            build_dc_day_maps(pd.DataFrame(), monthly.assign(**{field: value}))
    prod = pd.DataFrame(
        {"YearMonth": [JAN, FEB], "A": pd.Series([0, bad], dtype=object)}
    )
    with pytest.raises(ValueError, match="A"):
        DrillingCompletionProcessor().calculate_first_oil_dates(well_a, prod)


@pytest.mark.parametrize("field", ["LEASE_NUM", "LEASE_NAME", "DEV_NAME"])
def test_invalid_scope_cannot_become_a_wildcard(well_a, field):
    totals = well_a.assign(
        API=API, LEASE_NUM="G11111", LEASE_NAME="L", DEV_NAME="Alpha"
    )
    for invalid in [
        np.nan,
        None,
        True,
        np.bool_(False),
        np.ma.masked,
        np.timedelta64(1, "D"),
        np.datetime64("2024-01-01"),
        1 + 2j,
        " ",
    ]:
        days = well_a.assign(
            YearMonth=JAN, **{field: pd.Series([invalid], dtype=object)}
        )
        with pytest.raises(ValueError, match=field):
            build_dc_day_maps(totals, days)


def test_first_oil_keeps_text_name_ending_in_dot_zero(well_a):
    prod = pd.DataFrame({"YearMonth": [np.int32(202401)], "A.0": [31]})
    assert DrillingCompletionProcessor().calculate_first_oil_dates(
        well_a.assign(WELL_NAME="A.0"), prod
    ) == {"A.0": JAN}


def test_unscoped_api_copy_cannot_override_a_known_lease(tmp_path, well_a):
    total = well_a.assign(
        API=int(API), LEASE_NUM="G11111", WELL_SPUD_DATE=JAN, TOTAL_DEPTH_DATE=JAN
    )
    jan = well_a.assign(API=int(API), YearMonth=JAN)
    feb = well_a.assign(YearMonth=FEB, LEASE_NUM="G22222", DRILL_DAYS=7)
    monthly, totals = _read_days(tmp_path, total, jan, feb)
    assert build_dc_day_maps(totals, monthly)[0]["2024-02"] == {"A": 7}
