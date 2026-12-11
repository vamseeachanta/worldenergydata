"""Former silent synthetic fallbacks found by the AIECO1 phase-0 sweep.

Each surface now raises by default when its real source is missing and only
returns invented data on an explicit opt-in, labelled as synthetic. All
inputs below are invented test values, not observations.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd
import pytest

from worldenergydata.common.exceptions import (
    DataSourceError,
    DataSourceNotConfiguredError,
)


# ---------------------------------------------------------------------------
# Shared error type
# ---------------------------------------------------------------------------


def test_error_names_source_configuration_and_opt_in():
    err = DataSourceNotConfiguredError(
        source="demo.source",
        configure="DEMO_PATH=<file>",
        opt_in="synthetic=True",
        reason="file not found",
    )
    assert isinstance(err, DataSourceError)
    assert err.code == "SOURCE_NOT_CONFIGURED"
    text = str(err)
    for part in ("demo.source", "file not found", "DEMO_PATH=<file>", "synthetic=True"):
        assert part in text
    assert err.to_dict()["context"]["synthetic_opt_in"] == "synthetic=True"


# ---------------------------------------------------------------------------
# well_production_dashboard.QueryOptimizer.get_well_data_optimized
# ---------------------------------------------------------------------------


def _optimizer(allow_synthetic: bool):
    """A QueryOptimizer without its data-loading constructor side effects."""
    from worldenergydata.well_production_dashboard.query_optimizer import (
        QueryOptimizer,
    )

    opt = QueryOptimizer.__new__(QueryOptimizer)
    opt.allow_synthetic = allow_synthetic
    opt.data_path = Path("absent-bsee-data")
    opt._well_index = {"608124003301": {"well": "known"}}
    opt.hierarchical_loader = MagicMock()
    opt.hierarchical_loader.load_well_production.side_effect = AttributeError(
        "no production loader"
    )
    return opt


def test_query_optimizer_loader_failure_raises_by_default():
    opt = _optimizer(allow_synthetic=False)
    with pytest.raises(DataSourceNotConfiguredError) as excinfo:
        opt.get_well_data_optimized("608124003301")
    assert "QueryOptimizer(allow_synthetic=True)" in str(excinfo.value)
    assert isinstance(excinfo.value.__cause__, AttributeError)


def test_query_optimizer_empty_result_raises_by_default():
    opt = _optimizer(allow_synthetic=False)
    opt.hierarchical_loader.load_well_production.side_effect = None
    opt.hierarchical_loader.load_well_production.return_value = pd.DataFrame()
    with pytest.raises(DataSourceNotConfiguredError, match="no production rows"):
        opt.get_well_data_optimized("608124003301")


def test_query_optimizer_opt_in_returns_labelled_mock():
    from datetime import datetime

    opt = _optimizer(allow_synthetic=True)
    df = opt.get_well_data_optimized(
        "608124003301", datetime(2020, 1, 1), datetime(2020, 1, 3)
    )
    assert len(df) == 3
    assert df.attrs["data_kind"] == "synthetic"
    assert (df["data_kind"] == "synthetic").all()


# ---------------------------------------------------------------------------
# bsee.analysis.BSEEAnalysis.add_production_dates_to_well_summary
# ---------------------------------------------------------------------------


def _date_inputs():
    wells = pd.DataFrame({"API12": ["111111111111", "222222222222"]})
    production = pd.DataFrame(
        {
            "API12": ["999999999999"],
            "START_PRODUCTION_DATE": ["2020-01-01"],
            "LAST_PRODUCTION_DATE": ["2020-12-31"],
        }
    )
    return (
        {"well_summary_df_groups": wells},
        {"production_summary_df_groups": production},
    )


def test_production_dates_without_api12_match_raise_by_default():
    from worldenergydata.bsee.analysis.bsee_analysis import BSEEAnalysis

    well_groups, prod_groups = _date_inputs()
    with pytest.raises(DataSourceNotConfiguredError) as excinfo:
        BSEEAnalysis().add_production_dates_to_well_summary(
            {}, well_groups, prod_groups
        )
    assert "allow_synthetic_production_dates" in str(excinfo.value)
    # No invented date reached the well summary.
    assert (well_groups["well_summary_df_groups"]["START_PRODUCTION_DATE"] == "").all()


def test_production_dates_opt_in_writes_labelled_demo_dates():
    from worldenergydata.bsee.analysis.bsee_analysis import BSEEAnalysis

    well_groups, prod_groups = _date_inputs()
    cfg = {"analysis": {"allow_synthetic_production_dates": True}}
    BSEEAnalysis().add_production_dates_to_well_summary(cfg, well_groups, prod_groups)
    df = well_groups["well_summary_df_groups"]
    assert df["PRODUCTION_DATES_KIND"].tolist() == ["synthetic", "synthetic"]
    assert df.loc[0, "START_PRODUCTION_DATE"] == "2024-01-15"


# ---------------------------------------------------------------------------
# bsee.reports.comprehensive HierarchicalDataLoader._add_production_data
# ---------------------------------------------------------------------------


def _bare_hierarchy_loader(allow_synthetic: bool):
    from worldenergydata.bsee.reports.comprehensive.data_loader_enhanced import (
        HierarchicalDataLoader,
    )

    loader = HierarchicalDataLoader.__new__(HierarchicalDataLoader)
    loader.allow_synthetic = allow_synthetic
    return loader


def test_report_hierarchy_production_raises_by_default():
    well = MagicMock()
    loader = _bare_hierarchy_loader(allow_synthetic=False)
    with pytest.raises(DataSourceNotConfiguredError, match="allow_synthetic=True"):
        loader._add_production_data({"wells": {"W-1": well}})
    well.set_production_data.assert_not_called()


def test_report_hierarchy_without_wells_needs_no_production():
    _bare_hierarchy_loader(allow_synthetic=False)._add_production_data({"wells": {}})


def test_report_hierarchy_placeholder_production_is_labelled_and_stable():
    first, second = MagicMock(), MagicMock()
    loader = _bare_hierarchy_loader(allow_synthetic=True)
    loader._add_production_data({"wells": {"W-1": first}})
    loader._add_production_data({"wells": {"W-1": second}})
    produced = first.set_production_data.call_args.args[0]
    assert produced["data_kind"] == "synthetic"
    assert produced == second.set_production_data.call_args.args[0]


# ---------------------------------------------------------------------------
# metocean.statistics.eva.ExtremeValueAnalysis._extract_return_levels
# ---------------------------------------------------------------------------


def test_eva_unusable_output_raises_instead_of_period_as_level():
    pytest.importorskip("numpy")
    from worldenergydata.metocean.statistics.eva import ExtremeValueAnalysis

    with pytest.raises(ValueError, match="not a DataFrame"):
        ExtremeValueAnalysis._extract_return_levels(None, [50, 100])
    with pytest.raises(ValueError, match="no numeric column"):
        ExtremeValueAnalysis._extract_return_levels(
            pd.DataFrame({"label": ["a", "b"]}, index=[50, 100]), [50, 100]
        )


def test_eva_fitted_output_still_extracted():
    from worldenergydata.metocean.statistics.eva import ExtremeValueAnalysis

    rl_df = pd.DataFrame({"return_levels": [7.5, 8.25]}, index=[50.0, 100.0])
    assert ExtremeValueAnalysis._extract_return_levels(rl_df, [50, 100]) == {
        50: 7.5,
        100: 8.25,
    }
