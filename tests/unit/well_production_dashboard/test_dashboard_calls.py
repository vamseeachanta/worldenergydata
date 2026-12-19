"""Dashboard revenue units, report, cache clearing and start-up log."""

import logging
from unittest.mock import create_autospec

import numpy as np
import pytest

from worldenergydata.bsee.reports.comprehensive.performance.cache import MetricsCache
from worldenergydata.well_production_dashboard.api_enhanced import EnhancedDashboardAPI
from worldenergydata.well_production_dashboard.cache_config import DashboardCacheManager
from worldenergydata.well_production_dashboard.cli import DashboardCLI
from worldenergydata.well_production_dashboard.views_financial import (
    EconomicMetricsCalculator,
)
from worldenergydata.well_production_dashboard.well_production import (
    WellProductionDashboard,
)


def test_revenue_adds_oil_and_gas_in_dollars():
    revenue = EconomicMetricsCalculator().calculate_revenue(
        oil_production=np.array([100.0, 0.0]),
        oil_price=np.array([70.0, 70.0]),
        gas_production=np.array([0.0, 2000.0]),
        gas_price=np.array([3.0, 3.0]),
    )
    assert revenue.tolist() == [7000.0, 6000.0]


@pytest.mark.parametrize("wells", [None, ["W1", "W2"]])
def test_report_calls_the_real_dashboard_interface(wells):
    cli = DashboardCLI()
    cli.dashboard = create_autospec(WellProductionDashboard, instance=True)
    cli.report(wells=wells, output="report.pdf")
    cli.dashboard.export_to_pdf.assert_called_once_with(output_path="report.pdf")
    if wells:
        cli.dashboard.load_well_data.assert_called_once_with(well_ids=wells)
    else:
        cli.dashboard.load_well_data.assert_not_called()


def test_clear_cache_empties_the_cache():
    manager = DashboardCacheManager()
    manager.cache.set("key", "value")
    manager.clear_cache()
    assert manager.cache.get("key") is None


def test_flush_counts_what_it_removed():
    cache = MetricsCache()
    cache.set("a", 1)
    cache.set("b", 2)
    cache.flush()
    assert cache.get_stats()["invalidations"] == 2


def test_credentials_are_returned_but_not_logged(caplog):
    with caplog.at_level(logging.DEBUG):
        started = EnhancedDashboardAPI().initialize_all_services()
    assert started["admin_token"] and started["api_key"]
    assert started["admin_token"] not in caplog.text
    assert started["api_key"] not in caplog.text
