"""Synthetic offshore totals, rankings and selectors."""

import numpy as np
import pandas as pd
import pytest

from worldenergydata.offshore_value_chain import company_financials as cf
from worldenergydata.offshore_value_chain import fpso_fleet, production


@pytest.mark.parametrize(
    "identity",
    [
        {"REGION": "US Gulf", "OPERATOR": ["A", "B"], "BASIS": "operated"},
        {"COMPANY": ["A", "B"], "SCOPE": "total_company", "BASIS": "company_share"},
    ],
)
def test_duplicate_production_keys(identity):
    rows = pd.DataFrame({**identity, "YEAR": 2025, "LIQUIDS_KBD": [100, 50]})
    assert production.total(rows, "LIQUIDS_KBD")[0] == 150
    with pytest.raises(ValueError, match="uplicate"):
        production.total(rows.iloc[[0, 0, 1]], "LIQUIDS_KBD")


@pytest.mark.parametrize("column", ["YEAR", "BASIS"])
def test_production_requires_comparison_labels(column):
    rows = pd.DataFrame({"YEAR": 2025, "BASIS": "operated", "LIQUIDS_KBD": [100, 50]})
    rows.loc[1, column] = None
    with pytest.raises(ValueError, match=column):
        production.total(rows, "LIQUIDS_KBD")


def test_unknown_company_scope():
    rows = pd.DataFrame(
        {
            "COMPANY": "A",
            "YEAR": 2025,
            "BASIS": "company_share",
            "SCOPE": pd.Series(["total_company", None], dtype="string"),
            "TOTAL_KBOED": [2000, 1500],
        }
    )
    with pytest.raises(ValueError):
        production.total(rows, "TOTAL_KBOED")


@pytest.mark.parametrize("flag", [True, np.bool_(True)])
def test_boolean_volume(flag):
    with pytest.raises(ValueError):
        production.add_volumes([(flag, "b/d"), (5, "b/d")])


def test_rank_selected_year_numerically(tmp_path):
    path = tmp_path / "financials.csv"
    path.write_text(
        "COMPANY,YEAR,BASIS,CURRENCY,REPORTED_SEGMENT,REVENUE_M\n"
        "A,2025,total_company,USD,Total,900\n"
        "B,2025,total_company,USD,Total,1200\n"
        "A,2024,total_company,USD,Total,unreported\n"
    )
    rows = cf.load_financials(path)
    ranked = cf.rank_companies(rows, "REVENUE_M", 2025)
    assert ranked["COMPANY"].tolist() == ["B", "A"]
    assert ranked["REVENUE_M"].tolist() == [1200, 900]
    with pytest.raises(ValueError):
        cf.rank_companies(rows, "REVENUE_M", 2024)


@pytest.mark.parametrize("column", ["BASIS", "CURRENCY", "BACKLOG_MEASURE"])
def test_ranking_requires_comparison_labels(column):
    rows = pd.DataFrame(
        {
            "COMPANY": ["A", "B"],
            "YEAR": 2025,
            "BASIS": "total_company",
            "CURRENCY": "USD",
            "BACKLOG_MEASURE": "orders",
            "REPORTED_SEGMENT": "Total",
            "BACKLOG_M": [900, 1200],
        }
    )
    rows.loc[0, column] = None
    with pytest.raises(ValueError, match=column):
        cf.rank_companies(rows, "BACKLOG_M", 2025)


@pytest.mark.parametrize("blank", ["", "  "])
def test_blank_fleet_selectors(blank):
    fleet = pd.DataFrame(
        {column: ["A", "A", "B"] for column in fpso_fleet.SELECTORS.values()}
    )
    selectors = dict.fromkeys(fpso_fleet.SELECTORS, blank)
    chosen = fpso_fleet.select_units(fleet, {**selectors, "UNITS_FLEET": "A"})
    assert chosen.index.tolist() == [0, 1]
    with pytest.raises(ValueError):
        fpso_fleet.select_units(fleet, selectors)


def test_company_total_requires_scope_before_adding_rows():
    rows = production.load_company_reported()
    rows = rows[(rows["COMPANY"] == "CNOOC") & (rows["YEAR"] == 2025)]
    whole = rows[rows["SCOPE"] == "total_company"]
    assert production.total(whole, "TOTAL_KBOED")[0] == round(777.3 * 1000 / 365, 1)
    projected = rows[["COMPANY", "YEAR", "BASIS", "TOTAL_KBOED"]]
    with pytest.raises(ValueError, match="SCOPE"):
        production.total(projected, "TOTAL_KBOED")


@pytest.mark.parametrize("basis", ["company_share", "equity"])
def test_company_basis_requires_complete_key(basis):
    rows = pd.DataFrame(
        {"BASIS": [basis], "YEAR": np.int32(2025), "TOTAL_KBOED": np.int32(10)}
    )
    with pytest.raises(ValueError, match="SCOPE"):
        production.total(rows, "TOTAL_KBOED")
    with pytest.raises(ValueError, match="COMPANY"):
        production.total(rows.assign(SCOPE="total_company"), "TOTAL_KBOED")


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        None,
        np.inf,
        np.timedelta64(1, "ns"),
        pd.Timedelta(days=1),
        np.datetime64("2025-01-01"),
        pd.Timestamp("2025-01-01"),
        1 + 2j,
        " ",
    ],
    ids=repr,
)
def test_company_key_and_volume_types(bad):
    rows = pd.DataFrame(
        {
            "COMPANY": ["A"],
            "BASIS": "company_share",
            "SCOPE": "total_company",
            "YEAR": np.int32(2025),
            "TOTAL_KBOED": np.int32(10),
        }
    )
    assert production.total(rows, "TOTAL_KBOED")[0] == 10
    for column in rows:
        with pytest.raises(ValueError, match=column):
            production.total(
                rows.assign(**{column: pd.Series([bad], dtype=object)}), "TOTAL_KBOED"
            )


def test_volume_pairs_require_real_values_and_unit_names():
    for bad in (
        np.ma.masked,
        None,
        np.timedelta64(1, "ns"),
        pd.Timestamp("2025-01-01"),
        1 + 2j,
        " ",
    ):
        with pytest.raises(ValueError):
            production.add_volumes([(1, bad)])
        with pytest.raises(ValueError):
            production.add_volumes([(bad, "b/d")])
    large = np.int32(2**30)
    assert production.add_volumes([(large, "b/d")] * 2) == (2**31, "b/d")
