"""Reuse terms of the AUD/USD rate sources (#824): RBA F11.1 and Board H.10.

The terms were read on 2026-12-25 from the RBA Copyright and Disclaimer
Notice (https://www.rba.gov.au/copyright/) and the F11.1 CSV source row
(https://www.rba.gov.au/statistics/tables/csv/f11.1-data.csv).
"""

import subprocess
from pathlib import Path

from worldenergydata.fdas.analysis.fx_basis import FRB_H10_AUD_USD, RBA_F11_1_AUD_USD

REPO_ROOT = Path(__file__).resolve().parents[4]


def test_aud_usd_column_is_recorded_as_third_party_material():
    terms = RBA_F11_1_AUD_USD
    assert terms["series_id"] == "FXRUSD"
    assert terms["column"] == "A$1=USD"
    assert terms["units"] == "USD"
    assert terms["source"] == "WM/Reuters"
    assert terms["retrieved"] == "2026-12-25"
    # The RBA's CC BY 4.0 grant excludes Third Party Material (Notice s 2).
    assert terms["cc_by_4_0"] is False
    assert terms["redistribution"] == "needs third-party consent"
    assert "s 2" in terms["clauses"] and "s 5" in terms["clauses"]


def test_no_aud_usd_series_is_committed():
    # Rates stay caller inputs: no tracked file carries the F11.1 USD series.
    tracked = subprocess.run(
        ["git", "grep", "-l", "-I", "FXRUSD", "--", ":!tests/", ":!*.py", ":!*.md"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert tracked.stdout.strip() == ""


def test_h10_aud_rate_is_recorded_as_public_domain_board_data():
    # Read 2026-12-26: H.10 About page, H.10 and G.5 current releases, and the
    # Board's Website Policies (Copyright/trademark).
    terms = FRB_H10_AUD_USD
    assert terms["daily_release"] == "H.10 Foreign Exchange Rates"
    assert terms["monthly_release"] == "G.5 Foreign Exchange Rates (monthly averages)"
    assert terms["currency"] == "AUSTRALIA DOLLAR"
    # The asterisk on the AUD row: U.S. dollars per currency unit, the
    # convention monthly_prices_to_usd takes.
    assert terms["quote"] == "U.S. dollars per currency unit"
    assert terms["matches_usd_per_unit"] is True
    assert "noon buying rates in New York" in terms["basis"]
    assert "Federal Reserve Bank of New York" in terms["basis"]
    assert terms["retrieved"] == "2026-12-26"
    assert terms["terms_url"] == "https://www.federalreserve.gov/disclaimer.htm"
    assert terms["public_domain"] is True
    assert terms["redistribution"] == "permitted; cite the Board as the source"
    assert terms["non_board_marking_on_pages"] is False


def test_h10_record_holds_no_rate_values():
    # The record states terms only; rates stay caller inputs.
    assert all(
        not isinstance(v, (int, float)) or isinstance(v, bool)
        for v in FRB_H10_AUD_USD.values()
    )
