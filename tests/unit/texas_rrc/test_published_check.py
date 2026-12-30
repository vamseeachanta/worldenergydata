"""Parsers and comparison for the Commission's published production figures."""

from __future__ import annotations

import zipfile

import pytest

from worldenergydata.texas_rrc.published_check import (
    compare_fields,
    compare_statewide,
    month_windows,
    parse_ewa_field_monthly,
    parse_statewide_monthly,
)

# Shape of the EWA field result page (values from the 2026-12-29 query).
EWA_PAGE = """
<html><body>
<td>Field Name: SPRABERRY (TREND AREA) , Field No.: 85280300</td>
<td>4 results Page: 1 of 1</td>
<table><tr><th>Date</th><th>Oil (BBL)</th><th>Casinghead (MCF)</th>
<th>GW Gas (MCF)</th><th>Condensate (BBL)</th></tr>
<tr><td>Jan 2026</td><td>58751166</td><td>200723905</td><td>168560</td><td>1395</td></tr>
<tr><td>Feb 2026</td><td>55852544</td><td>190269892</td><td>148299</td><td>1042</td></tr>
<tr><td>Total</td><td>114603710</td><td>390993797</td><td>316859</td><td>2437</td></tr>
</table></body></html>
"""

MONTHLY_PAGE = """
<h2>TOTAL OIL PRODUCTION (Barrels; includes Crude Oil and Condensate)</h2>
<table><tr><th>MONTH</th><th>2025</th><th>2026</th></tr>
<tr><td>JANUARY</td><td>172,777,515</td><td>170,899,987</td></tr>
<tr><td>FEBRUARY</td><td>158,276,274</td><td>* 159,686,917</td></tr>
<tr><td>ANNUAL TOTAL</td><td>1</td><td>2</td></tr></table>
<h2>TOTAL NATURAL GAS PRODUCTION (MCF, includes Gas Well Gas and Casinghead Gas)</h2>
<table><tr><th>MONTH</th><th>2025</th><th>2026</th></tr>
<tr><td>JANUARY</td><td>1,112,868,466</td><td>1,152,113,361</td></tr>
<tr><td>ANNUAL TOTAL</td><td>1</td><td>2</td></tr></table>
"""


def _archive(tmp_path):
    path = tmp_path / "PDQ_DSV.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(
            "OG_FIELD_CYCLE_DATA_TABLE.dsv",
            "DISTRICT_NO}FIELD_NO}CYCLE_YEAR_MONTH}FIELD_NAME}FIELD_OIL_PROD_VOL}"
            "FIELD_GAS_PROD_VOL}FIELD_COND_PROD_VOL}FIELD_CSGD_PROD_VOL\n"
            "08}85280300}202601}SPRABERRY (TREND AREA)}56195894}168560}1416}197576611\n",
        )
        zf.writestr(
            "OG_DISTRICT_CYCLE_DATA_TABLE.dsv",
            "DISTRICT_NO}CYCLE_YEAR_MONTH}DIST_OIL_PROD_VOL}DIST_GAS_PROD_VOL}"
            "DIST_COND_PROD_VOL}DIST_CSGD_PROD_VOL\n"
            "08}202601}100}1000}10}200\n"
            "09}202601}50}0}5}100\n",
        )
    return path


def test_ewa_page_is_read_by_month():
    page = parse_ewa_field_monthly(EWA_PAGE)
    assert page["field_no"] == "85280300"
    assert page["field_name"] == "SPRABERRY (TREND AREA)"
    assert page["months"]["202601"] == {
        "oil_bbl": 58751166,
        "casinghead_mcf": 200723905,
        "gas_well_gas_mcf": 168560,
        "condensate_bbl": 1395,
    }
    assert set(page["months"]) == {"202601", "202602"}


def test_a_partial_ewa_page_is_refused():
    paged = EWA_PAGE.replace("4 results", "1 - 10 of 28 results")
    with pytest.raises(ValueError, match="of 28"):
        parse_ewa_field_monthly(paged)


def test_month_windows_fit_one_page():
    assert month_windows("202401", "202604") == [
        ("202401", "202410"),
        ("202411", "202508"),
        ("202509", "202604"),
    ]
    assert month_windows("202601", "202601") == [("202601", "202601")]


def test_monthly_page_drops_the_star_and_keeps_the_value():
    totals = parse_statewide_monthly(MONTHLY_PAGE)
    assert totals["oil_bbl"]["202601"] == 170_899_987
    assert totals["oil_bbl"]["202502"] == 158_276_274
    assert totals["oil_bbl"]["202602"] == 159_686_917
    assert totals["gas_mcf"]["202601"] == 1_152_113_361


def test_field_comparison_gives_both_numbers(tmp_path):
    rows = compare_fields(_archive(tmp_path), [parse_ewa_field_monthly(EWA_PAGE)])
    january = next(r for r in rows if r["month"] == "202601")
    assert january["oil_bbl"] == {
        "local": 56195894,
        "published": 58751166,
        "difference": -2555272,
        "difference_pct": -4.35,
    }
    assert january["gas_well_gas_mcf"]["difference"] == 0
    february = next(r for r in rows if r["month"] == "202602")
    assert february["in_local_snapshot"] is False


def test_statewide_sums_oil_with_condensate_and_both_gases(tmp_path):
    published = {"oil_bbl": {"202601": 165}, "gas_mcf": {"202601": 1300}}
    rows = compare_statewide(_archive(tmp_path), published, ["202601"])
    assert rows[0]["oil_bbl"]["local"] == 165
    assert rows[0]["gas_mcf"]["local"] == 1300
    assert rows[0]["gas_mcf"]["difference"] == 0
