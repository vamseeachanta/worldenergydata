"""Tests for BseeDeclineAdapter — BSEE production → decline curve bridge."""

import numpy as np
import pandas as pd
import pytest

from worldenergydata.bsee.analysis.forecasting.bsee_decline_adapter import (
    BseeDeclineAdapter,
    ProductionTimeSeries,
    _month_keys,
    _pick_col,
)


def _months(n):
    """``n`` consecutive YYYYMM months from January 2000 (200001, ..., 200012, 200101)."""
    return [
        int(p.strftime("%Y%m")) for p in pd.period_range("2000-01", periods=n, freq="M")
    ]


def _days(n):
    """30 producing days a month, fewer in February (29 in 2000, 28 in 2001)."""
    return [
        min(30, p.days_in_month)
        for p in pd.period_range("2000-01", periods=n, freq="M")
    ]


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def adapter():
    return BseeDeclineAdapter(min_points=3, shut_in_threshold_days=5)


@pytest.fixture
def sample_production_df():
    """Realistic BSEE production DataFrame with monthly data."""
    dates = list(range(202001, 202013))  # Jan–Dec 2020
    return pd.DataFrame(
        {
            "PRODUCTION_DATE": dates * 2,
            "FIELD_NAME_CODE": ["FIELD_A"] * 12 + ["FIELD_B"] * 12,
            "LEASE_NUMBER": ["OCS-G-30409"] * 12 + ["OCS-G-36543"] * 12,
            "MON_O_PROD_VOL": np.random.default_rng(42)
            .uniform(10000, 100000, 24)
            .tolist(),
            "MON_G_PROD_VOL": np.random.default_rng(43)
            .uniform(50000, 500000, 24)
            .tolist(),
            "MON_WTR_PROD_VOL": np.random.default_rng(44)
            .uniform(1000, 10000, 24)
            .tolist(),
            "DAYS_ON_PROD": [28, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31] * 2,
        }
    )


@pytest.fixture
def declining_production_df():
    """Production data with clear exponential decline for model fitting."""
    qi = 50000
    D = 0.05  # 5% decline per period
    n = 20
    rng = np.random.default_rng(99)
    rates = [qi * np.exp(-D * t) + rng.normal(0, 500) for t in range(n)]
    return pd.DataFrame(
        {
            "PRODUCTION_DATE": _months(n),
            "FIELD_NAME_CODE": ["DECLINE_FIELD"] * n,
            "MON_O_PROD_VOL": rates,
            "DAYS_ON_PROD": _days(n),
        }
    )


# ---------------------------------------------------------------------------
# _pick_col tests
# ---------------------------------------------------------------------------


class TestPickCol:
    def test_finds_first_match(self):
        df = pd.DataFrame({"A": [1], "B": [2], "C": [3]})
        assert _pick_col(df, ["X", "B", "C"]) == "B"

    def test_returns_none_when_no_match(self):
        df = pd.DataFrame({"A": [1]})
        assert _pick_col(df, ["X", "Y"]) is None

    def test_returns_first_candidate_present(self):
        df = pd.DataFrame({"MON_O_PROD_VOL": [1], "OIL_STB": [2]})
        assert _pick_col(df, ["MON_O_PROD_VOL", "OIL_STB"]) == "MON_O_PROD_VOL"


# ---------------------------------------------------------------------------
# BseeDeclineAdapter.extract_field_production tests
# ---------------------------------------------------------------------------


class TestExtractFieldProduction:
    def test_extracts_oil_for_field(self, adapter, sample_production_df):
        ts = adapter.extract_field_production(
            sample_production_df, "FIELD_A", product="oil"
        )
        assert isinstance(ts, ProductionTimeSeries)
        assert ts.product_type == "oil"
        assert ts.field_name == "FIELD_A"
        assert ts.n_after_filter > 0
        assert len(ts.rates) == len(ts.time_indices)

    def test_extracts_gas(self, adapter, sample_production_df):
        ts = adapter.extract_field_production(
            sample_production_df, "FIELD_B", product="gas"
        )
        assert ts.product_type == "gas"
        assert ts.n_after_filter > 0

    def test_unknown_field_raises(self, adapter, sample_production_df):
        with pytest.raises(ValueError, match="No data found"):
            adapter.extract_field_production(sample_production_df, "NONEXISTENT")

    def test_no_field_column_raises(self, adapter):
        df = pd.DataFrame({"some_col": [1, 2], "MON_O_PROD_VOL": [100, 200]})
        with pytest.raises(ValueError, match="No field column"):
            adapter.extract_field_production(df, "X")

    def test_daily_rate_conversion(self, adapter, sample_production_df):
        ts = adapter.extract_field_production(
            sample_production_df, "FIELD_A", product="oil"
        )
        # Rate should be volume / days, so less than max volume
        max_vol = sample_production_df.loc[
            sample_production_df["FIELD_NAME_CODE"] == "FIELD_A",
            "MON_O_PROD_VOL",
        ].max()
        assert ts.rates.max() < max_vol  # daily rate < monthly volume


class TestExtractLeaseProduction:
    def test_extracts_by_lease(self, adapter, sample_production_df):
        ts = adapter.extract_lease_production(
            sample_production_df, "OCS-G-30409", product="oil"
        )
        assert ts.field_name == "OCS-G-30409"
        assert ts.n_after_filter > 0

    def test_unknown_lease_raises(self, adapter, sample_production_df):
        with pytest.raises(ValueError, match="No data found"):
            adapter.extract_lease_production(sample_production_df, "FAKE-LEASE")


class TestShutInExclusion:
    def test_excludes_shut_in_periods(self, adapter):
        df = pd.DataFrame(
            {
                "PRODUCTION_DATE": [202001, 202002, 202003, 202004, 202005],
                "FIELD_NAME_CODE": ["F"] * 5,
                "MON_O_PROD_VOL": [100000, 500, 80000, 70000, 60000],
                "DAYS_ON_PROD": [30, 2, 31, 30, 31],  # period 2 is shut-in
            }
        )
        ts = adapter.extract_field_production(df, "F", product="oil")
        assert ts.shut_in_periods == 1
        assert ts.n_after_filter == 4  # 5 - 1 shut-in

    def test_insufficient_data_after_filter(self, adapter):
        df = pd.DataFrame(
            {
                "PRODUCTION_DATE": [202001, 202002],
                "FIELD_NAME_CODE": ["F"] * 2,
                "MON_O_PROD_VOL": [100, 200],
                "DAYS_ON_PROD": [1, 1],  # both shut-in (< 5 days)
            }
        )
        with pytest.raises(ValueError, match="Insufficient data"):
            adapter.extract_field_production(df, "F")


class TestExtractFromDataframe:
    def test_direct_dataframe_extraction(self, adapter, sample_production_df):
        subset = sample_production_df[
            sample_production_df["FIELD_NAME_CODE"] == "FIELD_A"
        ].copy()
        ts = adapter.extract_from_dataframe(subset, product="oil", label="test")
        assert ts.field_name == "test"
        assert ts.n_after_filter > 0


class TestLoadProductionBinary:
    def test_nonexistent_file(self, adapter, tmp_path):
        result = adapter.load_production_binary(tmp_path / "missing.bin")
        assert result is None

    def test_lfs_stub_detection(self, adapter, tmp_path):
        stub = tmp_path / "stub.bin"
        stub.write_bytes(b"version https://git-lfs.github.com/spec/v1\n")
        result = adapter.load_production_binary(stub)
        assert result is None

    def test_real_pickle_file(self, adapter, tmp_path):
        df = pd.DataFrame({"A": [1, 2, 3]})
        path = tmp_path / "real.bin"
        df.to_pickle(path)
        result = adapter.load_production_binary(path)
        assert result is not None
        assert len(result) == 3


class TestProductionTimeSeries:
    def test_dataclass_fields(self, adapter, declining_production_df):
        ts = adapter.extract_field_production(declining_production_df, "DECLINE_FIELD")
        assert hasattr(ts, "time_indices")
        assert hasattr(ts, "rates")
        assert hasattr(ts, "dates")
        assert hasattr(ts, "product_type")
        assert hasattr(ts, "field_name")
        assert hasattr(ts, "unit")
        assert hasattr(ts, "n_original")
        assert hasattr(ts, "n_after_filter")
        assert hasattr(ts, "shut_in_periods")
        assert ts.n_original == 20


def _two_completion_rows(days_and_vols):
    """Jan-Jun 2020, two completions per month with (days, bbl) each."""
    rows = []
    for m in range(1, 7):
        for days, vol in days_and_vols(m):
            rows.append(
                {
                    "PRODUCTION_DATE": f"2020-{m:02d}-01",
                    "DAYS_ON_PROD": days,
                    "MON_O_PROD_VOL": vol,
                    "BOEM_FIELD": "X",
                }
            )
    return pd.DataFrame(rows)


def test_field_rate_not_divided_by_completion_count(adapter):
    """c126: summed DAYS_ON_PROD halved the rate of a two-completion field."""
    month_days = [31, 29, 31, 30, 31, 30]  # Jan-Jun 2020 (leap year)
    df = _two_completion_rows(
        lambda m: [(month_days[m - 1], 1000.0 * month_days[m - 1])] * 2
    )
    ts = adapter.extract_field_production(df, "X")
    # Both completions produced every calendar day, so the field's days are
    # known: 2 x 1,000 bbl/d = 2,000 bbl/d, not 1,000. No ambiguity.
    np.testing.assert_allclose(ts.rates, 2000.0)
    np.testing.assert_allclose(ts.rates_low, 2000.0)
    assert ts.ambiguous_periods == 0


def test_non_overlap_possible_gives_bounds_not_a_measured_rate(adapter):
    """c126 round 2: days 1-15 and 16-30 make 30,000 bbl in 30 days (1,000
    bbl/d); max days alone reported 30,000/15 = 2,000 as if measured."""
    df = _two_completion_rows(lambda m: [(15, 15000.0), (15, 15000.0)])
    ts = adapter.extract_field_production(df, "X")
    np.testing.assert_allclose(ts.rates, 30000.0 / 15)  # all concurrent
    # No overlap: min(15 + 15, calendar days); February 2020 has 29.
    np.testing.assert_allclose(
        ts.rates_low, [30000.0 / d for d in (30, 29, 30, 30, 30, 30)]
    )
    assert ts.ambiguous_periods == 6


def test_disjoint_short_runs_are_not_definitely_shut_in(adapter):
    """c126 round 2: two 3-day runs may cover 6 days, above the 5-day
    threshold; max(3, 3) < 5 dropped every month as shut in."""
    df = _two_completion_rows(lambda m: [(3, 3000.0), (3, 3000.0)])
    ts = adapter.extract_field_production(df, "X")
    assert ts.shut_in_periods == 0
    assert ts.ambiguous_shut_in_periods == 6
    assert ts.n_after_filter == 6
    np.testing.assert_allclose(ts.rates, 6000.0 / 3)
    np.testing.assert_allclose(ts.rates_low, 6000.0 / 6)


def test_short_single_completion_is_still_shut_in(adapter):
    """One completion at 3 days is below 5 on any reading: shut in."""
    df = _two_completion_rows(lambda m: [(3 if m < 3 else 30, 3000.0)])
    ts = adapter.extract_field_production(df, "X")
    assert ts.shut_in_periods == 2
    assert ts.ambiguous_periods == 0


def test_ambiguous_periods_reach_the_fit(adapter):
    """c126 round 2: the fit reports the ambiguity and a lower-bound refit."""
    from worldenergydata.bsee.analysis.forecasting.decline_analysis import (
        DeclineAnalysis,
    )

    df = _two_completion_rows(lambda m: [(15, 15000.0 * np.exp(-0.1 * (m - 1)))] * 2)
    cmp = DeclineAnalysis().fit_all_models(adapter.extract_field_production(df, "X"))
    assert cmp.ambiguous_periods == 6
    assert cmp.low_bound_fit is not None


def test_missing_days_keep_the_bounds_open(adapter):
    """c126 round 3: pandas max/sum skip NaN, so a completion with volume and
    no days vanished from the day count: 2,000 bbl/d both bounds, nothing
    ambiguous. It ran 1 to all calendar days, so the lower bound is
    30,000 / calendar days (1,000 in April)."""
    df = _two_completion_rows(lambda m: [(15, 15000.0), (np.nan, 15000.0)])
    ts = adapter.extract_field_production(df, "X")
    np.testing.assert_allclose(ts.rates, 30000.0 / 15)
    np.testing.assert_allclose(
        ts.rates_low, [30000.0 / d for d in (31, 29, 31, 30, 31, 30)]
    )
    assert ts.ambiguous_periods == 6


def test_missing_days_do_not_make_a_short_run_shut_in(adapter):
    """c126 round 3: (3, NaN) summed to 3 < 5 and dropped all six months as
    shut in, though the unreported completion may have run all month."""
    df = _two_completion_rows(lambda m: [(3, 3000.0), (np.nan, 3000.0)])
    ts = adapter.extract_field_production(df, "X")
    assert ts.shut_in_periods == 0
    assert ts.ambiguous_shut_in_periods == 6
    assert ts.n_after_filter == 6
    np.testing.assert_allclose(ts.rates, 6000.0 / 3)


def test_text_days_are_parsed_before_grouping(adapter):
    """c126 round 3: text "9" and "15" gave max "9" and sum "915", so
    January read 774.19-2,666.67. Right: 24,000/24 to 24,000/15."""
    df = _two_completion_rows(lambda m: [("9", 9000.0), ("15", 15000.0)])
    ts = adapter.extract_field_production(df, "X")
    np.testing.assert_allclose(ts.rates, 24000.0 / 15)  # 1,600
    np.testing.assert_allclose(ts.rates_low, 24000.0 / 24)  # 1,000


def test_period_with_volume_and_no_days_raises(adapter):
    """No row of the period reports days: the lower rate is volume over
    calendar days, but the upper is the whole volume in one day, a bound so
    loose (30,000/1 vs 30,000/30 bbl/d) that the period is refused."""
    df = _two_completion_rows(lambda m: [(np.nan, 15000.0)] * 2)
    with pytest.raises(ValueError, match="no DAYS_ON_PROD"):
        adapter.extract_field_production(df, "X")


@pytest.mark.parametrize("bad", ["abc", -3, np.inf])
def test_bad_days_raise(adapter, bad):
    df = _two_completion_rows(lambda m: [(15, 15000.0), (bad, 15000.0)])
    with pytest.raises(ValueError, match="DAYS_ON_PROD"):
        adapter.extract_field_production(df, "X")


def test_failed_lower_bound_refit_is_unavailable(adapter, monkeypatch):
    """c126 round 3: when curve_fit failed on the lower-bound series the
    forecaster substituted exponential D = 0.1, R^2 = 0, RMSE = inf, and it
    was reported as the harmonic no-overlap fit."""
    from scipy import optimize

    from worldenergydata.bsee.analysis.forecasting.decline_analysis import (
        DeclineAnalysis,
    )
    from worldenergydata.sodir import forecasting as sodir_forecasting

    real_fit = optimize.curve_fit

    def failing_on_lower(f, xdata, ydata, *args, **kwargs):
        if np.isclose(ydata[0], 1000.0):  # lower series: 30,000 / 30
            raise RuntimeError("injected failure")
        return real_fit(f, xdata, ydata, *args, **kwargs)

    monkeypatch.setattr(sodir_forecasting.optimize, "curve_fit", failing_on_lower)
    df = _two_completion_rows(lambda m: [(15, 15000.0 * np.exp(-0.1 * (m - 1)))] * 2)
    ts = adapter.extract_field_production(df, "X")
    assert ts.rates_low[0] == pytest.approx(1000.0)
    assert ts.rates[0] == pytest.approx(2000.0)
    cmp = DeclineAnalysis().fit_all_models(ts, models=["harmonic"])
    assert cmp.best_fit.curve.model_type == "harmonic"  # upper fit unaffected
    assert cmp.ambiguous_periods == 6
    assert cmp.low_bound_fit is None


def test_upper_rate_bound_does_not_bound_eur():
    """c126 round 3: the PR claimed the upper-rate EUR is an upper bound.
    10,000 bbl per completion on 10 + 2t and 10 - t days gives exact harmonic
    curves 2,000/(1 + 0.2t) (upper) and 1,000/(1 + 0.05t) (lower); their
    1,000-step EURs are 54,061.28 and 79,130.87: the upper is smaller."""
    from types import SimpleNamespace

    from worldenergydata.bsee.analysis.forecasting.decline_analysis import (
        DeclineAnalysis,
    )

    def eur(qi, d):
        curve = SimpleNamespace(predict=lambda ts: [qi / (1 + d * t) for t in ts])
        cmp = SimpleNamespace(fits={"harmonic": SimpleNamespace(curve=curve)})
        return DeclineAnalysis().calculate_eur(cmp)["harmonic"]

    upper, lower = eur(2000.0, 0.2), eur(1000.0, 0.05)
    assert upper == pytest.approx(54061.276, abs=1e-3)
    assert lower == pytest.approx(79130.873, abs=1e-3)
    assert upper * 30.44 / 1e6 == pytest.approx(1.646, abs=1e-3)
    assert lower * 30.44 / 1e6 == pytest.approx(2.409, abs=1e-3)
    assert upper < lower


_MONTH_DAYS_2020 = [31, 29, 31, 30, 31, 30]  # Jan-Jun 2020 (leap year)


def _producer_and_injector(producer):
    """Codex r3 #1: one oil producer plus a water injector reporting every
    calendar day with no oil (ONRR handbook field 17 counts injection days)."""
    df = _two_completion_rows(lambda m: [producer, (_MONTH_DAYS_2020[m - 1], 0.0)])
    df["API_WELL_NUMBER"] = ["608124000100", "608124000200"] * 6
    df["WELL_STAT_CD"] = ["08", "04"] * 6
    df["INJECTION_VOLUME"] = [0.0, 30000.0] * 6
    return df


def test_injection_days_do_not_halve_the_rate(adapter):
    """c126 round 4: the injector's 30 days set the lower bound, giving
    15,000/30 = 500 bbl/d in April. Only the producer made oil: 15,000/15."""
    ts = adapter.extract_field_production(_producer_and_injector((15, 15000.0)), "X")
    np.testing.assert_allclose(ts.rates, 1000.0)
    np.testing.assert_allclose(ts.rates_low, 1000.0)
    assert ts.ambiguous_periods == 0


def test_injection_days_do_not_lift_a_short_run_over_the_cutoff(adapter):
    """c126 round 4: a 3-day producer beside an injector stayed above the
    5-day shut-in cutoff (April at 3,000/30 = 100 bbl/d). It is shut in."""
    df = _producer_and_injector((3, 3000.0))
    with pytest.raises(ValueError, match="shut-in: 6"):
        adapter.extract_field_production(df, "X")


@pytest.mark.parametrize(
    "rows",
    [
        pytest.param(lambda m: [(31, 15000.0)] * 2, id="31-days-in-feb-apr-jun"),
        pytest.param(lambda m: [(15, 15000.0), (0, 15000.0)], id="zero-with-oil"),
        pytest.param(lambda m: [(3, 3000.0), (0, 3000.0)], id="zero-short-run"),
        pytest.param(lambda m: [(15.5, 15000.0), (15, 15000.0)], id="fraction"),
    ],
)
def test_impossible_day_counts_raise(adapter, rows):
    """c126 round 4: 31 days in February 2020 (29 days) gave 30,000/31 =
    967.74 as certain; zero days with oil set or hid the rate."""
    with pytest.raises(ValueError, match="not a producing-day count"):
        adapter.extract_field_production(_two_completion_rows(rows), "X")


def test_zero_days_without_volume_is_allowed(adapter):
    """A completion with no oil and zero days reported nothing: no error."""
    df = _two_completion_rows(lambda m: [(15, 15000.0), (0, 0.0)])
    ts = adapter.extract_field_production(df, "X")
    np.testing.assert_allclose(ts.rates, 1000.0)
    assert ts.ambiguous_periods == 0


def _full_months(m):
    """Two completions each producing every day of the month at 1,000 bbl/d."""
    d = _MONTH_DAYS_2020[m - 1]
    return [(d, 1000.0 * d)] * 2


_FLOAT_MONTHS = np.repeat(np.arange(202001, 202007, dtype=float), 2)
_PERIOD_MONTHS = np.repeat(pd.period_range("2020-01", periods=6, freq="M"), 2)


@pytest.mark.parametrize(
    "months", [_FLOAT_MONTHS, _PERIOD_MONTHS], ids=["float-yyyymm", "period-m"]
)
def test_float_and_period_months_keep_the_calendar_cap(adapter, months):
    """c126 round 5: the OGOR-A loader returns PRODUCTION_DATE as float64
    (202002.0). Its text "202002.0" matched no format, the cap became NaN and
    two full-month runs gave 2,000 to 1,000 bbl/d, six months ambiguous.
    With the cap, Feb is 58,000/29 = 2,000 at both bounds."""
    df = _two_completion_rows(_full_months)
    df["PRODUCTION_DATE"] = months
    ts = adapter.extract_field_production(df, "X")
    np.testing.assert_allclose(ts.rates, 2000.0)
    np.testing.assert_allclose(ts.rates_low, 2000.0)
    assert ts.ambiguous_periods == 0


@pytest.mark.parametrize(
    "months", [_FLOAT_MONTHS, _PERIOD_MONTHS], ids=["float-yyyymm", "period-m"]
)
def test_float_and_period_months_reject_31_days_in_february(adapter, months):
    """c126 round 5: with float months, 31 days in Feb 2020 passed and gave
    30,000/62 = 483.87 to 30,000/31 = 967.74 bbl/d."""
    df = _two_completion_rows(lambda m: [(31, 15000.0)] * 2)
    df["PRODUCTION_DATE"] = months
    with pytest.raises(ValueError, match="more than the calendar month"):
        adapter.extract_field_production(df, "X")


@pytest.mark.parametrize(
    "months",
    [
        pytest.param(
            np.repeat([f"2020/{m:02d}" for m in range(1, 7)], 2), id="slash-text"
        ),
        pytest.param(np.repeat(np.arange(202001, 202007) + 0.5, 2), id="non-integral"),
        pytest.param(
            np.repeat(pd.period_range("2020Q1", periods=6, freq="Q"), 2), id="quarterly"
        ),
    ],
)
def test_unrecognized_monthly_dates_raise(adapter, months):
    """c126 round 5: an unparsed month was treated like uncapped annual data."""
    df = _two_completion_rows(lambda m: [(15, 15000.0)] * 2)
    df["PRODUCTION_DATE"] = months
    with pytest.raises(ValueError, match="PRODUCTION_DATE"):
        adapter.extract_field_production(df, "X")


def test_fitted_curve_is_not_bounded_by_the_upper_rates(adapter):
    """c126 round 5: the PR said each period's fitted rate is an upper bound.
    Only the input rates are. Two simultaneous 15-day runs of 15*q/2 bbl give
    upper rates q = 2,000 ... 1,000; the least-squares exponential has
    D = 0.12776, qi = 2,039.81, R^2 = 0.97022 and predicts 1,390.38 bbl/d in
    April, below the 22,500/15 = 1,500 input."""
    from worldenergydata.bsee.analysis.forecasting.decline_analysis import (
        DeclineAnalysis,
    )

    q = [2000, 1800, 1600, 1500, 1200, 1000]
    df = _two_completion_rows(lambda m: [(15, 15 * q[m - 1] // 2)] * 2)
    ts = adapter.extract_field_production(df, "X")
    fit = DeclineAnalysis().fit_all_models(ts, models=["exponential"]).best_fit
    assert ts.rates[3] == pytest.approx(1500.0)
    assert fit.curve.decline_rate == pytest.approx(0.12776, abs=1e-5)
    assert fit.predicted[3] == pytest.approx(1390.38, abs=0.01)
    assert fit.predicted[3] < ts.rates[3]


def _mixed_formats(df):
    """Second completion of each month written as YYYYMM, first as YYYY-MM-DD."""
    df = df.copy()
    df["PRODUCTION_DATE"] = df["PRODUCTION_DATE"].astype(object)
    df.loc[1::2, "PRODUCTION_DATE"] = [str(202000 + m) for m in range(1, 7)]
    return df


@pytest.mark.parametrize(
    "months",
    [
        [202001.0, 202002.0, 202003.0],
        [202001.0, pd.Period("2020-02", "M"), pd.Timestamp("2020-03-15 12:30")],
    ],
)
def test_text_month_in_another_field_preserves_production_months(adapter, months):
    df = pd.DataFrame(
        {
            "FIELD_NAME_CODE": ["A", "A", "A", "B"],
            "PRODUCTION_DATE": [*months, "202001"],
            "DAYS_ON_PROD": [15] * 4,
            "MON_O_PROD_VOL": [15000, 12000, 9000, 5000],
        }
    )
    ts = adapter.extract_field_production(df, "A")
    np.testing.assert_array_equal(
        ts.dates, pd.date_range("2020-01", periods=3, freq="MS")
    )
    np.testing.assert_allclose(ts.rates, [1000, 800, 600])


@pytest.mark.parametrize("bad_month", [20201.0, np.int32(20201), "20201", "2020-1-1"])
def test_malformed_month_cannot_double_january_rate(adapter, bad_month):
    """The extra 15,000 bbl must never join January's 15,000 bbl in 15 days."""
    df = pd.DataFrame(
        {
            "FIELD_NAME_CODE": ["A"] * 4,
            "PRODUCTION_DATE": ["202001", "202002", "202003", bad_month],
            "DAYS_ON_PROD": [15] * 4,
            "MON_O_PROD_VOL": [15000, 12000, 9000, 15000],
        }
    )
    with pytest.raises(ValueError, match="PRODUCTION_DATE"):
        adapter.extract_field_production(df, "A")


@pytest.mark.parametrize(
    "months",
    [
        np.array([202001, 20201], dtype=np.int32),
        [202001.0, 20201.0],
        [202001.0, np.inf],
        [202001 + 2j, 202002 + 0j],
    ],
)
def test_invalid_numeric_month_column_raises(months):
    with pytest.raises(ValueError, match="PRODUCTION_DATE"):
        _month_keys(pd.Series(months), "PRODUCTION_DATE", "A")


@pytest.mark.parametrize("date_col, label", [(True, "A"), ("PRODUCTION_DATE", None)])
def test_month_keys_require_text_metadata(date_col, label):
    with pytest.raises(ValueError, match="date_col|label"):
        _month_keys(pd.Series([202001]), date_col, label)


def test_one_month_in_two_formats_is_one_point(adapter):
    """c126 round 6: grouping used the source text, so "2020-02-01" and
    "202002" were two points of 1,000 bbl/d each (12 points, zero ambiguous).
    One month is one point: Feb is (29,000 + 29,000)/29 = 2,000 bbl/d."""
    ts = adapter.extract_field_production(
        _mixed_formats(_two_completion_rows(_full_months)), "X"
    )
    assert ts.n_original == 6
    np.testing.assert_allclose(ts.rates, 2000.0)
    np.testing.assert_allclose(ts.rates_low, 2000.0)
    assert ts.ambiguous_periods == 0


def test_two_short_runs_in_two_formats_clear_the_cutoff(adapter):
    """c126 round 6: split by format, each 3-day row was below the 5-day
    cutoff and all 12 points were dropped. Together 3 + 3 = 6 days can clear
    it: six months at 6,000/3 = 2,000 to 6,000/6 = 1,000 bbl/d."""
    df = _mixed_formats(_two_completion_rows(lambda m: [(3, 3000.0)] * 2))
    ts = adapter.extract_field_production(df, "X")
    assert ts.n_after_filter == 6
    np.testing.assert_allclose(ts.rates, 2000.0)
    np.testing.assert_allclose(ts.rates_low, 1000.0)
    assert ts.ambiguous_periods == 6


def test_months_are_validated_without_a_days_column(adapter):
    """c126 round 6: with no DAYS_ON_PROD, "2020/01".."2020/03" became three
    accepted points."""
    df = pd.DataFrame(
        {
            "PRODUCTION_DATE": ["2020/01", "2020/02", "2020/03"],
            "MON_O_PROD_VOL": [3000.0, 2000.0, 1000.0],
            "BOEM_FIELD": "X",
        }
    )
    with pytest.raises(ValueError, match="not recognized months"):
        adapter.extract_field_production(df, "X")


@pytest.mark.parametrize("with_days", [True, False], ids=["days", "no-days"])
def test_missing_month_on_a_producing_row_raises(adapter, with_days):
    """c126 round 6: groupby dropped a producing row with no month, losing
    its volume silently."""
    df = _two_completion_rows(_full_months)
    df["PRODUCTION_DATE"] = np.repeat(np.arange(202001, 202007, dtype=float), 2)
    df.loc[3, "PRODUCTION_DATE"] = np.nan
    if not with_days:
        df = df.drop(columns="DAYS_ON_PROD")
    with pytest.raises(ValueError, match="no PRODUCTION_DATE"):
        adapter.extract_field_production(df, "X")


def test_missing_month_without_volume_is_ignored(adapter):
    df = _two_completion_rows(_full_months)
    df["PRODUCTION_DATE"] = np.repeat(np.arange(202001, 202007, dtype=float), 2)
    df.loc[len(df)] = {
        "PRODUCTION_DATE": np.nan,
        "DAYS_ON_PROD": 0,
        "MON_O_PROD_VOL": 0.0,
        "BOEM_FIELD": "X",
    }
    ts = adapter.extract_field_production(df, "X")
    np.testing.assert_allclose(ts.rates, 2000.0)
