"""PRO-117 (issue 2511), area B: costs and lease ownership.

A loader, filter, merge or group-by that feeds a total must not drop,
duplicate or multiply a row without an error or a count beside the result.
Each ``test_*_fix`` test fails on origin/main (checked by running this file
against a ``git archive origin/main`` extract on PYTHONPATH); the size of the
error it guards is stated in its docstring. The ``boundary`` tests record date
limits that were already correct.
"""

from __future__ import annotations

from datetime import date, datetime

import pandas as pd
import pytest

from worldenergydata.bsee.boem_lease_history import MEMBER_COLUMNS, BoemLeaseSource
from worldenergydata.bsee.boem_lease_holders import LeaseHolders, interest_report

DATED = "SerialRegRawData/mv_serreg_lease_owner_remarks.txt"
PRESENT = "LeaseOwnerRawData/mv_lease_owners_main.txt"


# -- fieldecon production processor -------------------------------------------------


def _production(**overrides):
    data = {
        "API_WELL_NUMBER": ["W1", "W1", "W2"],
        "PROD_DATE": ["2024-01-01", "2024-01-15", "2024-02-29"],
        "OIL_VOLUME": [1000.0, 1200.0, 800.0],
        "WATER_VOLUME": [10.0, 10.0, 10.0],
    }
    data.update(overrides)
    return pd.DataFrame(data)


def test_production_processor_text_volume_fix():
    """Before: "1,234" + "5" summed to the string "1,2345", not 1,239 bbl."""
    from worldenergydata.fieldecon.data.production import (
        ProductionProcessingError,
        ProductionProcessor,
    )

    df = _production(OIL_VOLUME=["1,234", "5", "800"])
    with pytest.raises(ProductionProcessingError, match=r"OIL_VOLUME.*'1,234'"):
        ProductionProcessor(df).aggregate_monthly()


def test_production_processor_plain_text_numbers_are_kept():
    """Numbers stored as text without a separator keep their values."""
    from worldenergydata.fieldecon.data.production import ProductionProcessor

    df = _production(OIL_VOLUME=["1000", "1200", "800"])
    monthly = ProductionProcessor(df).aggregate_monthly()
    assert monthly["MONTHLY_OIL_BBL"].sum() == 3000.0
    assert len(monthly) == 2


def test_production_processor_missing_key_fix():
    """Before: the W2 row (800 of 3,000 bbl, 26.7 %) left every grouped total."""
    from worldenergydata.fieldecon.data.production import (
        ProductionProcessingError,
        ProductionProcessor,
    )

    df = _production(API_WELL_NUMBER=["W1", "W1", None])
    proc = ProductionProcessor(df)
    for call in (
        proc.aggregate_monthly,
        proc.identify_first_oil,
        proc.generate_production_summary,
    ):
        with pytest.raises(ProductionProcessingError, match="API_WELL_NUMBER.*800"):
            call()


def test_production_processor_blank_date_fix():
    """Before: a blank PROD_DATE row (1,200 of 3,000 bbl) left the monthly total."""
    from worldenergydata.fieldecon.data.production import (
        ProductionProcessingError,
        ProductionProcessor,
    )

    df = _production(PROD_DATE=["2024-01-01", "", "2024-02-29"])
    with pytest.raises(ProductionProcessingError, match="PROD_DATE.*1200"):
        ProductionProcessor(df).aggregate_monthly()


def test_production_processor_unreadable_date_names_the_column():
    from worldenergydata.fieldecon.data.production import (
        ProductionProcessingError,
        ProductionProcessor,
    )

    df = _production(PROD_DATE=["2024-01-01", "2024-13-45", "2024-02-29"])
    with pytest.raises(ProductionProcessingError, match="PROD_DATE"):
        ProductionProcessor(df).aggregate_monthly()


def test_production_processor_boundary_leap_day_and_month_end():
    """Leap day and month end fall in their own month; nothing is dropped."""
    from worldenergydata.fieldecon.data.production import ProductionProcessor

    df = _production(
        API_WELL_NUMBER=["W1", "W1", "W1"],
        PROD_DATE=["2024-01-01", "2024-01-31", "2024-02-29"],
    )
    monthly = ProductionProcessor(df).aggregate_monthly()
    assert monthly["MONTHLY_OIL_BBL"].tolist() == [2200.0, 800.0]
    assert [str(p) for p in monthly["YEAR_MONTH"]] == ["2024-01", "2024-02"]


# -- fieldecon BSEE production adapter ----------------------------------------------


def test_production_adapter_unmapped_lease_fix(tmp_path):
    """Before: an unmapped lease (DEV_NAME None) lost 800 of 3,000 bbl (26.7 %)."""
    from worldenergydata.fieldecon.adapters.bsee_adapter import (
        AdapterError,
        LeaseMapping,
        ProductionAdapter,
    )

    path = tmp_path / "production.csv"
    path.write_text(
        "LEASE_NUMBER,PROD_DATE,OIL_VOLUME,WATER_VOLUME\n"
        "G00001,2024-01-01,1000,0\n"
        "G00001,2024-02-01,1200,0\n"
        "G00002,2024-01-01,800,0\n",
        encoding="utf-8",
    )
    mapping = LeaseMapping("G00001", "Lease G00001", "Dev A", "subsea15", 5000.0)
    adapter = ProductionAdapter(str(path), [mapping])
    adapter.load()
    adapter.enhance_with_lease_info()
    with pytest.raises(AdapterError, match="DEV_NAME.*1 row.*800"):
        adapter.aggregate_monthly(by="DEV_NAME")


def test_production_adapter_quoted_thousands_fix(tmp_path):
    """Before: "1,234" read as text and the monthly sum became "1,2345"."""
    from worldenergydata.fieldecon.adapters.bsee_adapter import (
        AdapterError,
        ProductionAdapter,
    )

    path = tmp_path / "production.csv"
    path.write_text(
        "LEASE_NUMBER,PROD_DATE,OIL_VOLUME,WATER_VOLUME\n"
        'G00001,2024-01-01,"1,234",0\n'
        "G00001,2024-01-15,5,0\n",
        encoding="utf-8",
    )
    adapter = ProductionAdapter(str(path))
    adapter.load()
    with pytest.raises(AdapterError, match="OIL_VOLUME.*'1,234'"):
        adapter.aggregate_monthly(by="LEASE_NUMBER")


# -- fieldecon unified-to-FieldEcon contract ---------------------------------------------


def _unified(oil):
    return pd.DataFrame(
        {
            "region": ["x", "x"],
            "field_name": ["F", "F"],
            "year": [2024, 2024],
            "month": [1, 2],
            "oil_bbl": oil,
            "gas_mcf": [0.0, 0.0],
            "water_bbl": [0.0, 0.0],
        }
    )


def test_contract_thousands_separator_fix():
    """Before: "1,234" became NaN, so 1,234 of 1,239 bbl (99.6 %) left the total."""
    from worldenergydata.fieldecon.adapters.contract import (
        FieldEconContractError,
        to_fieldecon_production,
    )

    with pytest.raises(FieldEconContractError, match=r"oil_bbl.*'1,234'"):
        to_fieldecon_production(_unified(["1,234", "5"]))


def test_contract_blank_volume_stays_absent():
    from worldenergydata.fieldecon.adapters.contract import to_fieldecon_production

    out = to_fieldecon_production(_unified([None, 5.0]))
    assert out["MONTHLY_OIL_BBL"].isna().tolist() == [True, False]


# -- fieldecon cash flow --------------------------------------------------------------


def _engine():
    from worldenergydata.fieldecon.analysis.cashflow import CashflowEngine
    from worldenergydata.fieldecon.core.config import AssumptionsManager

    return CashflowEngine(AssumptionsManager(), "subsea15")


def test_cashflow_duplicate_month_fix():
    """Before (no fiscal deck): two 2025-01 rows kept only the last.

    1,000 of 1,500 bbl (66.7 %) and 70,000 of 105,000 USD revenue were lost.
    """
    from worldenergydata.fieldecon.analysis.cashflow import CashflowError

    production = pd.DataFrame(
        {"YEAR_MONTH": ["2025-01", "2025-01"], "MONTHLY_OIL_BBL": [1000.0, 500.0]}
    )
    with pytest.raises(CashflowError, match="Duplicate production months"):
        _engine().generate_monthly_cashflow(
            production,
            {"drilling_monthly": {"2025-01": 1.0}},
            {"2025-01": 70.0},
            datetime(2025, 1, 1),
        )


def test_cashflow_default_price_is_counted_fix():
    """Before: a month absent from the WTI deck was priced at 75 USD/BBL, unreported."""
    engine = _engine()
    production = pd.DataFrame(
        {"YEAR_MONTH": ["2025-01", "2025-02"], "MONTHLY_OIL_BBL": [100.0, 100.0]}
    )
    engine.generate_monthly_cashflow(
        production,
        {"drilling_monthly": {"2025-01": 1.0}, "completions_monthly": {"2025-01": 1}},
        {"2025-01": 70.0},
        datetime(2025, 1, 1),
    )
    assert any(
        "1 production month(s) have no WTI price" in n for n in engine.cost_notes
    )


# -- decommissioning ---------------------------------------------------------------


def _facility(fid, depth):
    return {
        "FACILITY_ID": fid,
        "HOST_TYPE": "SPAR",
        "COUNTRY": "United States",
        "US_GOM_FLAG": "Y",
        "WATER_DEPTH_M": depth,
    }


def test_facility_liability_missing_depth_and_duplicate_are_counted_fix():
    """Before: neither was counted.

    A spar with no depth is priced at 0 m: 50.0 instead of 54.5 MUSD at 1,500 m
    (understated by 4.5 MUSD, 8.3 %). A repeated FACILITY_ID is priced twice.
    """
    from worldenergydata.decommissioning.facility_liability import price_portfolio

    df = pd.DataFrame([_facility(1, 1500.0), _facility(2, None), _facility(1, 1500.0)])
    result = price_portfolio(df)
    assert result["counts"]["modeled"] == 3
    assert result["counts"]["missing_water_depth"] == 1
    assert result["counts"]["duplicate_facility_id"] == 1
    assert result["total_musd"] == pytest.approx(54.5 + 50.0 + 54.5)


def _abex_row(percentile, value):
    return {
        "REGION": "GoM",
        "SCOPE": "installed",
        "ASSET_OR_LEASE": "G01",
        "ASSET_CLASS": "well",
        "PERCENTILE": percentile,
        "WATER_DEPTH_M": "1000",
        "ASSET_COUNT": "2",
        "STRUCTURE_TYPE": "",
        "PIPELINE_KM": "",
        "ESTIMATE_USD_MM": value,
        "ACCESSED_DATE": "2026-12-14",
    }


def test_abex_comparison_duplicate_fix():
    """Before: a second G01 well P50 row (9.0) replaced the first (1.0) in the mean."""
    from worldenergydata.decommissioning.abex import comparison_report

    rows = [
        _abex_row("P50", "1.0"),
        _abex_row("P70", "2.0"),
        _abex_row("P90", "3.0"),
        _abex_row("P50", "9.0"),
    ]
    with pytest.raises(ValueError, match="Duplicate installed estimate for G01"):
        comparison_report(rows)


# -- field development well economics ------------------------------------------


def test_revenue_map_thousands_separator_fix(tmp_path):
    """Before: "1,234.5" was skipped; the well lost 1,234.5 MM USD of revenue."""
    from worldenergydata.field_development.well_economics import load_revenue_map

    path = tmp_path / "bench.csv"
    path.write_text(
        'api12,est_revenue_mm,revenue_flag\n608124006001,"1,234.5",\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="'1,234.5' is not a number"):
        load_revenue_map(path)


def test_revenue_map_conflicting_duplicate_fix(tmp_path):
    """Before: the second row (10.0) replaced the first (2,324.5) without a message."""
    from worldenergydata.field_development.well_economics import load_revenue_map

    path = tmp_path / "bench.csv"
    path.write_text(
        "api12,est_revenue_mm,revenue_flag\n"
        "608124006001,2324.5,\n"
        "608124006001,10.0,\n"
        "608124006603,,\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="repeats with a different revenue"):
        load_revenue_map(path)


# -- lease ownership -------------------------------------------------------------


def _lease_source(root, dated_rows, lease_eff="1/1/2000", status="PROD", end=""):
    records = {
        DATED: dated_rows,
        PRESENT: [],
        "LABRawData/mv_lease_area_block.txt": [
            f'"G11111","MC","1","{status}",{lease_eff},{end},"100"'
        ],
        "SerialRegRawData/mv_serreg_leases.txt": [
            f'"G11111",{lease_eff},,"{status}"' + ',""' * 12
        ],
        "SerialRegRawData/mv_serreg_companies.txt": [
            f'"{co}",1/1/1990,"Company {co}"' for co in ("1", "2")
        ],
    }
    for member, rows in records.items():
        header = ",".join(f'"{c}"' for c in MEMBER_COLUMNS[member])
        path = root / member
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\r\n".join([header, *rows]) + "\r\n", encoding="cp1252")
    return BoemLeaseSource(root)


def _dated(lease, eff, app, company, pct):
    return f'"1",{eff},"{company}",{app},"{lease}",1/1/1990,"{pct}","",""'


def test_interest_report_counts_rows_without_lease_number_fix(tmp_path):
    """Before: an owner record with a blank LEASE_NUMBER was in no check, uncounted."""
    source = _lease_source(
        tmp_path,
        [
            _dated("G11111", "1/1/2000", "1/1/2000", "1", "100"),
            _dated("", "1/1/2000", "1/1/2000", "2", "40"),
        ],
    )
    report = interest_report(source)
    assert report["by_table"][DATED]["rows_without_lease_number"] == 1
    assert report["by_table"][DATED]["leases_checked"] == 1


def test_lease_holders_boundary_first_last_and_leap_day(tmp_path):
    """Already correct: first and last day are inclusive; a leap-day assignment holds."""
    source = _lease_source(
        tmp_path,
        [
            _dated("G11111", "2/29/2000", "2/29/2000", "1", "100"),
            _dated("G11111", "2/29/2004", "3/1/2004", "2", "100"),
        ],
        lease_eff="2/29/2000",
        status="EXPIR",
        end="12/31/2010",
    )
    holders = LeaseHolders(source, "G11111")
    first = holders.on(date(2000, 2, 29))
    assert first["status"] == "listed"
    assert [h["company_number"] for h in first["holders"]] == ["1"]
    assert holders.on(date(2000, 2, 28))["status"] == "not_in_force"
    assert [h["company_number"] for h in holders.on(date(2004, 2, 28))["holders"]] == [
        "1"
    ]
    assert [h["company_number"] for h in holders.on(date(2004, 2, 29))["holders"]] == [
        "2"
    ]
    assert holders.on(date(2010, 12, 31))["status"] == "listed"
    assert holders.on(date(2011, 1, 1))["status"] == "not_in_force"


def test_lease_percent_with_thousands_separator_raises(tmp_path):
    """Already correct: an unparseable share raises instead of counting as 0 %."""
    source = _lease_source(
        tmp_path, [_dated("G11111", "1/1/2000", "1/1/2000", "1", "1,000")]
    )
    with pytest.raises(ValueError):
        LeaseHolders(source, "G11111").on(date(2001, 1, 1))
