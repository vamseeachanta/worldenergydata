"""Gaps in production history must keep their length in a decline fit."""

import numpy as np
import pandas as pd
import pytest

from worldenergydata.brazil_anp.production.decline_curves import (
    DeclineCurveAnalyzer as BrazilAnalyzer,
)
from worldenergydata.common.decline_time import producing_months
from worldenergydata.ukcs.production.decline_curves import (
    DeclineCurveAnalyzer as UKAnalyzer,
)


def test_missing_and_shut_in_months_take_time():
    month, rate = producing_months(pd.Series([None, 100.0, None, 0.0, 70.0]))
    assert month.tolist() == [0, 3]  # month 0 is the first producing month
    assert rate.tolist() == [100.0, 70.0]


@pytest.mark.parametrize("kind", ["date", "period"])
def test_months_absent_from_a_dated_series_take_time(kind):
    index = pd.PeriodIndex(["2023-11", "2023-12", "2024-03"], freq="M")
    if kind == "date":
        index = index.to_timestamp()
    month, _ = producing_months(pd.Series([3.0, 2.0, 1.0], index=index))
    assert month.tolist() == [0, 1, 4]


def test_daily_rows_are_counted_row_by_row():
    index = pd.date_range("2024-01-01", periods=3, freq="D")
    month, _ = producing_months(pd.Series([3.0, 2.0, 1.0], index=index))
    assert month.tolist() == [0, 1, 2]


def test_series_without_production_is_empty():
    month, rate = producing_months(pd.Series([None, 0.0], dtype=float))
    assert len(month) == len(rate) == 0


@pytest.mark.parametrize("analyzer", [UKAnalyzer, BrazilAnalyzer])
def test_fit_recovers_the_decline_rate_across_a_gap(analyzer):
    """Rate 1000 exp(-0.05 t) with a year missing must still give 0.05."""
    history = pd.Series(1000.0 * np.exp(-0.05 * np.arange(36)))
    history.iloc[6:18] = np.nan
    fit = analyzer().fit(history)
    assert fit.initial_rate == pytest.approx(1000.0, rel=1e-3)
    assert fit.decline_rate == pytest.approx(0.05, rel=1e-3)
