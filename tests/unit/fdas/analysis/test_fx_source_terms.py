"""Reuse terms of the RBA F11.1 ``A$1=USD`` column (#824).

The terms were read on 2026-12-25 from the RBA Copyright and Disclaimer
Notice (https://www.rba.gov.au/copyright/) and the F11.1 CSV source row
(https://www.rba.gov.au/statistics/tables/csv/f11.1-data.csv).
"""

import subprocess
from pathlib import Path

from worldenergydata.fdas.analysis.fx_basis import RBA_F11_1_AUD_USD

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
