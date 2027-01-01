"""Reader of the Board's H.10 historical Australian dollar page (#824).

The fixture copies the markup of
https://www.federalreserve.gov/releases/h10/hist/dat00_al.htm as observed on
2026-12-26 (release date, table head, unit line, the Date/Rate header, the
``D-MON-YY`` row headers and ``ND`` cells). The rates in it are invented; no
Board rate is committed.
"""

import pytest

from worldenergydata.fdas.analysis.fx_basis import FRB_H10_AUD_USD
from worldenergydata.fdas.analysis.h10_history import (
    H10_AUD_HISTORY_URL,
    read_h10_daily_usd_per_aud,
)

ROW = """<tr>
<th id="r1" headers="a1">{date} </th>
<td headers="a2 a1 r1">              {rate}                                                  </td>
</tr>"""

PAGE = """<html><body>
<div class="dates">Release Date: Monday, December 21, 2026     </div>
<h5 class="tablehead">{title}                                      </h5>
<span class="tableunit">{unit}                                   </span>
<div id="data-table-popout="" class="data-table">
<table class="pubtables" data-sticky-columns="1" title="{title}                                      ">
<thead>
<th scope=col>Date</th>
<th scope=col>Rate</th>
</thead>
{rows}
</table>
</div>
<div class="lastUpdate" id="lastUpdate">Last Update: December 21, 2026 </div>
</body></html>"""

TITLE = "Historical Rates for the Australian Dollar"
UNIT = "(Rates in U.S. dollars per Australian dollar)"
ROWS = [
    (" 3-JAN-00", "0.6000"),
    ("17-JAN-00", "ND"),
    ("31-DEC-09", "0.9000"),
    ("18-DEC-26", "0.6500"),
]


def page(rows=ROWS, title=TITLE, unit=UNIT):
    body = "\n".join(ROW.format(date=d, rate=r) for d, r in rows)
    return PAGE.format(rows=body, title=title, unit=unit)


def test_reads_daily_usd_per_aud_with_iso_dates():
    result = read_h10_daily_usd_per_aud(page())
    assert result.rates == {
        "2000-01-03": 0.6,
        "2009-12-31": 0.9,
        "2026-12-18": 0.65,
    }
    assert result.no_data_dates == ("2000-01-17",)
    assert result.release_date == "2026-12-21"
    assert result.quote == "U.S. dollars per Australian dollar"
    assert result.source_url == H10_AUD_HISTORY_URL


def test_quote_matches_the_recorded_h10_convention():
    assert FRB_H10_AUD_USD["matches_usd_per_unit"] is True
    assert H10_AUD_HISTORY_URL.startswith("https://www.federalreserve.gov/")


@pytest.mark.parametrize("end_tags", [("</tr>",), ("</td>", "</tr>")])
def test_implicit_row_ends_keep_rates_and_no_data_through_the_last_row(end_tags):
    html = page()
    for tag in end_tags:
        html = html.replace(tag, "")
    assert read_h10_daily_usd_per_aud(html) == read_h10_daily_usd_per_aud(page())


def test_implicit_row_end_rejects_a_missing_rate_cell():
    html = page().replace("</thead>", "</thead><tr><th>2-JAN-00</th>")
    with pytest.raises(ValueError, match="cells"):
        read_h10_daily_usd_per_aud(html)


@pytest.mark.parametrize("cut", ["0.6500", "</table>"])
def test_truncated_table_never_returns_partial_history(cut):
    with pytest.raises(ValueError, match="table"):
        read_h10_daily_usd_per_aud(page().split(cut)[0])


def test_refuses_a_page_of_another_currency():
    with pytest.raises(ValueError, match="Australian"):
        read_h10_daily_usd_per_aud(
            page(title="Historical Rates for the Canadian Dollar")
        )


def test_refuses_a_unit_line_that_is_not_usd_per_aud():
    with pytest.raises(ValueError, match="U.S. dollars per Australian dollar"):
        read_h10_daily_usd_per_aud(
            page(unit="(Rates in Australian dollars per U.S. dollar)")
        )


@pytest.mark.parametrize(
    "decoy",
    [
        f"<!--{UNIT}-->",
        f"<script>{UNIT}</script>",
        f'<span class="tableunit">{UNIT}</span>',
    ],
    ids=["comment", "script", "conflict"],
)
def test_refuses_an_inverted_quote_even_with_a_correct_unit_elsewhere(decoy):
    html = page(rows=[("3-JAN-00", "1.5000")], unit="(Rates in AUD per USD)")
    with pytest.raises(ValueError, match="unit"):
        read_h10_daily_usd_per_aud(html.replace("</h5>", "</h5>" + decoy))


def test_refuses_a_unit_belonging_to_another_table():
    html = page().replace("</span>", "</span><table></table>")
    with pytest.raises(ValueError, match="unit"):
        read_h10_daily_usd_per_aud(html)


def test_nested_hidden_span_cannot_override_the_visible_quote():
    hidden = (
        "<span hidden><span>Direct</span>"
        " (Rates in <b>U.S.</b> dollars per Australian dollar)</span>"
    )
    rows = [("26-FEB-21", "1.5000")]
    inverted = "(Rates in Australian dollars per U.S. dollar)"
    with pytest.raises(ValueError, match="unit"):
        read_h10_daily_usd_per_aud(page(rows=rows, unit=hidden + inverted))
    assert read_h10_daily_usd_per_aud(
        page(rows=rows, unit=hidden + UNIT)
    ) == read_h10_daily_usd_per_aud(page(rows=rows))


def test_only_visible_text_in_the_unit_span_counts():
    with pytest.raises(ValueError, match="unit"):
        read_h10_daily_usd_per_aud(page(unit=f"<script>{UNIT}</script>"))
    inline = UNIT.replace("U.S.", "<span>U.S.</span>")
    assert read_h10_daily_usd_per_aud(page(unit=inline)) == read_h10_daily_usd_per_aud(
        page()
    )


def test_refuses_dates_out_of_order_or_repeated():
    with pytest.raises(ValueError, match="order"):
        read_h10_daily_usd_per_aud(page(rows=[ROWS[2], ROWS[0]]))
    with pytest.raises(ValueError, match="order"):
        read_h10_daily_usd_per_aud(page(rows=[ROWS[0], ROWS[0]]))


@pytest.mark.parametrize("rate", ["-0.6", "0", "n/a", "0.6.1", ""])
def test_refuses_an_invalid_rate(rate):
    with pytest.raises(ValueError, match="Invalid rate"):
        read_h10_daily_usd_per_aud(page(rows=[(" 3-JAN-00", rate)]))


def test_refuses_an_unreadable_date():
    with pytest.raises(ValueError, match="date"):
        read_h10_daily_usd_per_aud(page(rows=[("2000-01-03", "0.6000")]))


def test_refuses_a_page_without_rows_or_table():
    with pytest.raises(ValueError, match="No rate rows"):
        read_h10_daily_usd_per_aud(page(rows=[]))
    with pytest.raises(ValueError, match="table"):
        read_h10_daily_usd_per_aud("<html><body>nothing</body></html>")
    with pytest.raises(ValueError, match="page text"):
        read_h10_daily_usd_per_aud(None)
