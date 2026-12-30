"""Parsers and comparison for the Commission's published production figures."""

from __future__ import annotations

import zipfile

import pytest

from worldenergydata.texas_rrc.local_snapshot import SnapshotFormatError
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
            "DISTRICT_NO}FIELD_NO}CYCLE_YEAR}CYCLE_MONTH}CYCLE_YEAR_MONTH}FIELD_NAME}FIELD_OIL_PROD_VOL}"
            "FIELD_GAS_PROD_VOL}FIELD_COND_PROD_VOL}FIELD_CSGD_PROD_VOL\n"
            "08}85280300}2026}01}202601}SPRABERRY (TREND AREA)}56195894}168560}1416}197576611\n",
        )
        zf.writestr(
            "OG_DISTRICT_CYCLE_DATA_TABLE.dsv",
            "DISTRICT_NO}CYCLE_YEAR}CYCLE_MONTH}CYCLE_YEAR_MONTH}DIST_OIL_PROD_VOL}DIST_GAS_PROD_VOL}"
            "DIST_COND_PROD_VOL}DIST_CSGD_PROD_VOL\n"
            "08}2026}01}202601}100}1000}10}200\n"
            "09}2026}01}202601}50}0}5}100\n",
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


# --- second-reader round 2 -------------------------------------------------


def test_a_month_missing_locally_has_no_difference(tmp_path):
    """Point 2: February has no local row; it is unknown, not 0 BBL (-100 %)."""
    rows = compare_fields(_archive(tmp_path), [parse_ewa_field_monthly(EWA_PAGE)])
    february = next(r for r in rows if r["month"] == "202602")
    assert february["oil_bbl"] == {
        "local": None,
        "published": 55852544,
        "difference": None,
        "difference_pct": None,
    }


def test_a_blank_district_volume_leaves_the_state_total_unknown(tmp_path):
    """Point 2: blank oil + 10 BBL condensate is not a 10 BBL state total."""
    path = tmp_path / "PDQ_DSV.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(
            "OG_DISTRICT_CYCLE_DATA_TABLE.dsv",
            "DISTRICT_NO}CYCLE_YEAR}CYCLE_MONTH}CYCLE_YEAR_MONTH}DIST_OIL_PROD_VOL}DIST_GAS_PROD_VOL}"
            "DIST_COND_PROD_VOL}DIST_CSGD_PROD_VOL\n"
            "08}2026}01}202601}}1000}10}200\n"
            "09}2026}01}202601}50}0}5}100\n",
        )
    published = {"oil_bbl": {"202601": 165}, "gas_mcf": {"202601": 1300}}
    row = compare_statewide(path, published, ["202601"])[0]
    assert row["oil_bbl"]["local"] is None
    assert row["oil_bbl"]["difference"] is None
    assert row["gas_mcf"]["local"] == 1300


def test_an_empty_cell_keeps_every_value_in_its_own_year():
    """Point 6: an empty January 2025 cell must not take January 2026's value."""
    page = MONTHLY_PAGE.replace("<td>172,777,515</td>", "<td></td>")
    totals = parse_statewide_monthly(page)
    assert "202501" not in totals["oil_bbl"]
    assert totals["oil_bbl"]["202601"] == 170_899_987
    assert totals["oil_bbl"]["202502"] == 158_276_274


def test_live_page_layout_one_row_per_month():
    """The live page (2026-12-29) heads each table with the years in cells."""
    page = (
        "<table><tr><td colspan='8'><strong>TOTAL OIL PRODUCTION (Barrels; "
        "includes Crude Oil and Condensate)</strong></td></tr>"
        "<tr><td><strong>MONTH</strong></td><td><strong>2025</strong></td>"
        "<td><strong>2026</strong></td></tr>"
        "<tr><td>JANUARY</td><td align='right'>172,777,515</td>"
        "<td align='right'>170,899,987</td></tr>"
        "<tr><td>OCTOBER</td><td align='right'>180,000,001</td><td></td></tr>"
        "<tr><td>ANNUAL TOTAL</td><td>1</td><td>2</td></tr>"
        "<tr><td colspan='8'><strong>TOTAL NATURAL GAS PRODUCTION (MCF, includes "
        "Gas Well Gas and Casinghead Gas)</strong></td></tr>"
        "<tr><td>MONTH</td><td>2026</td></tr>"
        "<tr><td>JANUARY</td><td>1,152,113,361</td></tr>"
        "<tr><td>ANNUAL TOTAL</td><td>1</td></tr></table>"
    )
    totals = parse_statewide_monthly(page)
    assert totals["oil_bbl"] == {
        "202501": 172_777_515,
        "202601": 170_899_987,
        "202510": 180_000_001,
    }
    assert totals["gas_mcf"] == {"202601": 1_152_113_361}


@pytest.mark.parametrize("cell", ["NaN", "1.5", "abc", "-5"])
def test_a_malformed_published_cell_is_refused(cell):
    page = MONTHLY_PAGE.replace("<td>172,777,515</td>", f"<td>{cell}</td>")
    with pytest.raises(ValueError):
        parse_statewide_monthly(page)


@pytest.mark.parametrize("page", [None, b"<html/>", 1, float("nan")])
def test_monthly_page_must_be_text(page):
    with pytest.raises(TypeError):
        parse_statewide_monthly(page)


def test_a_page_without_the_tables_is_refused():
    with pytest.raises(ValueError, match="no oil_bbl"):
        parse_statewide_monthly("<html><table></table></html>")


@pytest.mark.parametrize(
    ("start", "end", "error"),
    [
        ("202600", "202601", ValueError),
        ("202601", "202613", ValueError),
        (202601, "202602", TypeError),
        ("202601", None, TypeError),
        ("2026-01", "202602", ValueError),
    ],
)
def test_month_windows_refuse_bad_months(start, end, error):
    with pytest.raises(error):
        month_windows(start, end)


# --- second-reader round 6 -------------------------------------------------
# PDQ manual PDF pp. 11-12: CYCLE_YEAR_MONTH is nullable, CYCLE_YEAR and
# CYCLE_MONTH are required. A blank combined month is derived, not dropped.
R6_FIELD_HEADER = (
    "DISTRICT_NO}FIELD_NO}CYCLE_YEAR}CYCLE_MONTH}CYCLE_YEAR_MONTH}DISTRICT_NAME}"
    "FIELD_NAME}FIELD_OIL_PROD_VOL}FIELD_GAS_PROD_VOL}FIELD_COND_PROD_VOL}"
    "FIELD_CSGD_PROD_VOL"
)
R6_DISTRICT_HEADER = (
    "DISTRICT_NO}CYCLE_YEAR}CYCLE_MONTH}CYCLE_YEAR_MONTH}DIST_OIL_PROD_VOL}"
    "DIST_GAS_PROD_VOL}DIST_COND_PROD_VOL}DIST_CSGD_PROD_VOL"
)


def _blank_month_archive(tmp_path, second_month=""):
    path = tmp_path / "PDQ_DSV.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(
            "OG_FIELD_CYCLE_DATA_TABLE.dsv",
            R6_FIELD_HEADER + "\n"
            "10}85280300}2026}01}202601}08}SPRABERRY}100}1000}10}200\n"
            f"09}}85280300}}2026}}01}}{second_month}}}7C}}SPRABERRY}}50}}0}}5}}100\n",
        )
        zf.writestr(
            "OG_DISTRICT_CYCLE_DATA_TABLE.dsv",
            R6_DISTRICT_HEADER + "\n"
            "08}2026}01}202601}100}1000}10}200\n"
            f"09}}2026}}01}}{second_month}}}50}}0}}5}}100\n",
        )
    return path


def test_a_blank_combined_month_is_derived_from_year_and_month(tmp_path):
    path = _blank_month_archive(tmp_path)
    page = {
        "field_no": "85280300",
        "field_name": "SPRABERRY",
        "months": {
            "202601": {
                "oil_bbl": 150,
                "casinghead_mcf": 300,
                "gas_well_gas_mcf": 1000,
                "condensate_bbl": 15,
            }
        },
    }
    (row,) = compare_fields(path, [page])
    # 100 + 50 = 150 BBL oil; 200 + 100 = 300 MCF casinghead gas.
    assert row["oil_bbl"]["local"] == 150
    assert row["oil_bbl"]["difference"] == 0
    assert row["casinghead_mcf"]["local"] == 300
    published = {"oil_bbl": {"202601": 165}, "gas_mcf": {"202601": 1300}}
    (state,) = compare_statewide(path, published, ["202601"])
    # Oil and condensate: 100 + 10 + 50 + 5 = 165 BBL.
    # Gas-well and casinghead gas: 1000 + 200 + 0 + 100 = 1300 MCF.
    assert state["oil_bbl"]["local"] == 165
    assert state["gas_mcf"]["local"] == 1300


@pytest.mark.parametrize("second_month", ["202602", "202501", "2026-01", "x"])
def test_a_contradictory_combined_month_is_refused(tmp_path, second_month):
    path = _blank_month_archive(tmp_path, second_month)
    published = {"oil_bbl": {"202601": 165}, "gas_mcf": {"202601": 1300}}
    with pytest.raises(SnapshotFormatError, match="CYCLE_YEAR_MONTH"):
        compare_statewide(path, published, ["202601"])
    with pytest.raises(SnapshotFormatError, match="CYCLE_YEAR_MONTH"):
        compare_fields(
            path, [{"field_no": "85280300", "field_name": "S", "months": {}}]
        )
