"""Monthly aggregation of a synthetic STTM hub series (#824).

All numbers are invented parser tokens, as in test_sttm_prices.py: no publisher
records or market prices. Expected values are hand arithmetic on those tokens
on the declared basis, not price estimates. No unit, currency or energy
conversion happens in this slice.
"""

from datetime import date
from decimal import (
    ROUND_DOWN,
    ROUND_HALF_EVEN,
    Decimal,
    Inexact,
    Overflow,
    localcontext,
)

import pytest

from worldenergydata.australia.sttm_monthly import (
    MONTHLY_BASES,
    monthly_hub_prices,
)
from worldenergydata.australia.sttm_prices import inspect_sttm_ex_ante_csv

HEADER = (
    "gas_date,hub_identifier,hub_name,schedule_identifier,ex_ante_market_price,"
    "administered_price_period,cap_applied,administered_price_cap,schedule_price,"
    "approval_datetime,report_datetime"
)


def _row(day, month, year, price, hub="AAA", administered="N", schedule="100"):
    cap_applied = "N" if administered == "Y" else ""
    return (
        f"{day} {month} {year},{hub},Synthetic hub A,{schedule},{price},"
        f"{administered},{cap_applied},,,"
        f"01 Jan 2026 11:31:21,01 Jan 2026 11:32:29"
    )


def _inspect(*rows):
    raw = (HEADER + "\r\n" + "\r\n".join(rows) + "\r\n").encode()
    # Test-only resource budgets; not engineering acceptance limits.
    return inspect_sttm_ex_ante_csv(raw, max_bytes=max(1, len(raw)), max_rows=100)


def _january_full(prices):
    """31 rows for January 2026, one per gas date, with the given prices."""
    return [
        _row(f"{day:02d}", "Jan", "2026", price, schedule=f"{100 + day}")
        for day, price in zip(range(1, 32), prices)
    ]


def test_declared_bases():
    assert MONTHLY_BASES == ("daily_mean", "month_end")


def test_daily_mean_is_the_hand_arithmetic_of_the_published_rows():
    report = _inspect(
        _row("01", "Jan", "2026", "2.0000"),
        _row("02", "Jan", "2026", "4.0000", schedule="101"),
        _row("03", "Jan", "2026", "6.0000", schedule="102"),
    )
    out = monthly_hub_prices(report, "AAA", basis="daily_mean")
    # (2.0000 + 4.0000 + 6.0000) / 3 = 4
    assert out.prices == {"2026-01": Decimal("4")}
    assert out.days == {"2026-01": 3}
    assert out.expected_days == {"2026-01": 31}
    assert out.complete_months == ()
    assert out.basis == "daily_mean"
    assert out.hub_identifier == "AAA"


def test_month_end_takes_the_last_gas_date_of_the_month():
    report = _inspect(
        _row("01", "Jan", "2026", "2.0000"),
        _row("03", "Jan", "2026", "6.0000", schedule="102"),
        _row("02", "Jan", "2026", "4.0000", schedule="101"),
    )
    out = monthly_hub_prices(report, "AAA", basis="month_end")
    assert out.prices == {"2026-01": Decimal("6.0000")}
    assert out.last_gas_date == {"2026-01": date(2026, 1, 3)}


def test_complete_month_is_reported_only_when_every_gas_date_is_present():
    report = _inspect(*_january_full(["1.0000"] * 31))
    out = monthly_hub_prices(report, "AAA", basis="daily_mean")
    assert out.complete_months == ("2026-01",)
    assert out.days == {"2026-01": 31}
    assert out.prices == {"2026-01": Decimal("1")}


def test_months_are_separated_and_keyed_as_yyyy_mm():
    report = _inspect(
        _row("31", "Dec", "2025", "1.0000"),
        _row("01", "Jan", "2026", "3.0000", schedule="101"),
    )
    out = monthly_hub_prices(report, "AAA", basis="daily_mean")
    assert list(out.prices) == ["2025-12", "2026-01"]
    assert out.prices["2025-12"] == Decimal("1")
    assert out.expected_days == {"2025-12": 31, "2026-01": 31}


def test_february_leap_year_expected_days():
    report = _inspect(_row("29", "Feb", "2028", "1.0000"))
    out = monthly_hub_prices(report, "AAA", basis="daily_mean")
    assert out.expected_days == {"2028-02": 29}


def test_administered_price_days_are_refused_unless_the_caller_includes_them():
    report = _inspect(
        _row("01", "Jan", "2026", "2.0000"),
        _row("02", "Jan", "2026", "100.0000", schedule="101", administered="Y"),
    )
    with pytest.raises(ValueError) as excinfo:
        monthly_hub_prices(report, "AAA", basis="daily_mean")
    assert "administered" in str(excinfo.value)
    out = monthly_hub_prices(
        report, "AAA", basis="daily_mean", include_administered=True
    )
    # (2.0000 + 100.0000) / 2 = 51
    assert out.prices == {"2026-01": Decimal("51")}
    assert out.administered_days == {"2026-01": 1}


def test_administered_days_are_zero_when_none_are_published():
    report = _inspect(_row("01", "Jan", "2026", "2.0000"))
    out = monthly_hub_prices(report, "AAA", basis="daily_mean")
    assert out.administered_days == {"2026-01": 0}


def test_unknown_basis_hub_and_empty_series_are_refused():
    report = _inspect(_row("01", "Jan", "2026", "2.0000"))
    with pytest.raises(ValueError):
        monthly_hub_prices(report, "AAA", basis="month_mean")
    with pytest.raises(ValueError):
        monthly_hub_prices(report, "ZZZ", basis="daily_mean")
    with pytest.raises(ValueError):
        monthly_hub_prices(report, "AAA", basis="daily_mean", include_administered=1)


def test_units_currency_and_marker_selection_stay_unestablished():
    report = _inspect(_row("01", "Jan", "2026", "2.0000"))
    out = monthly_hub_prices(report, "AAA", basis="daily_mean")
    assert out.units is None
    assert out.currency is None
    assert out.marker_selection == "NOT_ESTABLISHED"


def test_mean_is_exact_decimal_arithmetic_not_binary_float():
    report = _inspect(
        _row("01", "Jan", "2026", "0.1000"),
        _row("02", "Jan", "2026", "0.2000", schedule="101"),
    )
    out = monthly_hub_prices(report, "AAA", basis="daily_mean")
    assert out.prices["2026-01"] == Decimal("0.15")
    assert isinstance(out.prices["2026-01"], Decimal)


def test_a_repeating_mean_keeps_its_published_precision_statement():
    report = _inspect(
        _row("01", "Jan", "2026", "1.0000"),
        _row("02", "Jan", "2026", "2.0000", schedule="101"),
        _row("03", "Jan", "2026", "2.0000", schedule="102"),
    )
    out = monthly_hub_prices(report, "AAA", basis="daily_mean")
    # 5 / 3 is not exact in decimal: the mean is carried at 28 significant
    # digits and the rounding statement says so.
    assert out.prices["2026-01"] == Decimal(5) / Decimal(3)
    assert "28 significant digits" in out.rounding


def test_the_callers_decimal_context_does_not_change_the_monthly_price():
    """A reduced precision or a trap in the caller's context stays outside."""
    report = _inspect(
        _row("01", "Jan", "2026", "1.0000"),
        _row("02", "Jan", "2026", "2.0000", schedule="101"),
        _row("03", "Jan", "2026", "2.0000", schedule="102"),
    )
    expected = monthly_hub_prices(report, "AAA", basis="daily_mean").prices
    with localcontext() as context:
        context.rounding = ROUND_DOWN
        context.prec = 4
        context.traps[Inexact] = True
        out = monthly_hub_prices(report, "AAA", basis="daily_mean")
    assert out.prices == expected
    assert out.prices["2026-01"] != Decimal("1.667")
    assert len(out.prices["2026-01"].as_tuple().digits) == 28


@pytest.mark.parametrize(
    "rounding,trap",
    [(ROUND_DOWN, False), (ROUND_HALF_EVEN, False), (ROUND_HALF_EVEN, True)],
)
def test_daily_mean_can_sum_above_callers_exponent_limit(rounding, trap):
    report = _inspect(*_january_full(["35.0000"] * 31))
    with localcontext() as context:
        context.Emax = 2
        context.rounding = rounding
        context.traps[Overflow] = trap
        out = monthly_hub_prices(report, "AAA", basis="daily_mean")
    assert out.prices == {"2026-01": Decimal("35.0000")}
    assert out.complete_months == ("2026-01",)
