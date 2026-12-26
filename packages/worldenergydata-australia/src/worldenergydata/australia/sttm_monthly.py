"""Monthly aggregation of an AEMO STTM hub price series (#824).

The STTM ex ante market price report (INT651, read by
:mod:`worldenergydata.australia.sttm_prices`) publishes one price per gas date
and hub. A fiscal deck prices gas month by month, so a daily hub series must be
reduced to a monthly series before it can serve as a gas marker.

What this module does and does not decide
-----------------------------------------
- The aggregation basis is a **caller input** with no default: ``daily_mean``
  (the arithmetic mean of the published gas-date prices in the month) or
  ``month_end`` (the price of the last published gas date of the month). Issue
  #824 leaves the hub and the averaging basis to the owner, so no basis, hub or
  marker is chosen here.
- Values stay as published. The INT651 header establishes neither a unit nor a
  currency, so this module performs no unit, currency or energy conversion:
  ``units`` and ``currency`` remain ``None`` and ``marker_selection`` remains
  ``NOT_ESTABLISHED``. The exchange-rate and heating-value basis is
  ``worldenergydata.fdas.analysis.fx_basis``; it takes the caller's own rate
  and heating value.
- Months are reported, never trimmed: ``days``, ``expected_days`` and
  ``complete_months`` expose partial months (the first and last month of a
  daily archive are usually partial), and ``administered_days`` counts the gas
  dates the publisher flagged as an administered price period. Administered
  days are refused by default, because an administered price is not a market
  outcome; ``include_administered=True`` takes them in and reports the count.

Arithmetic: exact decimal addition, then division in a local decimal context
this module sets to 28 significant digits, so the active context of the caller
does not change the result. ``month_end`` returns the published value
unchanged.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, Inexact, Rounded, localcontext

from .sttm_prices import STTMPriceInspection

__all__ = ["MONTHLY_BASES", "MonthlyHubPrices", "monthly_hub_prices"]

#: Aggregation bases this module implements. The choice is the caller's.
MONTHLY_BASES = ("daily_mean", "month_end")

#: Significant digits of the division that forms the daily mean. Set in a local
#: context, so the caller's active decimal context does not change the result.
MEAN_PRECISION = 28

#: Significant digits of the addition. Wide enough that the sum of a month of
#: published prices is exact (a published price carries a few decimal places).
SUM_PRECISION = 200

_ROUNDING = (
    "Exact decimal addition; the daily mean divides at 28 significant digits "
    "in a local decimal context, independent of the caller's active context. "
    "No rounding to a published price precision is applied. month_end returns "
    "the published value unchanged."
)


@dataclass(frozen=True)
class MonthlyHubPrices:
    """One hub's monthly series on a declared basis, with its coverage."""

    hub_identifier: str
    basis: str
    prices: dict[str, Decimal]
    days: dict[str, int]
    expected_days: dict[str, int]
    administered_days: dict[str, int]
    last_gas_date: dict[str, date]
    complete_months: tuple[str, ...]
    include_administered: bool = False
    rounding: str = _ROUNDING
    marker_selection: str = "NOT_ESTABLISHED"
    checks: tuple[str, ...] = field(default=())

    @property
    def units(self) -> None:
        """The INT651 header does not establish units."""
        return None

    @property
    def currency(self) -> None:
        """The INT651 header does not establish a currency."""
        return None


def monthly_hub_prices(
    inspection: STTMPriceInspection,
    hub_identifier: str,
    *,
    basis: str,
    include_administered: bool = False,
) -> MonthlyHubPrices:
    """Reduce one hub's gas-date prices to a monthly series.

    Args:
        inspection: Result of ``inspect_sttm_ex_ante_csv``.
        hub_identifier: The hub whose series is wanted, as published.
        basis: ``daily_mean`` or ``month_end``. Required; no default.
        include_administered: Take in the gas dates the publisher flagged as
            an administered price period. ``False`` refuses them and names the
            months they fall in.

    Returns:
        ``MonthlyHubPrices``: ``YYYY-MM`` keyed prices in month order, with the
        published-day count, the calendar-day count, the administered-day count
        and the last published gas date of each month.

    Raises:
        ValueError: an unknown basis, a non-bool ``include_administered``, a
            hub with no records, or an administered-price day that the caller
            has not taken in.
    """
    if basis not in MONTHLY_BASES:
        raise ValueError(f"basis must be one of {MONTHLY_BASES}, got {basis!r}")
    if not isinstance(include_administered, bool):
        raise ValueError("include_administered must be True or False")

    records = [
        record
        for record in inspection.records
        if record.hub_identifier == hub_identifier
    ]
    if not records:
        raise ValueError(f"no records for hub {hub_identifier!r}")

    administered = sorted(
        {
            _key(record.gas_date)
            for record in records
            if record.administered_price_period
        }
    )
    if administered and not include_administered:
        raise ValueError(
            "administered price period rows in "
            f"{', '.join(administered)}: pass include_administered=True to "
            "take them into the monthly series, or exclude those months"
        )

    prices: dict[str, Decimal] = {}
    days: dict[str, int] = {}
    expected: dict[str, int] = {}
    administered_days: dict[str, int] = {}
    last_date: dict[str, date] = {}

    by_month: dict[str, list[tuple[date, Decimal, bool]]] = {}
    for record in records:
        by_month.setdefault(_key(record.gas_date), []).append(
            (
                record.gas_date,
                record.ex_ante_market_price,
                record.administered_price_period,
            )
        )

    for month in sorted(by_month):
        rows = sorted(by_month[month])
        year, month_number = (int(part) for part in month.split("-"))
        days[month] = len(rows)
        expected[month] = calendar.monthrange(year, month_number)[1]
        administered_days[month] = sum(1 for _, _, flag in rows if flag)
        last_date[month] = rows[-1][0]
        if basis == "month_end":
            prices[month] = rows[-1][1]
        else:
            # Exact addition, then one division at a fixed precision. The
            # caller's active context (a reduced precision, an Inexact or
            # Rounded trap) must not reach this arithmetic.
            with localcontext() as context:
                context.prec = SUM_PRECISION
                context.traps[Inexact] = False
                context.traps[Rounded] = False
                total = Decimal(0)
                for _, value, _ in rows:
                    total += value
                context.prec = MEAN_PRECISION
                prices[month] = +(total / Decimal(len(rows)))

    complete = tuple(month for month in prices if days[month] == expected[month])
    partial = tuple(month for month in prices if days[month] != expected[month])

    checks = [
        "source_units: publisher unit definitions are required (NOT_ESTABLISHED)",
        "reuse_rights: source-specific reuse rights are required (NOT_ESTABLISHED)",
        "marker_selection: the hub and averaging basis of an Australian fiscal "
        "deck marker are an owner decision (#824)",
        "currency_basis: the fiscal engine prices in USD; fx_basis takes the "
        "caller's own rate and heating value",
    ]
    if partial:
        checks.append(
            "partial_months: " + ", ".join(partial) + " hold fewer published "
            "gas dates than calendar days"
        )
    if administered_days and any(administered_days.values()):
        taken = ", ".join(
            month for month, count in administered_days.items() if count
        )
        checks.append(
            f"administered_days: administered price periods included in {taken}"
        )

    return MonthlyHubPrices(
        hub_identifier=hub_identifier,
        basis=basis,
        prices=prices,
        days=days,
        expected_days=expected,
        administered_days=administered_days,
        last_gas_date=last_date,
        complete_months=complete,
        include_administered=include_administered,
        checks=tuple(checks),
    )


def _key(gas_date: date) -> str:
    return f"{gas_date.year:04d}-{gas_date.month:02d}"
