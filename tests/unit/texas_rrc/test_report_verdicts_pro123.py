"""PRO-123: the field-atlas index must not hide fields without data."""

from __future__ import annotations

import re

import pandas as pd

from worldenergydata.texas_rrc.reports.html import render_field_html, render_index_html

from .test_field_atlas_report_html import _page


def _metric(html: str, label: str) -> str:
    match = re.search(
        rf'<div class="label">{re.escape(label)}</div><div class="value">(.*?)</div>',
        html,
    )
    assert match, label
    return match.group(1)


def _two_field_index() -> str:
    page = _page()
    missing = dict(page.summary)
    missing.update(
        cumulative_boe=float("nan"),
        active_well_count=None,
        district=None,
        production_maturity_class=None,
    )
    return render_index_html(pd.DataFrame([page.summary, missing]), (page,))


def test_index_cumulative_boe_states_fields_left_out_of_total() -> None:
    # Main printed "2,025" as if the total covered both fields. Since PRO-116 a
    # partial sum is not shown; the metric says how many fields lack BOE.
    value = _metric(_two_field_index(), "Cumulative BOE")
    assert value == "Not available (1 of 2 fields without data)"


def test_index_active_fields_counts_unknown_well_status() -> None:
    # Main counted the field without an active-well count as inactive: "1".
    value = _metric(_two_field_index(), "Active Fields")
    assert value == "1 (1 field without an active-well count)"


def test_index_table_missing_cells_read_not_available_not_blank() -> None:
    html = _two_field_index()
    rows = re.findall(r"<tr><td><a .*?</tr>", html)
    assert len(rows) == 2
    # Main rendered the missing district and maturity class as empty cells.
    assert "<td></td>" not in rows[1]
    assert rows[1].count("Not available") == 3


def test_index_total_all_missing_is_not_zero() -> None:
    page = _page()
    row = dict(page.summary, cumulative_boe=None)
    html = render_index_html(pd.DataFrame([row]), (page,))
    assert _metric(html, "Cumulative BOE") == "Not available"


def test_field_subtitle_missing_class_is_not_blank() -> None:
    page = _page()
    page.summary["production_maturity_class"] = None
    html = render_field_html(page)
    subtitle = re.search(r"<header class=\"hero\"><h1>.*?</h1><p>(.*?)</p>", html)
    assert subtitle and subtitle.group(1).endswith("&bull; Not available")
