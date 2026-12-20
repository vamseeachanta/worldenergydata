"""PRO-142 rule 1: the cross-basin example discounts months at (1 + r) ** (1/12) - 1.

Hand calculation (synthetic GoM profile, capex 0, price 1 USD/bbl, opex 2 USD/bbl):
    12 months, 1 bbl in month 12 only. Month 12: revenue 1, opex 2,
    royalty 0.1875 * 1 = 0.1875, taxable max(0, 1 - 0.1875 - 2) = 0, so
    net = 1 - 2 - 0.1875 = -1.1875 USD.
    Yearly 10 %: factor at month 12 = (1.10 ** (1/12)) ** 12 = 1.10,
    NPV = -1.1875 / 1.10 = -1.079 545 USD.
    Main used 0.10 / 12 a month: (1 + 0.10/12) ** 12 = 1.104 713,
    NPV = -1.1875 / 1.104 713 = -1.074 940 USD.
"""

import pytest

from worldenergydata.ukcs.analysis.cross_basin_example import (
    BasinProfile,
    CrossBasinComparator,
)


def test_month_twelve_is_discounted_by_one_year_at_the_yearly_rate():
    profile = BasinProfile(
        name="Synthetic",
        basin="Synthetic",
        monthly_production_bbl=[0.0] * 11 + [1.0],
        oil_price_usd_bbl=1.0,
        capex_mm_usd=0.0,
        opex_per_bbl_usd=2.0,
        fiscal_regime="gom",
    )
    npv, _ = CrossBasinComparator(discount_rate=0.10)._compute(profile)
    assert npv == pytest.approx(-1.1875 / 1.10)
