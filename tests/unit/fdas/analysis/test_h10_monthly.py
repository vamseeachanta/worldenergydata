"""Monthly USD per AUD from the Board's H.10 daily rates (#824).

The daily series is built directly as ``H10DailyRates``; its rates are
invented, so no Board rate is committed. Hand checks are in each test.
"""

import pytest

from worldenergydata.fdas.analysis.fx_basis import monthly_prices_to_usd
from worldenergydata.fdas.analysis.g5_release import G5Rates
from worldenergydata.fdas.analysis.h10_history import H10DailyRates
from worldenergydata.fdas.analysis.h10_monthly import (
    MONTHLY_BASES,
    differences_from_g5,
    monthly_usd_per_aud,
)


def daily(rates, no_data=()):
    return H10DailyRates(release_date="2026-12-21", rates=rates, no_data_dates=no_data)


DAILY = daily(
    {
        "2026-01-02": 0.6000,
        "2026-01-05": 0.6100,
        "2026-01-30": 0.6200,
        "2026-02-02": 0.6300,
        "2026-02-27": 0.6500,
    },
    no_data=("2026-01-01", "2026-01-19", "2026-02-16"),
)


def test_daily_mean_is_the_mean_of_published_days_in_each_month():
    result = monthly_usd_per_aud(DAILY, basis="daily_mean")
    # (0.60 + 0.61 + 0.62) / 3 = 0.61; (0.63 + 0.65) / 2 = 0.64
    assert result.rates == pytest.approx({"2026-01": 0.61, "2026-02": 0.64})
    assert list(result.rates) == ["2026-01", "2026-02"]
    assert result.rate_days == {"2026-01": 3, "2026-02": 2}
    assert result.no_data_days == {"2026-01": 2, "2026-02": 1}
    assert result.last_rate_date == {"2026-01": "2026-01-30", "2026-02": "2026-02-27"}
    assert result.basis == "daily_mean"
    assert result.quote == "U.S. dollars per Australian dollar"


def test_month_end_is_the_last_published_day_unchanged():
    result = monthly_usd_per_aud(DAILY, basis="month_end")
    assert result.rates == {"2026-01": 0.62, "2026-02": 0.65}


def test_basis_has_no_default_and_must_be_known():
    with pytest.raises(TypeError):
        monthly_usd_per_aud(DAILY)  # type: ignore[call-arg]
    with pytest.raises(ValueError, match="basis must be one of"):
        monthly_usd_per_aud(DAILY, basis="average")
    assert MONTHLY_BASES == ("daily_mean", "month_end")


def test_month_with_only_no_data_days_is_listed_not_filled():
    result = monthly_usd_per_aud(
        daily({"2026-03-02": 0.66}, no_data=("2026-04-03",)), basis="daily_mean"
    )
    assert result.rates == {"2026-03": 0.66}
    assert result.no_rate_months == ("2026-04",)


def test_refuses_a_series_with_no_rates():
    with pytest.raises(ValueError, match="no rates"):
        monthly_usd_per_aud(daily({}, no_data=("2026-01-01",)), basis="daily_mean")


def test_refuses_input_that_is_not_the_h10_reader_result():
    with pytest.raises(ValueError, match="H10DailyRates"):
        monthly_usd_per_aud({"2026-01-02": 0.6}, basis="daily_mean")  # type: ignore[arg-type]


def test_edge_months_are_flagged_as_possibly_partial():
    result = monthly_usd_per_aud(DAILY, basis="daily_mean")
    # The first and last months of a series may start or end mid-month.
    assert result.edge_months == ("2026-01", "2026-02")
    assert any("edge_months" in check for check in result.checks)
    assert any("averaging basis" in check for check in result.checks)


def test_monthly_series_feeds_monthly_prices_to_usd():
    result = monthly_usd_per_aud(DAILY, basis="month_end")
    usd = monthly_prices_to_usd({"2026-01": 10.0, "2026-02": 10.0}, result.rates)
    # 10.00 AUD x 0.62 = 6.20 USD; 10.00 AUD x 0.65 = 6.50 USD
    assert usd == pytest.approx({"2026-01": 6.2, "2026-02": 6.5})


def test_g5_check_reports_months_that_differ_at_four_places():
    monthly = monthly_usd_per_aud(DAILY, basis="daily_mean")
    g5 = G5Rates(
        release_date="2026-03-02",
        rates={"2026-01": 0.6100, "2026-02": 0.6401},
        no_data_months=(),
    )
    diffs = differences_from_g5(monthly, g5)
    assert list(diffs) == ["2026-02"]
    assert diffs["2026-02"] == pytest.approx((0.64, 0.6401))


def test_g5_check_needs_the_daily_mean_basis_and_a_shared_month():
    month_end = monthly_usd_per_aud(DAILY, basis="month_end")
    g5 = G5Rates(release_date=None, rates={"2026-01": 0.61}, no_data_months=())
    with pytest.raises(ValueError, match="daily_mean"):
        differences_from_g5(month_end, g5)
    mean = monthly_usd_per_aud(DAILY, basis="daily_mean")
    other = G5Rates(release_date=None, rates={"2025-01": 0.61}, no_data_months=())
    with pytest.raises(ValueError, match="no month in common"):
        differences_from_g5(mean, other)
