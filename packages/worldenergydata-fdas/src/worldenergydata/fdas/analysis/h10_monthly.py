"""Monthly USD per AUD from the Board's H.10 daily rates (#824).

``monthly_prices_to_usd`` (``fx_basis``) takes one USD-per-AUD rate per
``YYYY-MM`` month. The H.10 history page (``h10_history``) gives one rate per
business day. This module reduces the daily series to a monthly one.

What this module does and does not decide
-----------------------------------------
- The basis is a caller input with no default: ``daily_mean`` (the
  arithmetic mean of the published days of the month) or ``month_end`` (the
  rate of the last published day of the month). Issue #824 leaves the
  averaging basis of the Australian marker to the owner, and the FX basis
  should match it, so none is chosen here.
- ``daily_mean`` is the basis of the Board's G.5 release, "averages of the
  daily noon buying rates" (``fx_basis.FRB_H10_AUD_USD["monthly_basis"]``).
  ``differences_from_g5`` compares a ``daily_mean`` series with a G.5 page at
  the four decimals G.5 publishes, so a fetched H.10 page can be checked
  against the Board's own monthly values.
- ``ND`` days are counted, never filled. A month with only ``ND`` days has no
  rate and is listed in ``no_rate_months``.
- The first and last months of the series are listed in ``edge_months``: the
  page may start or end inside them (the 2026-12-26 page ended on 18
  December), so their mean may cover part of the month only. The reader holds
  no business-day calendar, so other months are not checked for coverage.
- No rate is committed and no rounding is applied; the mean uses
  ``math.fsum``.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from math import fsum

from .g5_release import G5Rates
from .h10_history import H10_AUD_HISTORY_URL, UNIT_LINE, H10DailyRates

__all__ = [
    "G5_DECIMALS",
    "MONTHLY_BASES",
    "H10MonthlyRates",
    "differences_from_g5",
    "monthly_usd_per_aud",
]

#: Bases this module implements. The choice is the caller's.
MONTHLY_BASES = ("daily_mean", "month_end")

#: Decimals of a G.5 monthly rate (four on the 2026-12-26 page).
G5_DECIMALS = 4


@dataclass(frozen=True)
class H10MonthlyRates:
    """USD per AUD by month on a declared basis, with its coverage."""

    basis: str
    rates: dict[str, float]
    rate_days: dict[str, int]
    no_data_days: dict[str, int]
    last_rate_date: dict[str, str]
    no_rate_months: tuple[str, ...]
    edge_months: tuple[str, ...]
    release_date: str | None
    quote: str = UNIT_LINE
    source_url: str = H10_AUD_HISTORY_URL
    checks: tuple[str, ...] = field(default=())


def monthly_usd_per_aud(daily: H10DailyRates, *, basis: str) -> H10MonthlyRates:
    """Reduce H.10 daily USD-per-AUD rates to a monthly series.

    Args:
        daily: Result of ``read_h10_daily_usd_per_aud``.
        basis: ``daily_mean`` or ``month_end``. Required; no default.

    Returns:
        ``H10MonthlyRates`` with ``YYYY-MM`` -> USD per AUD in month order,
        ready for ``fx_basis.monthly_prices_to_usd``, and per month the count
        of published days, of ``ND`` days and the last published date.

    Raises:
        ValueError: an unknown basis, an input that is not ``H10DailyRates``,
            or a series with no rates.
    """
    if basis not in MONTHLY_BASES:
        raise ValueError(f"basis must be one of {MONTHLY_BASES}, got {basis!r}")
    if not isinstance(daily, H10DailyRates):
        raise ValueError("daily must be the H10DailyRates of read_h10_daily_usd_per_aud")
    if not daily.rates:
        raise ValueError("The daily series holds no rates")

    by_month: dict[str, list[tuple[str, float]]] = {}
    for day, rate in daily.rates.items():
        by_month.setdefault(day[:7], []).append((day, rate))
    no_data_days: dict[str, int] = {}
    for day in daily.no_data_dates:
        no_data_days[day[:7]] = no_data_days.get(day[:7], 0) + 1

    rates: dict[str, float] = {}
    rate_days: dict[str, int] = {}
    last_rate_date: dict[str, str] = {}
    for month in sorted(by_month):
        rows = sorted(by_month[month])
        rate_days[month] = len(rows)
        last_rate_date[month] = rows[-1][0]
        if basis == "month_end":
            rates[month] = rows[-1][1]
        else:
            rates[month] = fsum(rate for _, rate in rows) / len(rows)

    no_rate_months = tuple(sorted(set(no_data_days) - set(rates)))
    all_months = sorted(set(rates) | set(no_data_days))
    edge_months = tuple(dict.fromkeys((all_months[0], all_months[-1])))
    checks = (
        "averaging basis: the basis of the Australian marker is an owner "
        "decision (#824); the FX basis should match it",
        "edge_months: " + ", ".join(edge_months) + " may cover part of the "
        "month only (series start and end)",
        "reuse: H.10 rates are Board material in the public domain; cite the "
        "Board (fx_basis.FRB_H10_AUD_USD)",
    )
    return H10MonthlyRates(
        basis=basis,
        rates=rates,
        rate_days=rate_days,
        no_data_days={m: no_data_days.get(m, 0) for m in all_months},
        last_rate_date=last_rate_date,
        no_rate_months=no_rate_months,
        edge_months=edge_months,
        release_date=daily.release_date,
        checks=checks,
    )


def differences_from_g5(
    monthly: H10MonthlyRates, g5: G5Rates
) -> dict[str, tuple[float, float]]:
    """Months where the H.10 daily mean and the G.5 value differ at 4 dp.

    Args:
        monthly: A ``daily_mean`` result of ``monthly_usd_per_aud``.
        g5: Result of ``read_g5_usd_per_aud``.

    Returns:
        ``YYYY-MM`` -> (H.10 daily mean, G.5 value) for each month both hold
        whose mean, rounded by ``round`` to ``G5_DECIMALS``, is not the G.5
        value. An empty mapping means every shared month agrees.

    Raises:
        ValueError: a basis other than ``daily_mean``, or no shared month.
    """
    if monthly.basis != "daily_mean":
        raise ValueError("G.5 publishes monthly means: compare a daily_mean series")
    if not isinstance(g5.rates, Mapping):
        raise ValueError("g5 must be the G5Rates of read_g5_usd_per_aud")
    shared = sorted(set(monthly.rates) & set(g5.rates))
    if not shared:
        raise ValueError("The H.10 and G.5 series have no month in common")
    return {
        month: (monthly.rates[month], g5.rates[month])
        for month in shared
        if round(monthly.rates[month], G5_DECIMALS) != round(g5.rates[month], G5_DECIMALS)
    }
