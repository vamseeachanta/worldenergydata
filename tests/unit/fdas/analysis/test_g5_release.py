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


# After-merge read of #2806: cells, country label and release date are read
# from the displayed text only.


def test_hidden_star_in_the_country_cell_is_refused():
    # Displayed row is "AUSTRALIA" (unstarred, AUD per USD): never 1.6 USD/AUD.
    html = page(c3="1.6000").replace("*AUSTRALIA", "<span hidden>*</span>AUSTRALIA")
    with pytest.raises(ValueError, match="hidden|asterisk"):
        read_g5_usd_per_aud(html)


@pytest.mark.parametrize(
    "cell",
    [
        "<span hidden>1</span>0.6000",
        '<span style="display:none">1</span>0.6000',
        "<script>1</script>0.6000",
        "<td hidden>1.6000</td><td>0.6000",
    ],
)
def test_hidden_text_in_a_rate_cell_is_refused(cell):
    # Before the fix "<span hidden>1</span>0.6000" read as 10.6 USD/AUD, and
    # 10 AUD/GJ became 106 USD/GJ instead of 10 x 0.6 = 6 USD/GJ.
    with pytest.raises(ValueError, match="hidden"):
        read_g5_usd_per_aud(page(c3=cell))


def test_hidden_text_in_a_header_cell_is_refused():
    html = page().replace(
        "November 2026", "<span hidden>October 2026</span>November 2026"
    )
    with pytest.raises(ValueError, match="hidden"):
        read_g5_usd_per_aud(html)


def test_a_comment_in_a_rate_cell_is_not_rate_text():
    # A comment is not displayed and not data: the cell reads 0.6000.
    rates = read_g5_usd_per_aud(page(c3="<!--1-->0.6000")).rates
    assert rates["2026-11"] == 0.6


def test_a_hidden_row_is_not_a_second_aud_row():
    decoy = ROW_AUD.format(c3="9", c4="9", c5="9", c6="9").replace(
        "<tr>", "<tr hidden>"
    )
    rows = (
        ROW_BRL
        + "\n"
        + decoy
        + "\n"
        + ROW_AUD.format(c3="0.6000", c4="0.6100", c5="0.6200", c6="0.6300")
    )
    assert read_g5_usd_per_aud(page(rows=rows)).rates["2026-11"] == 0.6


def test_hidden_content_in_another_row_does_not_block_the_aud_row():
    rows = (
        ROW_BRL.replace("5.0000", "<span hidden>9</span>5.0000")
        + "\n"
        + ROW_AUD.format(c3="0.6000", c4="0.6100", c5="0.6200", c6="0.6300")
    )
    assert read_g5_usd_per_aud(page(rows=rows)).rates["2026-11"] == 0.6


@pytest.mark.parametrize(
    "label",
    [
        "*NEW ZEALAND (EXCLUDING AUSTRALIA)",
        "*AUSTRALIA (EXCL. TERRITORIES)",
        "*AUSTRALIAN",
    ],
)
def test_only_the_complete_australia_label_is_the_aud_row(label):
    html = page().replace("*AUSTRALIA", label)
    with pytest.raises(ValueError, match="one AUSTRALIA row, found 0"):
        read_g5_usd_per_aud(html)


@pytest.mark.parametrize("label", ["* AUSTRALIA", "*australia", "*AUSTRALIA\u00a0"])
def test_the_australia_label_is_normalized(label):
    html = page().replace("*AUSTRALIA", label)
    assert read_g5_usd_per_aud(html).rates["2026-11"] == 0.6


def test_a_double_star_row_is_not_the_usd_per_unit_row():
    # Footnote: "*" is USD per unit, "**" is units per USD. A "**AUSTRALIA"
    # row at 1.6000 is AUD per USD and must not be read as 1.6 USD/AUD.
    note = "* U.S. dollars per currency unit. ** Currency units per U.S. dollar."
    html = page(c3="1.6000", footnote=note).replace("*AUSTRALIA", "**AUSTRALIA")
    with pytest.raises(ValueError, match="marker"):
        read_g5_usd_per_aud(html)


def test_a_two_marker_footnote_still_reads_the_star_row():
    note = "* U.S. dollars per currency unit. ** Currency units per U.S. dollar."
    assert read_g5_usd_per_aud(page(footnote=note)).rates["2026-11"] == 0.6


def test_a_footnote_defining_the_star_twice_is_refused():
    note = "* U.S. dollars per currency unit. * Currency units per U.S. dollar."
    with pytest.raises(ValueError, match="footnote"):
        read_g5_usd_per_aud(page(footnote=note))


@pytest.mark.parametrize(
    "decoy",
    [
        "<!--Release Date: January 1, 2020-->",
        "<script>var s = 'Release Date: January 1, 2020';</script>",
        "<span hidden>Release Date: January 1, 2020</span>",
        "<title>Release Date: January 1, 2020</title>",
    ],
)
def test_hidden_release_date_does_not_override_the_displayed_one(decoy):
    assert read_g5_usd_per_aud(decoy + page()).release_date == "2026-12-08"


def test_release_date_is_read_across_inline_markup():
    html = page().replace("December 8, 2026", "<time>December 8, 2026</time>")
    assert read_g5_usd_per_aud(html).release_date == "2026-12-08"


def test_two_different_displayed_release_dates_are_refused():
    html = page().replace(
        "<h5", '<div class="dates">Release Date: January 1, 2020</div><h5', 1
    )
    with pytest.raises(ValueError, match="release date"):
        read_g5_usd_per_aud(html)


@pytest.mark.parametrize(
    "bad",
    [
        None,
        True,
        float("nan"),
        0,
        1.5,
        1 + 2j,
        b"<html></html>",
        "datetime",
        "timedelta",
        "np_bool",
        "np_int",
        "np_timedelta",
        "np_datetime",
        "masked",
        "np_nan",
    ],
)
def test_input_domain_is_page_text_only(bad):
    import datetime as dt

    import numpy as np

    values = {
        "datetime": dt.datetime(2026, 12, 8),
        "timedelta": dt.timedelta(days=1),
        "np_bool": np.bool_(True),
        "np_int": np.int64(1),
        "np_timedelta": np.timedelta64(1, "D"),
        "np_datetime": np.datetime64("2026-12-08"),
        "masked": np.ma.masked,
        "np_nan": np.float64("nan"),
    }
    value = values.get(bad, bad) if isinstance(bad, str) else bad
    with pytest.raises(ValueError, match="page text"):
        read_g5_usd_per_aud(value)


@pytest.mark.parametrize("bad", ["", "   ", "nan", "<html><p>G.5</p>", "<table title="])
def test_malformed_text_is_refused(bad):
    with pytest.raises(ValueError):
        read_g5_usd_per_aud(bad)


def test_a_month_column_missing_from_the_whole_table_is_not_invented():
    html = page().replace('<th id="a6">      November 2025</th>\n', "")
    html = html.replace('<td headers="a6 a1 r1">        5.3000</td>\n', "")
    html = html.replace('<td headers="a6 a1 r1">        0.6300</td>\n', "")
    assert read_g5_usd_per_aud(html).rates == {
        "2026-11": 0.6,
        "2026-10": 0.61,
        "2026-09": 0.62,
    }


def test_a_currency_column_missing_from_the_whole_table_is_refused():
    html = page().replace('<th id="a2">CURRENCY</th>\n', "")
    html = html.replace('<td headers="a2 a1 r1">REAL     </td>\n', "")
    html = html.replace('<td headers="a2 a1 r1">DOLLAR   </td>\n', "")
    with pytest.raises(ValueError):
        read_g5_usd_per_aud(html)
