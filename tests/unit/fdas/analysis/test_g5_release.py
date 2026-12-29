"""Reader of the Board's G.5 monthly release page, Australian dollar row (#824).

The fixture copies the markup of
https://www.federalreserve.gov/releases/g5/current/default.htm as observed on
2026-12-26 (table title, column headers, the starred AUSTRALIA row and the
footnote). The rates in it are invented; no Board rate is committed.
"""

import pytest

from worldenergydata.fdas.analysis.fx_basis import monthly_prices_to_usd
from worldenergydata.fdas.analysis.g5_release import read_g5_usd_per_aud

ROW_AUD = """<tr>
<th id="r1" headers="a1"> *AUSTRALIA         </th>
<td headers="a2 a1 r1">DOLLAR   </td>
<td headers="a3 a1 r1">        {c3}</td>
<td headers="a4 a1 r1">        {c4}</td>
<td headers="a5 a1 r1">        {c5}</td>
<td headers="a6 a1 r1">        {c6}</td>
</tr>"""

ROW_BRL = """<tr>
<th id="r1" headers="a1">  BRAZIL            </th>
<td headers="a2 a1 r1">REAL     </td>
<td headers="a3 a1 r1">        5.0000</td>
<td headers="a4 a1 r1">        5.1000</td>
<td headers="a5 a1 r1">        5.2000</td>
<td headers="a6 a1 r1">        5.3000</td>
</tr>"""

PAGE = """<html><body>
<div class="dates">Release Date:       December 8, 2026   </div>
<h5 class="tablehead">Foreign Exchange Rates -- G.5 Monthly</h5>
<table class="pubtables" title="Foreign Exchange Rates -- G.5 Monthly">
<thead>
<tr>
<th id="a1" colspan="1">COUNTRY</th>
<th id="a2">CURRENCY</th>
<th id="a3">      November 2026</th>
<th id="a4">       October 2026</th>
<th id="a5">     September 2026</th>
<th id="a6">      November 2025</th>
</tr>
</thead>
<p>(Rates in currency units per U.S. dollar except as noted)</p>
{rows}
</table>
<p>{footnote}</p>
</body></html>"""

FOOTNOTE = "*  U.S. dollars per currency unit."


def page(c3="0.6000", c4="0.6100", c5="0.6200", c6="0.6300", aud=None, **kw):
    aud_row = ROW_AUD.format(c3=c3, c4=c4, c5=c5, c6=c6) if aud is None else aud
    return PAGE.format(
        rows=kw.get("rows", ROW_BRL + "\n" + aud_row),
        footnote=kw.get("footnote", FOOTNOTE),
    )


def test_reads_the_aud_row_as_month_keyed_usd_per_aud():
    result = read_g5_usd_per_aud(page())
    assert result.release_date == "2026-12-08"
    assert result.rates == {
        "2026-11": 0.6,
        "2026-10": 0.61,
        "2026-09": 0.62,
        "2025-11": 0.63,
    }
    assert result.no_data_months == ()
    assert result.quote == "U.S. dollars per currency unit"


def test_rates_feed_monthly_prices_to_usd():
    # Hand check: 10.00 AUD/GJ x 0.6000 USD/AUD = 6.00 USD/GJ.
    rates = read_g5_usd_per_aud(page()).rates
    assert monthly_prices_to_usd({"2026-11": 10.0}, rates) == {
        "2026-11": pytest.approx(6.0)
    }


def test_no_data_months_are_listed_not_filled():
    result = read_g5_usd_per_aud(page(c4="ND"))
    assert "2026-10" not in result.rates
    assert result.no_data_months == ("2026-10",)


def test_refuses_an_unstarred_aud_row():
    # Without the asterisk the row would be AUD per USD: refuse, do not invert.
    unstarred = ROW_AUD.replace("*AUSTRALIA", " AUSTRALIA").format(
        c3="1.6", c4="1.6", c5="1.6", c6="1.6"
    )
    with pytest.raises(ValueError, match="asterisk"):
        read_g5_usd_per_aud(page(aud=unstarred))


def test_refuses_a_page_without_the_footnote():
    with pytest.raises(ValueError, match="footnote"):
        read_g5_usd_per_aud(page(footnote="Rates are indicative."))


@pytest.mark.parametrize(
    "decoy",
    [
        f"<!--{FOOTNOTE}-->",
        f"<script>{FOOTNOTE}</script>",
        f"<span hidden>{FOOTNOTE}</span>",
        f'<span style="display: none">{FOOTNOTE}</span>',
    ],
)
def test_hidden_quote_cannot_override_the_displayed_footnote(decoy):
    html = page(c3="1.6000", footnote=f"{decoy} * Currency units per U.S. dollar.")
    with pytest.raises(ValueError, match="footnote"):
        read_g5_usd_per_aud(html)


def test_refuses_a_footnote_belonging_to_another_table():
    html = page(footnote=f"</p><table></table><p>{FOOTNOTE}")
    with pytest.raises(ValueError, match="footnote"):
        read_g5_usd_per_aud(html)


def test_reads_displayed_footnote_across_inline_markup():
    note = "<sup>*</sup>&nbsp;U.S. <em>dollars</em> per currency unit."
    assert read_g5_usd_per_aud(page(footnote=note)).rates["2026-11"] == 0.6


@pytest.mark.parametrize("label", ["", "YEN"])
def test_refuses_a_missing_or_contradictory_currency(label):
    with pytest.raises(ValueError, match="DOLLAR"):
        read_g5_usd_per_aud(page().replace("DOLLAR", label))


def test_refuses_a_page_without_the_aud_row():
    with pytest.raises(ValueError, match="AUSTRALIA"):
        read_g5_usd_per_aud(page(rows=ROW_BRL))


def test_refuses_a_page_that_is_not_the_g5_table():
    other = page().replace("G.5 Monthly", "H.10 Weekly")
    with pytest.raises(ValueError, match="G.5"):
        read_g5_usd_per_aud(other)


@pytest.mark.parametrize("bad", ["-0.6100", "0", "abc", "inf"])
def test_refuses_an_invalid_rate_cell(bad):
    with pytest.raises(ValueError, match="rate"):
        read_g5_usd_per_aud(page(c5=bad))


def test_refuses_a_month_header_it_cannot_read():
    bad = page().replace("September 2026", "Q3 2026")
    with pytest.raises(ValueError, match="month"):
        read_g5_usd_per_aud(bad)


def test_refuses_a_row_with_a_cell_count_unlike_the_header():
    short = ROW_AUD.format(c3="0.6", c4="0.6", c5="0.6", c6="0.6").replace(
        '<td headers="a6 a1 r1">        0.6</td>\n', ""
    )
    with pytest.raises(ValueError, match="cells"):
        read_g5_usd_per_aud(page(aud=short))
