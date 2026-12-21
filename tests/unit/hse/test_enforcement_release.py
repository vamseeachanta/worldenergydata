"""Disclosure control of BSEE INC tables. All rows are synthetic."""

import json
from datetime import date

import pytest

from worldenergydata.hse.enforcement import annual_inc_table, operator_inc_bands


def row(year, action, count, operator="Operator 1"):
    return {
        "incident_date": date(year, 1, 1),
        "violation_type": action,
        "inc_count": count,
        "operator": operator,
    }


def test_year_by_action_table_hides_the_small_cell_and_its_complements():
    result = annual_inc_table(
        [
            row(2021, "warning", 40),
            row(2021, "comp_shutin", 20),
            row(2021, "fac_shutin", 2),
            row(2022, "warning", 50),
            row(2022, "comp_shutin", 30),
            row(2022, "fac_shutin", 10),
        ],
        threshold=5,
    )
    assert result["years"] == [2021, 2022]
    assert result["actions"] == ["comp_shutin", "fac_shutin", "warning"]
    table = result["table"]
    # Hiding comp_shutin costs 20 + 30; hiding warning would cost 40 + 50.
    assert table["cells"] == [[None, None, 40], [None, None, 50]]
    assert table["row_totals"] == [62, 90]
    assert table["column_totals"] == [50, 12, 90]
    assert table["total"] == 152


def test_missing_year_and_action_is_hidden_not_published_as_zero():
    result = annual_inc_table(
        [
            row(2021, "warning", 40),
            row(2021, "comp_shutin", 20),
            row(2022, "warning", 50),
            row(2022, "comp_shutin", 30),
            row(2022, "fac_shutin", 10),
        ],
        threshold=5,
    )
    assert result["table"]["cells"][0][1] is None
    with pytest.raises(ValueError, match="at least one"):
        annual_inc_table([], threshold=5)


def test_operator_bands_carry_no_names():
    rows = [row(2021, "warning", 12, f"Operator {n}") for n in range(5)]
    rows += [row(2022, "warning", 3, f"OPERATOR  {n}") for n in range(5)]
    rows.append(row(2021, "warning", 900, "Large Operator"))
    bands = operator_inc_bands(rows, edges=[0, 10, 100], min_members=5, max_share=0.5)
    assert bands == [
        {"band": "0 to <10", "members": None, "total": None},
        {"band": "10 to <100", "members": 5, "total": 75.0},
        {"band": "100 or more", "members": None, "total": None},
    ]
    assert "operator" not in json.dumps(bands).lower()


@pytest.mark.parametrize("name", ["", "Unknown", None])
def test_operator_bands_need_a_named_operator(name):
    with pytest.raises(ValueError, match="name its operator"):
        operator_inc_bands(
            [row(2021, "warning", 1, name)], edges=[0], min_members=5, max_share=0.5
        )
