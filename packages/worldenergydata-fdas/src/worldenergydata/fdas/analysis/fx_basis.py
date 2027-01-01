"""Exchange-rate and heating-value basis for the USD cashflow engine (#824).

The cashflow engine prices gas in realized USD/Mcf and refuses a non-USD
fiscal deck. A gas marker quoted in another currency, or per unit of energy,
must first be brought to that basis. This module does that conversion
explicitly. It holds no exchange rate, averaging basis or heating value:
every one is a caller input, so the source and basis stay with the caller.

Conversion, month by month on the engine's ``YYYY-MM`` keys:

``USD/Mcf = price [local/GJ] x rate [USD per 1 local unit] x HV [GJ/Mcf]``

Rate convention: USD per one unit of the local currency, as quoted in the
Reserve Bank of Australia statistical table F11.1 "Exchange Rates", column
"A$1=USD" (units USD, daily, type Indicative, source WM/Reuters; read
2026-12-25 from https://www.rba.gov.au/statistics/tables/csv/f11.1-data.csv).
Reuse terms of that column (``RBA_F11_1_AUD_USD``, read 2026-12-25 from
the RBA Copyright and Disclaimer Notice, https://www.rba.gov.au/copyright/):
its source row names WM/Reuters, so it is Third Party Material under Notice
s 2 and outside the RBA's CC BY 4.0 grant. Notice s 2 and s 5 require the
consent of the third party, or its published licence terms, before such data
are reproduced or published. The third party's terms are not established
here, so no rate is committed and every rate stays a caller input. The
monthly averaging basis (daily mean, month end) is also the caller's choice;
none is applied here.

A rate source whose terms allow use (``FRB_H10_AUD_USD``, read 2026-12-26):
the Federal Reserve Board's H.10 daily and G.5 monthly releases quote the
Australian dollar in U.S. dollars per currency unit, the convention taken
here. The rates are noon buying rates in New York for cable transfers,
certified by the Federal Reserve Bank of New York for customs purposes
(H.10 About page). The Board's Website Policies state that Board website
information, unless otherwise indicated, is in the public domain and may be
copied and distributed without permission, citing the Board as the source.
The H.10 and G.5 pages read carry no non-Board marking on the rates
(inference from those pages). No rate is committed here either.
"""

from collections.abc import Mapping
from math import isfinite

from .gas_revenue import _validate_month

# Published facts of the F11.1 column, then the reuse status that follows from
# the RBA Notice. Redistribution needs the third party's consent (inference
# from Notice s 2 and s 5; the third party's own terms are not established).
RBA_F11_1_AUD_USD = {
    "table": "F11.1 Exchange Rates",
    "url": "https://www.rba.gov.au/statistics/tables/csv/f11.1-data.csv",
    "column": "A$1=USD",
    "series_id": "FXRUSD",
    "units": "USD",
    "frequency": "Daily",
    "type": "Indicative",
    "source": "WM/Reuters",
    "retrieved": "2026-12-25",
    "terms_url": "https://www.rba.gov.au/copyright/",
    "clauses": "Notice s 2 (Excluded Material: Third Party Material), "
    "s 5 (Financial Data terms), s 3 (attribution)",
    "cc_by_4_0": False,
    "redistribution": "needs third-party consent",
}

# Published facts of the Board's H.10 and G.5 releases and of its Website
# Policies, read 2026-12-26. ``non_board_marking_on_pages`` is an inference
# from the pages read: neither release page marks the rates as non-Board
# material, the exception the Website Policies name.
FRB_H10_AUD_USD = {
    "daily_release": "H.10 Foreign Exchange Rates",
    "daily_url": "https://www.federalreserve.gov/releases/h10/current/default.htm",
    "monthly_release": "G.5 Foreign Exchange Rates (monthly averages)",
    "monthly_url": "https://www.federalreserve.gov/releases/g5/current/default.htm",
    "about_url": "https://www.federalreserve.gov/releases/h10/about.htm",
    "currency": "AUSTRALIA DOLLAR",
    "quote": "U.S. dollars per currency unit",
    "matches_usd_per_unit": True,
    "basis": "noon buying rates in New York for cable transfers, certified by "
    "the Federal Reserve Bank of New York for customs purposes (section 522 "
    "of the amended Tariff Act of 1930)",
    "monthly_basis": "averages of the daily noon buying rates (G.5)",
    "retrieved": "2026-12-26",
    "terms_url": "https://www.federalreserve.gov/disclaimer.htm",
    "clauses": "Website Policies, Copyright/trademark",
    "public_domain": True,
    "redistribution": "permitted; cite the Board as the source",
    "non_board_marking_on_pages": False,
    "download_note": "G.5 page, 2026-12-26: the Data Download Program "
    "preformatted packages retire 31 March 2027 and the DDP page 1 July 2027",
}


def monthly_prices_to_usd(
    prices: Mapping[str, float], usd_per_unit: Mapping[str, float]
) -> dict[str, float]:
    """Convert a month-keyed local-currency price series to USD.

    Args:
        prices: ``YYYY-MM`` -> price in the local currency (any per-unit
            basis; the basis is unchanged). Finite and nonnegative.
        usd_per_unit: ``YYYY-MM`` -> USD per one unit of the local currency
            for that month. Finite and positive. Extra months are ignored.

    Returns:
        ``YYYY-MM`` -> price in USD on the same per-unit basis.

    Raises:
        ValueError: a non-mapping series, an invalid month key, an invalid
            price or rate, or a price month with no rate.
    """
    _require_mapping(prices, "prices")
    _require_mapping(usd_per_unit, "usd_per_unit")
    converted = {}
    for month, raw_price in prices.items():
        _validate_month(month)
        price = _finite(raw_price, f"price for {month}", allow_zero=True)
        if month not in usd_per_unit:
            raise ValueError(f"Missing USD exchange rate for {month}")
        rate = _finite(usd_per_unit[month], f"exchange rate for {month}")
        converted[month] = _checked_product(price, rate, month)
    return converted


def energy_price_per_gj_to_per_mcf(
    prices_per_gj: Mapping[str, float], *, gj_per_mcf: float
) -> dict[str, float]:
    """Convert a month-keyed price per GJ to a price per Mcf.

    Args:
        prices_per_gj: ``YYYY-MM`` -> price per GJ. Finite and nonnegative.
        gj_per_mcf: Heating value of the sold gas in GJ per Mcf, on the
            same (gross or net) basis as the price. Required; no default.

    Returns:
        ``YYYY-MM`` -> price per Mcf in the same currency.
    """
    _require_mapping(prices_per_gj, "prices_per_gj")
    hv = _finite(gj_per_mcf, "gj_per_mcf")
    converted = {}
    for month, raw_price in prices_per_gj.items():
        _validate_month(month)
        price = _finite(raw_price, f"price for {month}", allow_zero=True)
        converted[month] = _checked_product(price, hv, month)
    return converted


def _require_mapping(series: object, label: str) -> None:
    if not isinstance(series, Mapping):
        raise ValueError(f"{label} must be a mapping of YYYY-MM to values")


def _finite(value: object, label: str, *, allow_zero: bool = False) -> float:
    # Booleans and strings are not quantities.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Invalid {label}: expected a number, got {value!r}")
    number = float(value)
    if not isfinite(number) or number < 0 or (number == 0 and not allow_zero):
        bound = "nonnegative" if allow_zero else "positive"
        raise ValueError(f"Invalid {label}: expected a finite {bound} number")
    return number


def _checked_product(a: float, b: float, month: str) -> float:
    result = a * b
    if not isfinite(result):
        raise ValueError(f"Non-finite converted price for {month}")
    return result
