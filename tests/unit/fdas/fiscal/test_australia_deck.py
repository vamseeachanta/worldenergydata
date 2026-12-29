"""Australian Commonwealth-offshore fiscal deck (#824).

Sources (checked 25 Dec 2026, Federal Register of Legislation):
- Petroleum Resource Rent Tax (Imposition-General) Act 2012 (C2012A00021),
  as made, section 5: rate of tax on taxable profit of a petroleum project 40%.
- Income Tax Rates Act 1986 (C2004A03348), Compilation No. 66 of 1 July 2026,
  section 23(2)(b): company rate 30% (25% for a base rate entity, 23(2)(a)).
- Offshore Petroleum (Royalty) Act 2006 (C2006A00018), long title: royalty on
  petroleum recovered from the North West Shelf only.
Hand check: 40 / 100 = 0.40 and 30 / 100 = 0.30.
"""

from worldenergydata.fdas.fiscal import DEV_SYSTEMS, get_fiscal_terms


def test_australia_deck_loads_with_cited_rates():
    terms = get_fiscal_terms("australia")
    assert terms.country == "australia"
    assert terms.royalty.model == "none"
    for dev_system in (*DEV_SYSTEMS, "unmapped"):
        assert terms.royalty.rate_for(dev_system) == 0.0
    assert terms.income_tax["prrt"] == 0.40
    assert terms.income_tax["company_tax"] == 0.30
    assert "C2012A00021" in terms.source_ref
    assert "C2004A03348" in terms.source_ref
    assert "North West Shelf" in terms.notes


def test_australia_deck_names_no_gas_marker():
    """The AU gas marker hub and averaging basis are an owner decision."""
    assert get_fiscal_terms("australia").gas_price_marker is None
