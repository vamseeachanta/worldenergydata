"""Disclosure control for small count tables and operator-level quantities.

* ``release_counts``: one list of counts and its total.
* ``release_table``: a two-way count table with row, column and grand totals.
* ``release_size_bands``: named values, published only as size bands.

Every threshold is the caller's policy; none has a default. The sections below
give the method of each function and what it does not protect against.

``release_counts``
------------------
Method reference: Handbook on Statistical Disclosure Control, Chapter 5,
"Frequency tables", section 5.3, "Methods" (post-tabular cell suppression):
https://sdctools.github.io/HandbookSDC/05-frequency-tables.html#sec-Methods_freq
The handbook describes primary suppression of unsafe cells and secondary
(complementary) suppression of additional cells to prevent reconstruction
by subtraction from published marginal totals.

Local policy and scope: repository issue #1703 requires primary suppression
below an explicit caller threshold, with complementary suppression so that
the released total cannot reveal a hidden count. Whole-table withholding is
the local conservative variant, not a selection algorithm from the reference:
it withholds EVERY count and the total if any count falls below that threshold.
Consequently, this table publishes neither a total nor other counts from which
to subtract and reconstruct a suppressed value. Counts below the threshold have reason
``primary``; the other counts and withheld total have reason ``complementary``.
When no count is below the threshold, every count and the exact sum are released.

The caller supplies a positive built-in integer threshold; there is no default
or regulatory recommendation. Counts must be nonnegative built-in integers.
Booleans, floats (including integral or nonfinite floats), numeric strings and
other types are rejected without coercion. The zero boundary follows the
nonnegative-count requirement in #1703. Empty input releases an empty table
and the empty sum, zero, after validating the threshold.

Synthetic caller-policy examples (not recommended thresholds): at threshold 5,
counts [4, 5, 6] with hand sum 4 + 5 + 6 = 15 are all withheld. Counts [5, 6]
are released with the independently hand-summed total 5 + 6 = 11. Threshold 1
withholds [0, 1, 2], including its hand sum 0 + 1 + 2 = 3.

Only releasable counts, suppression reasons and the releasable total appear in
the result; no original hidden values or hidden aggregate are retained in it.
Validation messages do not interpolate inputs. Reasons do reveal which cells
are below the threshold. This policy makes no claim about auxiliary releases,
linked tables, repeated queries, differences between releases, or complete
disclosure protection.

``release_table``
-----------------
Method reference: the same handbook (second edition), section 4.2.2,
"Secondary tabular data protection methods". From the published totals an
outsider can work out a lower and an upper bound for each hidden cell, the
"feasibility interval":
https://sdctools.github.io/HandbookSDC/04-magnitude-tabular-data.html

Cells below the threshold are hidden, then further cells are hidden until the
feasibility interval of every cell below the threshold is at least ``threshold``
wide. Counts are not negative, so the upper bound then reaches the threshold and
the totals do not show that the cell is small. This width is the local policy.
The extra cells are chosen to hide the smallest counts first; the choice is not
guaranteed to be the smallest possible. The published table does not say which
hidden cells are the small ones.

The whole table is withheld, totals included, when a total is itself below the
threshold (merge categories and try again) or when no pattern protects it.

Not covered: a reader who already knows some of the hidden counts, a second
table that shares cells or totals with this one, and tables of three or more
dimensions.

``release_size_bands``
----------------------
Method reference: the same chapter, Table 4.2, "Sensitivity rules": the minimum
frequency rule and the (n, k) dominance rule, here with n = 1. A band is
published as its number of members and their total only when it has at least
``min_members`` members and its largest member holds at most ``max_share`` of the
total. Names are used for nothing but the input check and are never returned.
A band is also withheld when all its members sit at its lowest value, or at its
highest whole number: the total would then give every member's value exactly.
This last rule is local, not from the handbook.

Not covered: a member of a band who subtracts its own value, and bands of the
same names published again for another period or another set of edges.
"""

from collections import deque
from collections.abc import Mapping, Sequence
from itertools import pairwise
from math import ceil, fsum, isfinite
from numbers import Real
from typing import Literal, TypedDict


class ReleasedCell(TypedDict):
    """A published count or a reason for withholding it."""

    count: int | None
    reason: Literal["primary", "complementary"] | None


class CountTableRelease(TypedDict):
    """Plain serializable data containing no withheld count or total."""

    cells: list[ReleasedCell]
    total: int | None
    total_reason: Literal["complementary"] | None


def release_counts(counts: Sequence[int], *, threshold: int) -> CountTableRelease:
    """Apply the explicit caller policy without modifying the input sequence.

    Cell positions correspond to input positions. Lists, tuples and other
    sequences of built-in integers are accepted; text, mappings and unordered
    collections are rejected. Invalid thresholds, shapes or counts raise
    ``ValueError`` with a fixed message that contains no input values.
    """
    if type(threshold) is not int or threshold <= 0:
        raise ValueError("threshold must be a positive built-in integer")
    if not isinstance(counts, Sequence) or isinstance(counts, (str, bytes, bytearray)):
        raise ValueError("counts must be a sequence of nonnegative built-in integers")

    # Snapshot once, then validate every cell before deciding whether to release.
    values = tuple(counts)
    if any(type(count) is not int or count < 0 for count in values):
        raise ValueError("counts must contain only nonnegative built-in integers")

    if any(count < threshold for count in values):
        return {
            "cells": [
                {
                    "count": None,
                    "reason": "primary" if count < threshold else "complementary",
                }
                for count in values
            ],
            "total": None,
            "total_reason": "complementary",
        }

    return {
        "cells": [{"count": count, "reason": None} for count in values],
        "total": sum(values),
        "total_reason": None,
    }


class TableRelease(TypedDict):
    """A published two-way table; ``None`` marks every hidden count."""

    status: Literal["released", "withheld"]
    reason: Literal["small_total", "cannot_be_protected"] | None
    cells: list[list[int | None]]
    row_totals: list[int | None]
    column_totals: list[int | None]
    total: int | None


def release_table(counts: Sequence[Sequence[int]], *, threshold: int) -> TableRelease:
    """Publish a two-way table of counts with its totals, hiding small cells.

    ``counts`` is a list of rows of equal length. The method and its limits are
    in the module text. Invalid input raises ``ValueError`` with a fixed message
    that contains no input values.
    """
    if type(threshold) is not int or threshold <= 0:
        raise ValueError("threshold must be a positive built-in integer")
    rows = _table_rows(counts)
    row_totals = [sum(row) for row in rows]
    column_totals = [sum(column) for column in zip(*rows)]
    if any(total < threshold for total in (*row_totals, *column_totals)):
        return _withheld_table(rows, "small_total")

    small = {
        (i, j)
        for i, row in enumerate(rows)
        for j, count in enumerate(row)
        if count < threshold
    }
    hidden = set(small)
    for cell in sorted(small):
        while _interval_width(rows, hidden, cell, threshold) < threshold:
            added = _cheapest_rectangle(rows, hidden, cell, threshold)
            if not added:
                return _withheld_table(rows, "cannot_be_protected")
            hidden |= added
    return {
        "status": "released",
        "reason": None,
        "cells": [
            [None if (i, j) in hidden else count for j, count in enumerate(row)]
            for i, row in enumerate(rows)
        ],
        "row_totals": list(row_totals),
        "column_totals": list(column_totals),
        "total": sum(row_totals),
    }


def _table_rows(counts: Sequence[Sequence[int]]) -> list[tuple[int, ...]]:
    text = (str, bytes, bytearray)
    if not isinstance(counts, Sequence) or isinstance(counts, text) or not counts:
        raise ValueError("counts must be a sequence of rows of equal length")
    if any(not isinstance(row, Sequence) or isinstance(row, text) for row in counts):
        raise ValueError("counts must be a sequence of rows of equal length")
    rows = [tuple(row) for row in counts]
    if not rows[0] or any(len(row) != len(rows[0]) for row in rows):
        raise ValueError("counts must be a sequence of rows of equal length")
    if any(type(count) is not int or count < 0 for row in rows for count in row):
        raise ValueError("counts must contain only nonnegative built-in integers")
    return rows


def _withheld_table(
    rows: list[tuple[int, ...]], reason: Literal["small_total", "cannot_be_protected"]
) -> TableRelease:
    return {
        "status": "withheld",
        "reason": reason,
        "cells": [[None] * len(row) for row in rows],
        "row_totals": [None] * len(rows),
        "column_totals": [None] * len(rows[0]),
        "total": None,
    }


def _interval_width(
    rows: list[tuple[int, ...]],
    hidden: set[tuple[int, int]],
    cell: tuple[int, int],
    limit: int,
) -> int:
    """Width of the feasibility interval of a hidden cell, counted up to limit.

    The hidden cells form a flow from rows to columns that keeps every total.
    Raising one cell must lower others in its row and column, so the amount it
    can rise or fall by is the largest flow back through the other hidden cells.
    """
    row, column = cell
    others = hidden - {cell}
    rise = _largest_shift(rows, others, ("column", column), ("row", row), limit)
    if rise >= limit:
        return limit
    room = min(rows[row][column], limit - rise)
    return rise + _largest_shift(rows, others, ("row", row), ("column", column), room)


def _largest_shift(
    rows: list[tuple[int, ...]],
    hidden: set[tuple[int, int]],
    start: tuple[str, int],
    end: tuple[str, int],
    limit: int,
) -> int:
    """Largest change from start to end through the hidden cells, up to limit.

    Row to column raises a cell, without bound; column to row lowers it, at
    most to zero.
    """
    value = {(i, j): rows[i][j] for i, j in hidden}
    moved = 0
    while moved < limit:
        came_from: dict[tuple[str, int], tuple[str, int] | None] = {start: None}
        queue = deque([start])
        while queue and end not in came_from:
            kind, index = node = queue.popleft()
            for i, j in value:
                if kind == "row" and i == index:
                    step = ("column", j)
                elif kind == "column" and j == index and value[i, j] > 0:
                    step = ("row", i)
                else:
                    continue
                if step not in came_from:
                    came_from[step] = node
                    queue.append(step)
        if end not in came_from:
            break
        path, node = [], end
        while (previous := came_from[node]) is not None:
            raises = previous[0] == "row"
            key = (previous[1], node[1]) if raises else (node[1], previous[1])
            path.append((key, raises))
            node = previous
        shift = min([limit - moved, *(value[key] for key, up in path if not up)])
        for key, raises in path:
            value[key] += shift if raises else -shift
        moved += shift
    return moved


def _cheapest_rectangle(
    rows: list[tuple[int, ...]],
    hidden: set[tuple[int, int]],
    cell: tuple[int, int],
    threshold: int,
) -> set[tuple[int, int]]:
    """Cells to hide next: a rectangle through the cell that widens its interval.

    The rectangle that reaches the threshold and hides the smallest total count
    comes first, otherwise the one that widens the interval most.
    """
    row, column = cell
    width = _interval_width(rows, hidden, cell, threshold)
    best: set[tuple[int, int]] = set()
    best_rank: tuple[int, int, int] | None = None
    for i in range(len(rows)):
        for j in range(len(rows[0])):
            if i == row or j == column:
                continue
            added = {(row, j), (i, column), (i, j)} - hidden
            if not added:
                continue
            reached = _interval_width(rows, hidden | added, cell, threshold)
            if reached <= width:
                continue
            rank = (-reached, sum(rows[a][b] for a, b in added), len(added))
            if best_rank is None or rank < best_rank:
                best, best_rank = added, rank
    return best


class SizeBand(TypedDict):
    """One published band; ``members`` and ``total`` are ``None`` if withheld."""

    band: str
    members: int | None
    total: float | None


def release_size_bands(
    values: Mapping[str, Real],
    *,
    edges: Sequence[Real],
    min_members: int,
    max_share: float,
) -> list[SizeBand]:
    """Publish named nonnegative values as size bands, without any name.

    ``edges`` are the rising lower limits of the bands; the first must not be
    above any value. A band holds ``lower <= value < next lower``; the last has
    no upper limit. All bands are listed. A band that is empty, has too few
    members, is dominated by one member or has every member at its lowest value
    or highest whole number is withheld, and the output does not say which of
    these applies.

    No overall count or total is returned, since it would reveal a withheld
    band. Do not publish one beside the bands.
    """
    if type(min_members) is not int or min_members < 2:
        raise ValueError("min_members must be a built-in integer of at least 2")
    if not _is_number(max_share) or not 0 < max_share < 1:
        raise ValueError("max_share must be a number between 0 and 1")
    if not isinstance(values, Mapping) or any(
        not _is_number(value) or value < 0 for value in values.values()
    ):
        raise ValueError("values must map names to finite nonnegative numbers")
    if (
        not isinstance(edges, Sequence)
        or not edges
        or any(not _is_number(edge) for edge in edges)
        or any(low >= high for low, high in pairwise(edges))
    ):
        raise ValueError("edges must be a rising sequence of finite numbers")
    if any(value < edges[0] for value in values.values()):
        raise ValueError("the first edge must not be above any value")

    bands: list[SizeBand] = []
    for lower, upper in zip(edges, [*edges[1:], None]):
        members = [
            float(value)
            for value in values.values()
            if value >= lower and (upper is None or value < upper)
        ]
        total = fsum(members)
        # At either limit of the band, count and total give every value exactly.
        limits = {max(lower, 0), max(ceil(lower), 0)}
        if upper is not None:
            limits.add(ceil(upper) - 1)
        safe = (
            len(members) >= min_members
            and not any(set(members) == {limit} for limit in limits)
            and max(members) <= max_share * total
        )
        bands.append(
            {
                "band": f"{lower} or more" if upper is None else f"{lower} to <{upper}",
                "members": len(members) if safe else None,
                "total": total if safe else None,
            }
        )
    return bands


def _is_number(value: object) -> bool:
    return isinstance(value, Real) and not isinstance(value, bool) and isfinite(value)
