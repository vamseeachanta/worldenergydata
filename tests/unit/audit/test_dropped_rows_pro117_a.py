"""PRO-117 area A: rows dropped, repeated or misread before a production total.

Refs vamseeachanta/worldenergydata#2511. Each test feeds synthetic rows
through the real code path with one of the five probes (unreadable date,
unknown field name, duplicate, missing key, thousands separator) and checks
that the loss is raised or counted beside the result. The boundary tests at
the end record date filters that were already correct.
"""

from __future__ import annotations

import pickle
from datetime import date

import pandas as pd
import pytest

from worldenergydata.bsee.analysis import field_revenue
from worldenergydata.bsee.analysis.all_fields_runner import AllFieldsRunner
from worldenergydata.bsee.analysis.financial.lease_grouper import (
    UNMAPPED_LEASE,
    aggregate_production_by_lease,
)
from worldenergydata.bsee.data.production.production_data_sources import (
    ProductionDataFromSources,
)
from worldenergydata.bsee.data.sources.bin.ogor_production_loader import (
    OGOR_COLUMN_NAMES,
    to_runner_schema,
)
from worldenergydata.bsee.fieldreserves_loader import field_reserves
from worldenergydata.production.unified.adapters.base import (
    AbstractProductionAdapter,
)
from worldenergydata.production.unified.normalizer import Normalizer
from worldenergydata.production.unified.query import ProductionResult
from worldenergydata.ukcs.production.field_production import (
    UKCSFieldProductionLoader,
)
from worldenergydata.well_production_dashboard.well_production import (
    FieldAggregator,
)

pytestmark = pytest.mark.unit


def _ogor_row(date_value, oil, field="MC807", api="608054010300"):
    values = dict.fromkeys(OGOR_COLUMN_NAMES, "")
    values.update(
        LEASE_NUMBER="G12345",
        COMPLETION_NAME="E001",
        PRODUCTION_DATE=date_value,
        DAYS_ON_PROD=30,
        PRODUCT_CODE="O",
        MON_O_PROD_VOL=oil,
        MON_G_PROD_VOL=10.0,
        MON_WTR_PROD_VOL=1.0,
        API_WELL_NUMBER=api,
        SORT_NAME="OPERATOR A",
        BOEM_FIELD=field,
        INJECTION_VOLUME=0.0,
    )
    return [values[name] for name in OGOR_COLUMN_NAMES]


def _ogor_frame(rows):
    return pd.DataFrame(rows, columns=OGOR_COLUMN_NAMES)


# --- BSEE OGOR loader ------------------------------------------------------


def test_ogor_runner_schema_counts_thousands_separator_and_bad_month():
    # Before: "1,234" became 0.0 and 202413 became PROD_YEAR 2024 silently;
    # the field total was short by 1,234 bbl (1 of 3 rows).
    raw = _ogor_frame(
        [
            _ogor_row(202401, 1000.0),
            _ogor_row(202402, "1,234"),
            _ogor_row(202413, 500.0),
        ]
    )
    out = to_runner_schema(raw)
    assert len(out) == 3
    assert out.attrs["unparsed_values"] == {
        "PRODUCTION_DATE": 1,
        "MON_O_PROD_VOL": 1,
    }
    assert out["MON_O_PROD_VOL"].sum() == pytest.approx(1500.0)
    assert out["PROD_YEAR"].isna().sum() == 1


def test_all_fields_runner_counts_rows_without_field_code():
    # Before: the group-by dropped the row with no field code; the basin
    # cumulative was short by 250 bbl (1 of 3 rows) with no count.
    production = pd.DataFrame(
        {
            "FIELD_NAME_CODE": ["MC807", "MC807", None],
            "API_WELL_NUMBER": ["1", "2", "3"],
            "PROD_YEAR": [2023, 2024, 2024],
            "MON_O_PROD_VOL": [1000.0, 2000.0, 250.0],
            "MON_G_PROD_VOL": [0.0, 0.0, 0.0],
            "MON_WTR_PROD_VOL": [0.0, 0.0, 0.0],
            "DAYS_ON_PROD": [30, 30, 30],
            "OPERATOR": ["A", "A", "A"],
        }
    )

    class _Resolver:
        def resolve(self, code):
            return code

    class _Era:
        def classify_field(self, apis):
            return "UNKNOWN"

    result = AllFieldsRunner(_Resolver(), _Era()).run(production)
    assert result["CUM_OIL_MMBBL"].sum() == pytest.approx(0.003)
    assert result.attrs["dropped_rows"]["rows"] == 1
    assert result.attrs["dropped_rows"]["oil_bbl"] == pytest.approx(250.0)


def test_field_revenue_counts_unparseable_volume_and_unpriced_rows(tmp_path):
    # Before: "1,234" was priced as 0 (revenue short by 1,234 bbl x $70 =
    # $86,380) and the unpriced month appeared only in a log line.
    raw = _ogor_frame(
        [
            _ogor_row(202401, 1000.0),
            _ogor_row(202401, "1,234"),
            _ogor_row(199001, 400.0),
        ]
    )
    with open(tmp_path / "ogora2024delimit.bin", "wb") as handle:
        pickle.dump(raw, handle)
    out = field_revenue._build_field_revenue(
        data_dir=tmp_path,
        prices={202401: 70.0},
        vol_col="MON_O_PROD_VOL",
        out_col="GROSS_OIL_REVENUE_MM_USD",
        out_columns=["FIELD_NAME_CODE", "GROSS_OIL_REVENUE_MM_USD"],
        vol_factor=1.0,
        vol_unit="bbl oil",
        start_year=2024,
        end_year=2024,
    )
    assert out["GROSS_OIL_REVENUE_MM_USD"].sum() == pytest.approx(0.07)
    excluded = out.attrs["rows_excluded"]
    assert excluded["unparsed_volume_rows"] == 1
    assert excluded["unpriced_rows"] == 1
    assert excluded["unpriced_volume"] == pytest.approx(400.0)


def test_apply_field_revenue_refuses_duplicate_revenue_keys():
    # Before: a revenue frame with two rows for MC807 (one with a trailing
    # space) duplicated the MC807 result row, doubling its CUM_OIL (2 rows).
    result = pd.DataFrame({"FIELD_CODE": ["MC807"], "CUM_OIL_MMBBL": [10.0]})
    revenue = pd.DataFrame(
        {
            "FIELD_NAME_CODE": ["MC807", "MC807 "],
            "GROSS_OIL_REVENUE_MM_USD": [1.0, 2.0],
        }
    )
    with pytest.raises(pd.errors.MergeError):
        field_revenue.apply_field_revenue(result, revenue)
    gas = revenue.rename(
        columns={"GROSS_OIL_REVENUE_MM_USD": "GROSS_GAS_REVENUE_MM_USD"}
    )
    with pytest.raises(pd.errors.MergeError):
        field_revenue.apply_field_gas_revenue(result, gas)


def test_api12_revenue_table_refuses_thousands_separator(monkeypatch):
    # Before: "1,234" bbl became 0 and the revenue total was short by
    # 1,234 bbl x $75 = $92,550 (1 of 2 rows).
    from worldenergydata.bsee.analysis import production_api12

    prices = pd.DataFrame(
        {"Month": pd.to_datetime(["2024-01-01", "2024-02-01"]), "WTI_USD": [75.0] * 2}
    )
    monkeypatch.setattr(
        production_api12, "load_extended_wti_prices", lambda through_date: prices
    )
    analysis = production_api12.ProductionAPI12Analysis.__new__(
        production_api12.ProductionAPI12Analysis
    )
    frame = pd.DataFrame(
        {"PRODUCTION_DATE": [202401, 202402], "MON_O_PROD_VOL": [100.0, "1,234"]}
    )
    with pytest.raises(ValueError, match="MON_O_PROD_VOL has 1 unparseable"):
        analysis._generate_revenue_table_from_wti({}, frame)
    ok = analysis._generate_revenue_table_from_wti(
        {}, frame.assign(MON_O_PROD_VOL=[100.0, None])
    )
    assert ok["Revenue (USD)"].iloc[-1] == "$7,500.00"


def test_production_csv_refuses_unknown_oil_column():
    # Before: a CSV naming oil "OIL_BBL" got a defaulted zero oil column;
    # the well total read 0 instead of 1,500 bbl (2 of 2 rows).
    frame = pd.DataFrame(
        {
            "API_WELL_NUMBER": ["608054010300"] * 2,
            "PRODUCTION_DATE": [202401, 202402],
            "OIL_BBL": [1000, 500],
        }
    )
    with pytest.raises(ValueError, match="no oil volume column"):
        ProductionDataFromSources()._normalize_production_csv(frame)


def test_production_csv_refuses_thousands_separator():
    # Before: "1,234" became 0; the well total was 1,000 instead of
    # 2,234 bbl (1 of 2 rows).
    frame = pd.DataFrame(
        {
            "API_WELL_NUMBER": ["608054010300"] * 2,
            "PROD_DATE": [202401, 202402],
            "OIL_PRODUCTION": [1000, "1,234"],
        }
    )
    with pytest.raises(ValueError, match="MON_O_PROD_VOL has 1 unparseable"):
        ProductionDataFromSources()._normalize_production_csv(frame)
    clean = ProductionDataFromSources()._normalize_production_csv(
        frame.assign(OIL_PRODUCTION=[1000, 1234])
    )
    assert clean["MON_O_PROD_VOL"].sum() == 2234
    assert clean["DAYS_ON_PROD"].dtype.kind == "i"


# --- Unified production normalizer ----------------------------------------


def _unified_rows():
    return pd.DataFrame(
        {
            "region": ["ncs", "ncs", "ncs", "ncs"],
            "field_name": ["A", "A", None, "A"],
            "year": [2024, 2024, 2024, 2024],
            "month": [1, 2, 1, 1],
            "oil_bbl": [100.0, "1,234", 50.0, 100.0],
            "gas_mcf": [0.0] * 4,
            "water_bbl": [0.0] * 4,
            "condensate_bbl": [0.0] * 4,
            "source": ["s"] * 4,
        }
    )


def test_unified_normalizer_reports_dropped_and_repeated_rows():
    # Before: "1,234" became NaN (cumulative short by 1,234 bbl), the row
    # with no field name (50 bbl) left the summary, and the repeated
    # January row (100 bbl) was summed twice; none was reported.
    normalizer = Normalizer()
    data = normalizer.normalize(_unified_rows())
    issues = {issue["kind"]: issue for issue in data.attrs["row_issues"]}
    assert issues["unparsed_value"]["column"] == "oil_bbl"
    assert issues["unparsed_value"]["rows"] == 1
    assert issues["missing_key"]["rows"] == 1
    assert issues["missing_key"]["oil_bbl"] == pytest.approx(50.0)
    assert issues["duplicate_row"]["rows"] == 1
    assert issues["duplicate_row"]["oil_bbl"] == pytest.approx(100.0)
    assert "row_issues" in ProductionResult.__dataclass_fields__


# --- UKCS -----------------------------------------------------------------


def _ukcs_raw(fields, months):
    return pd.DataFrame(
        {
            "FieldName": fields,
            "Year": [2024] * len(fields),
            "Month": months,
            "OilProduction (Thousand Tonnes)": [1.0] * len(fields),
            "GasProduction (MMscf)": [1.0] * len(fields),
            "WaterProduction (Thousand Tonnes)": [1.0] * len(fields),
        }
    )


def test_ukcs_annual_aggregate_refuses_duplicate_month():
    # Before: a repeated January row doubled it; the annual oil total was
    # 3 x 7,330 bbl instead of 2 x 7,330 bbl (1 of 3 rows repeated).
    loader = UKCSFieldProductionLoader()
    df = loader.load(_ukcs_raw(["FORTIES"] * 3, [1, 1, 2]))
    with pytest.raises(ValueError, match="duplicate UKCS field/year/month"):
        loader.annual_aggregate(df)


def test_ukcs_annual_aggregate_refuses_row_without_field():
    # Before: the group-by dropped the row with no field name (7,330 bbl,
    # 1 of 2 rows) from every annual total.
    loader = UKCSFieldProductionLoader()
    raw = _ukcs_raw(["FORTIES", None], [1, 2])
    df = raw.rename(columns={"FieldName": "field", "Year": "year", "Month": "month"})
    with pytest.raises(ValueError, match="no field name or year"):
        loader.annual_aggregate(df)
    with pytest.raises(ValueError, match="FieldName"):
        loader.load(raw)


# --- Reserves -------------------------------------------------------------


def test_field_reserves_refuses_two_estimates_for_one_year():
    # Before: two 2022 rows for MC807 returned whichever sorted last as the
    # latest estimate (remaining oil 10 or 12 MMbbl, an error of 2 MMbbl).
    columns = {
        "FIELD_NAME_CODE": ["MC807", "MC807", "MC807"],
        "FIELD_CLASS": ["PDP"] * 3,
        "YEAR": pd.array([2021, 2022, 2022], dtype="Int64"),
        "DISCOVERY_YEAR": pd.array([1990] * 3, dtype="Int64"),
    }
    for name in (
        "ORIGINAL_OIL_RESERVES",
        "ORIGINAL_GAS_RESERVES",
        "ORIGINAL_BOE",
        "CUMULATIVE_OIL",
        "CUMULATIVE_GAS",
        "CUMULATIVE_BOE",
        "REMAINING_GAS_RESERVES",
        "REMAINING_BOE",
    ):
        columns[name] = pd.array([1.0] * 3, dtype="Float64")
    columns["REMAINING_OIL_RESERVES"] = pd.array([9e6, 10e6, 12e6], dtype="Float64")
    history = pd.DataFrame(columns)
    with pytest.raises(ValueError, match="repeated year"):
        field_reserves("MC807", history)
    assert field_reserves("MC807", history.iloc[:2])["remaining_oil_mmbbl"] == 10.0


# --- Lease and field rollups ----------------------------------------------


def test_lease_rollup_long_format_keeps_unmapped_wells():
    # Before: long-format production raised TypeError (it was routed to the
    # wide-format branch); a route to the old long branch would have dropped
    # well B (50 of 150 bbl) with no lease.
    production = pd.DataFrame(
        {
            "YearMonth": ["2024-01", "2024-01", "2024-02"],
            "WELL_NAME": ["A", "B", "A"],
            "OIL_BBL": [100.0, 50.0, 70.0],
        }
    )
    wells = pd.DataFrame({"WELL_NAME": ["A"], "LEASE_NUM": ["G1"]})
    out = aggregate_production_by_lease(production, wells, pd.DataFrame())
    assert out["OIL_BBL"].sum() == pytest.approx(220.0)
    unmapped = out[out["LEASE_NUM"] == UNMAPPED_LEASE]
    assert unmapped["OIL_BBL"].sum() == pytest.approx(50.0)


def test_field_rollup_counts_missing_date_and_repeated_rows():
    # Before: the by-date group-by dropped the undated row (40 bbl) and
    # summed the repeated W1 January row twice (100 bbl), with no count.
    wells = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-01-31", "2024-01-31", None, "2024-01-31"]),
            "well_id": ["W1", "W2", "W3", "W1"],
            "oil_production": [100.0, 60.0, 40.0, 100.0],
            "gas_production": [0.0] * 4,
            "water_production": [0.0] * 4,
        }
    )
    for method in (
        FieldAggregator.aggregate_field_data,
        FieldAggregator.rollup_field_data,
    ):
        issues = method(wells, "F").attrs["row_issues"]
        assert issues["missing_date_rows"] == 1
        assert issues["missing_date_oil"] == pytest.approx(40.0)
        assert issues["duplicate_well_date_rows"] == 1


# --- Date-filter boundaries (already correct on main) ---------------------


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        ("2024-01", "2024-12", 12),  # first and last month inclusive
        ("2024-02", "2024-02", 1),  # leap-year February alone
        ("2023-12", "2024-01", 2),  # year end
        ("2025-01", None, 0),
    ],
)
def test_unified_date_filter_bounds_are_inclusive(start, end, expected):
    frame = pd.DataFrame(
        {
            "year": [2023] + [2024] * 12,
            "month": [12, *range(1, 13)],
        }
    )
    out = AbstractProductionAdapter._filter_by_date(frame, start, end)
    assert len(out) == expected


def test_api12_month_end_dates_include_leap_day():
    from worldenergydata.common.legacy.data import DateTimeUtility

    utility = DateTimeUtility()
    assert utility.last_day_of_month(date(2024, 2, 1)) == date(2024, 2, 29)
    assert utility.last_day_of_month(date(2023, 2, 1)) == date(2023, 2, 28)
    assert utility.last_day_of_month(date(2024, 12, 1)) == date(2024, 12, 31)
