"""Two-way tables and size bands in the disclosure-control module.

Counts are synthetic and thresholds are caller choices. The feasibility
intervals are checked against a worked example of the Handbook on Statistical
Disclosure Control and against a full enumeration of every table that fits the
published totals.
"""

import json
import random
from itertools import product

import pytest

from worldenergydata.common.disclosure_control import (
    _interval_width,
    release_size_bands,
    release_table,
)


def fitting_rows(row, total):
    """Every way to fill the hidden cells of one row so that it has this total."""
    hidden = [j for j, n in enumerate(row) if n is None]
    left = total - sum(n for n in row if n is not None)
    if not hidden:
        return [tuple(row)] if left == 0 else []
    filled = []
    for values in product(range(left + 1), repeat=len(hidden) - 1):
        if sum(values) <= left:
            new = list(row)
            for j, value in zip(hidden, (*values, left - sum(values))):
                new[j] = value
            filled.append(tuple(new))
    return filled


def fitting_values(cells, row_totals, column_totals):
    """Every value each cell takes over all tables that fit the totals."""
    options = [fitting_rows(row, total) for row, total in zip(cells, row_totals)]
    last = set(options[-1])
    seen = {(i, j): set() for i, row in enumerate(cells) for j in range(len(row))}
    for first_rows in product(*options[:-1]):
        final = tuple(
            total - sum(column)
            for total, column in zip(column_totals, zip(*first_rows))
        )
        if final in last:
            for i, row in enumerate((*first_rows, final)):
                for j, value in enumerate(row):
                    seen[i, j].add(value)
    return seen


def test_interval_matches_the_handbook_example():
    """Handbook section 4.2.2, Example 3 (from Geurts, 1992).

    Hidden 2 x 2 block with row sums 7 and 3 and column sums 6 and 4. The
    handbook gives bounds of 3 and 6 for cell (1, 1), so a width of 3.
    """
    rows = [(5, 2), (1, 2)]
    hidden = {(0, 0), (0, 1), (1, 0), (1, 1)}
    assert _interval_width(rows, hidden, (0, 0), limit=100) == 6 - 3


def test_hides_a_rectangle_around_the_small_cell():
    result = release_table([[2, 20, 40], [10, 30, 50]], threshold=5)
    assert result["status"] == "released"
    assert result["cells"] == [[None, None, 40], [None, None, 50]]
    assert result["row_totals"] == [62, 90]
    assert result["column_totals"] == [12, 50, 90]
    assert result["total"] == 152


def test_table_without_small_cells_is_unchanged():
    result = release_table([[5, 6], [7, 8]], threshold=5)
    assert result["cells"] == [[5, 6], [7, 8]]
    assert (result["row_totals"], result["column_totals"]) == ([11, 15], [12, 14])
    assert result["total"] == 26


def test_result_does_not_say_which_hidden_cells_are_small():
    """Moving the small cell inside the hidden block changes nothing but totals."""
    cells = release_table([[2, 20, 40], [10, 30, 50]], threshold=5)["cells"]
    moved = release_table([[20, 2, 40], [30, 10, 50]], threshold=5)["cells"]
    assert cells == moved


@pytest.mark.parametrize("seed", range(40))
def test_random_tables_cannot_be_worked_out_from_the_totals(seed):
    """Full enumeration: a small cell has a range of at least the threshold."""
    generator = random.Random(seed)
    threshold = 3
    counts = [[generator.randint(0, 6) for _ in range(3)] for _ in range(3)]
    result = release_table(counts, threshold=threshold)
    totals = [sum(row) for row in counts] + [sum(c) for c in zip(*counts)]
    if result["status"] == "withheld":
        assert result["total"] is None
        assert {n for row in result["cells"] for n in row} == {None}
        assert (result["reason"] == "small_total") == (min(totals) < threshold)
        return
    possible = fitting_values(
        result["cells"], result["row_totals"], result["column_totals"]
    )
    for i, row in enumerate(counts):
        for j, count in enumerate(row):
            if count < threshold:
                assert result["cells"][i][j] is None
                values = possible[i, j]
                assert count in values
                assert max(values) - min(values) >= threshold
                assert max(values) >= threshold
            elif result["cells"][i][j] is not None:
                assert result["cells"][i][j] == count


def test_small_total_withholds_the_table():
    result = release_table([[1, 1], [50, 60]], threshold=5)
    assert (result["status"], result["reason"]) == ("withheld", "small_total")
    assert not any(char.isdigit() for char in json.dumps(result))


def test_single_row_with_a_small_cell_cannot_be_protected():
    result = release_table([[5, 60, 70]], threshold=5)
    assert result["status"] == "released"
    for counts in ([[4, 60, 70]], [[4], [60], [70]]):
        result = release_table(counts, threshold=5)
        assert result["status"] == "withheld"
        assert result["total"] is None


@pytest.mark.parametrize("counts", [None, 5, "12", [], [[]], [[1, 2], [3]], [1, 2]])
def test_table_shape_is_checked(counts):
    with pytest.raises(ValueError, match="rows of equal length"):
        release_table(counts, threshold=5)


@pytest.mark.parametrize("bad", [True, -1, 5.0, "5", None, float("nan")])
def test_table_counts_and_threshold_are_checked(bad):
    with pytest.raises(ValueError, match="nonnegative built-in integers"):
        release_table([[0, 9], [9, bad]], threshold=5)
    with pytest.raises(ValueError, match="threshold must be"):
        release_table([[9, 9], [9, 9]], threshold=bad)


POLICY = {"edges": [0, 10, 100], "min_members": 3, "max_share": 0.6}


def test_size_bands_hand_case():
    """1 + 2 + 3 = 6 with a largest share of 3/6; 40 of 60 is over 0.6."""
    values = {"a": 1, "b": 2, "c": 3, "d": 10, "e": 10, "f": 40, "g": 100, "h": 200}
    assert release_size_bands(values, **POLICY) == [
        {"band": "0 to <10", "members": 3, "total": 6.0},
        {"band": "10 to <100", "members": None, "total": None},  # one dominates
        {"band": "100 or more", "members": None, "total": None},  # two members
    ]


def test_empty_zero_and_small_bands_look_the_same():
    """All-zero members would be disclosed exactly, so they are withheld too."""
    withheld = {"members": None, "total": None}
    for values in ({}, {"a": 1}, {"a": 0, "b": 0, "c": 0}):
        bands = release_size_bands(values, **POLICY)
        assert [{k: b[k] for k in withheld} for b in bands] == [withheld] * 3


def test_band_edges_are_lower_limits():
    values = {"a": 10, "b": 10, "c": 13, "d": 9.5, "e": 9.5, "f": 9.5}
    bands = release_size_bands(values, **POLICY)
    assert [band["total"] for band in bands] == [28.5, 33.0, None]


@pytest.mark.parametrize(
    "edges, value",
    [
        ([10, 100], 10),  # 5 x 10 = 50, and no member is below 10
        ([0, 10, 20], 19),  # 5 x 19 = 95, and no whole number is above 19
        ([0, 9.5, 20], 10),  # the lowest whole number in the band
        ([0, 9.5, 20], 9.5),
        ([0, 1, 2], 1),  # a band that holds one whole number
        ([-5, 10], 0),  # values are never negative
        ([10], 10),  # a band without an upper limit
    ],
)
def test_band_at_its_limit_would_give_every_value_away(edges, value):
    policy = {"edges": edges, "min_members": 5, "max_share": 0.5}
    bands = release_size_bands(dict.fromkeys("abcde", value), **policy)
    assert all(band["members"] is None and band["total"] is None for band in bands)


def test_one_member_off_the_limit_is_released():
    policy = {"edges": [10, 20], "min_members": 5, "max_share": 0.5}
    values = {"a": 10, "b": 10, "c": 10, "d": 10, "e": 15}
    assert release_size_bands(values, **policy)[0]["total"] == 55.0


@pytest.mark.parametrize(
    "change, message",
    [
        ({"min_members": 1}, "min_members"),
        ({"min_members": True}, "min_members"),
        ({"max_share": 1}, "max_share"),
        ({"max_share": 0}, "max_share"),
        ({"edges": []}, "edges"),
        ({"edges": [0, 10, 10]}, "edges"),
        ({"edges": [5, 10]}, "first edge"),
    ],
)
def test_band_policy_is_checked(change, message):
    with pytest.raises(ValueError, match=message):
        release_size_bands({"a": 1}, **{**POLICY, **change})


@pytest.mark.parametrize("bad", [-1, None, "7", True, float("nan"), float("inf")])
def test_band_errors_never_show_a_name_or_value(bad):
    with pytest.raises(ValueError) as error:
        release_size_bands({"Secret Operator": bad}, **POLICY)
    assert "Secret" not in str(error.value)


def test_policies_have_no_defaults():
    with pytest.raises(TypeError):
        release_table([[5, 6], [7, 8]])
    with pytest.raises(TypeError):
        release_size_bands({"a": 1}, edges=[0])
