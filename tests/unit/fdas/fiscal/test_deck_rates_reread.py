"""Income-tax rates of the fiscal decks, re-read from their public sources.

Issue: aceengineer-website#820 (fiscal_terms_lookup needs every source opened
again before release). Sources read on 2 Jan 2027:

- Norway: https://www.norskpetroleum.no/en/economy/petroleum-tax/
  (section "Petroleum tax", updated 08.10.2026): ordinary company tax 22 %,
  special tax 71.8 % "in order to maintain a combined marginal tax rate of
  78 %"; the special tax rate was raised from 56 % to 71.8 % with the
  cash-flow special tax from income year 2022; royalties are no longer part of
  the tax system.
- UK: https://www.gov.uk/government/publications/july-statement-2024-changes-
  to-the-energy-oil-and-gas-profits-levy/changes-to-the-energy-oil-and-gas-
  profits-levy (published 29 July 2024, "Energy Profits Levy Changes"): the
  levy rises from 35 % to 38 % from 1 November 2024, applies to 31 March 2030,
  and the headline upstream rate becomes 78 %.
"""

from decimal import Decimal

from worldenergydata.fdas.fiscal import get_fiscal_terms


def _rate(country: str, key: str) -> Decimal:
    return Decimal(str(get_fiscal_terms(country).income_tax[key]))


def test_norway_special_tax_is_the_cash_flow_rate_from_2022():
    assert _rate("norway", "special_petroleum_tax") == Decimal("0.718")


def test_norway_marginal_rate_follows_from_the_special_tax_base():
    # The special tax base deducts the ordinary tax: 0.22 + 0.718 x (1 - 0.22).
    cit = _rate("norway", "ordinary_cit")
    special = _rate("norway", "special_petroleum_tax")
    combined = cit + special * (1 - cit)
    assert combined == Decimal("0.78004")
    assert _rate("norway", "marginal_rate") == Decimal("0.78")


def test_uk_energy_profits_levy_is_38_percent_from_november_2024():
    assert _rate("uk", "energy_profits_levy") == Decimal("0.38")


def test_uk_headline_rate_is_78_percent():
    total = sum(
        _rate("uk", key)
        for key in ("ring_fence_cit", "supplementary_charge", "energy_profits_levy")
    )
    assert total == Decimal("0.78")


def test_uk_deck_names_the_levy_period():
    notes = get_fiscal_terms("uk").notes
    assert "1 November 2024" in notes
    assert "31 March 2030" in notes
