"""Volume conservation where production rows are deduplicated or joined.

Each case builds a small fixture with two wells on one lease in the same month
(and, where it matters, a well or lease the metadata does not know) and checks
that the volume summed after the step equals the volume summed before it.
"""

import pandas as pd
import pytest

from worldenergydata.bsee.analysis.financial.data_loader import SMEDataLoader
from worldenergydata.bsee.analysis.financial.lease_grouper import (
    UNMAPPED_LEASE,
    aggregate_production_by_lease,
)
from worldenergydata.bsee.analysis.production_api10 import ProductionAPI10Analysis
from worldenergydata.common.legacy.ong_fd_production import (
    prepare_field_production as legacy_prepare_field_production,
)


def _volume(frame: pd.DataFrame, exclude=("PRODUCTION_DATETIME",)) -> float:
    columns = [c for c in frame.columns if c not in exclude]
    return float(frame[columns].sum(numeric_only=True).sum())


def test_api10_field_production_keeps_equal_volumes_in_one_month():
    # Two wellbores under one completion name, same month, same volume.
    rows = pd.DataFrame(
        {
            "COMPLETION_NAME": ["S01", "S01", "S01"],
            "PRODUCTION_DATETIME": ["2023-01-31", "2023-01-31", "2023-02-28"],
            "O_PROD_RATE_BOPD": [100.0, 100.0, 90.0],
            "MON_O_PROD_VOL": [3100.0, 3100.0, 2520.0],
        }
    )
    analysis = ProductionAPI10Analysis()
    analysis.prepare_field_production(rows, "S01")
    out = analysis.output_data_field_production_df
    assert _volume(out) == rows.MON_O_PROD_VOL.sum()
    assert out.PRODUCTION_DATETIME.is_unique


def test_legacy_field_production_conserves_across_completions():
    a = pd.DataFrame(
        {
            "PRODUCTION_DATETIME": ["2023-01-31", "2023-02-28"],
            "MON_O_PROD_VOL": [1000.0, 900.0],
        }
    )
    # Second completion: two wellbores in January with equal volume.
    b = pd.DataFrame(
        {
            "PRODUCTION_DATETIME": ["2023-01-31", "2023-01-31", "2023-02-28"],
            "MON_O_PROD_VOL": [500.0, 500.0, 450.0],
        }
    )
    out = legacy_prepare_field_production(a, "A", None)
    out = legacy_prepare_field_production(b, "B", out)
    assert out["A"].sum() == a.MON_O_PROD_VOL.sum()
    assert out["B"].sum() == b.MON_O_PROD_VOL.sum()
    assert out.PRODUCTION_DATETIME.is_unique


@pytest.fixture
def wells():
    return pd.DataFrame(
        {"WELL_NAME": ["W1", "W2", "W3"], "LEASE_NUM": ["G1", "G1", "G2"]}
    )


def test_lease_aggregation_wide_keeps_unmapped_wells(wells):
    production = pd.DataFrame(
        {
            "YearMonth": ["2023-01-01", "2023-02-01"],
            "W1": [100.0, 90.0],
            "W2": [100.0, 80.0],
            "W3": [40.0, 30.0],
            "W9": [7.0, 5.0],  # no lease in the well table
        }
    )
    out = aggregate_production_by_lease(production, wells, pd.DataFrame())
    assert _volume(out, exclude=("YearMonth",)) == _volume(
        production, exclude=("YearMonth",)
    )
    assert out[UNMAPPED_LEASE].sum() == 12.0
    assert out["G1"].tolist() == [200.0, 170.0]


def test_filter_by_development_does_not_repeat_rows():
    production = pd.DataFrame(
        {
            "LEASE_NUM": ["G1", "G1", "G2"],
            "YEAR_MONTH": ["2023-01", "2023-01", "2023-01"],
            "OIL_BBL": [100.0, 250.0, 40.0],
        }
    )
    # G1 is listed twice for the same development.
    leases = pd.DataFrame(
        {
            "LEASE_NUM": ["G1", "G1", "G2"],
            "DEV_NAME": ["DEV_A", "DEV_A", "DEV_B"],
            "LEASE_NAME": ["one", "one again", "two"],
        }
    )
    loader = SMEDataLoader()
    out_a = loader.filter_by_development(production, "DEV_A", leases)
    out_b = loader.filter_by_development(production, "DEV_B", leases)
    assert out_a.OIL_BBL.sum() + out_b.OIL_BBL.sum() == production.OIL_BBL.sum()
