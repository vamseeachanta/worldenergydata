"""Annual enforcement counts from normalized INC category observations.

Source shape and action vocabulary: BSEEINCSImporter._normalize_row in
hse/importers/bsee_incs_importer.py. Each category carries its own inc_count;
the number of normalized rows is not the number of INCs (issue 1683).
"""

from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from numbers import Integral
from typing import Literal, TypedDict

from worldenergydata.common.disclosure_control import (
    SizeBand,
    TableRelease,
    release_size_bands,
    release_table,
)

_ACTIONS = frozenset({"warning", "comp_shutin", "fac_shutin"})


class AnnualINCCount(TypedDict):
    """Aggregate-only output schema; count is measured in INCs."""

    year: int
    action: str
    count: int
    unit: Literal["INCs"]


class AnnualINCTable(TypedDict):
    """Year by action table of INCs, ready to publish."""

    years: list[int]
    actions: list[str]
    unit: Literal["INCs"]
    table: TableRelease


def _incident_year(value: object) -> int:
    """Require a valid normalized calendar date, including datetime values."""
    if not isinstance(value, date):
        raise ValueError("incident_date must be a valid date or datetime")
    try:
        # Reconstruction also rejects missing date sentinels such as NaT.
        return date(value.year, value.month, value.day).year
    except (TypeError, ValueError) as error:
        raise ValueError("incident_date must be a valid date or datetime") from error


def annual_inc_counts(rows: Iterable[Mapping[str, object]]) -> list[AnnualINCCount]:
    """Sum supplied category counts by incident calendar year and action.

    Required inputs are incident_date (date or datetime), violation_type
    (warning, comp_shutin or fac_shutin) and inc_count (nonnegative integer).
    Booleans, strings and floats are not normalized counts. Zero is permitted
    by the nonnegative count contract in issue 1683.

    Results contain only year, action, count and unit, sorted by year then
    action. Only observed pairs are emitted, including explicit zero counts;
    absent pairs do not establish zero INCs or complete annual coverage.
    Datetimes retain their supplied calendar year without timezone conversion.
    Inputs are neither mutated nor deduplicated. No source identifiers or text
    are carried into the output.

    Raises:
        TypeError: rows is not an iterable of normalized mappings.
        ValueError: A row is not a mapping or has missing/invalid fields.
    """
    if isinstance(rows, (str, bytes, Mapping)):
        raise TypeError("rows must be an iterable of normalized mappings")
    totals: dict[tuple[int, str], int] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            raise ValueError("each row must be a mapping")
        year = _incident_year(row.get("incident_date"))
        action = row.get("violation_type")
        if not isinstance(action, str) or action not in _ACTIONS:
            raise ValueError(
                "violation_type must be warning, comp_shutin or fac_shutin"
            )
        count = row.get("inc_count")
        if isinstance(count, bool) or not isinstance(count, Integral) or count < 0:
            raise ValueError(
                "inc_count must be a nonnegative integer, excluding booleans"
            )
        key = (year, action)
        totals[key] = totals.get(key, 0) + int(count)
    return [
        {"year": year, "action": action, "count": count, "unit": "INCs"}
        for (year, action), count in sorted(totals.items())
    ]


def annual_inc_table(
    rows: Iterable[Mapping[str, object]], *, threshold: int
) -> AnnualINCTable:
    """Publishable INCs by year and action, with totals and small cells hidden.

    Input rows are those of ``annual_inc_counts``. A year and action with no row
    counts as zero, which is below every threshold, so it is hidden and never
    published as "no INCs". The method is ``disclosure_control.release_table``.
    """
    counts = {(r["year"], r["action"]): r["count"] for r in annual_inc_counts(rows)}
    if not counts:
        raise ValueError("rows must hold at least one INC category count")
    years = sorted({year for year, _ in counts})
    actions = sorted({action for _, action in counts})
    return {
        "years": years,
        "actions": actions,
        "unit": "INCs",
        "table": release_table(
            [[counts.get((year, action), 0) for action in actions] for year in years],
            threshold=threshold,
        ),
    }


def operator_inc_bands(
    rows: Iterable[Mapping[str, object]],
    *,
    edges: Sequence[int],
    min_members: int,
    max_share: float,
) -> list[SizeBand]:
    """Publishable INC totals by operator size band, without operator names.

    Each operator's ``inc_count`` is summed over all rows, then published only as
    a band of operators. The method is ``disclosure_control.release_size_bands``.
    Operators are told apart by name with case and spacing ignored; companies that
    changed name count as separate operators.
    """
    totals: dict[str, int] = {}
    for row in rows:
        operator = row.get("operator") if isinstance(row, Mapping) else None
        if not isinstance(operator, str) or operator.strip().lower() in ("", "unknown"):
            raise ValueError("every row must name its operator")
        [year_count] = annual_inc_counts([row])
        name = " ".join(operator.lower().split())
        totals[name] = totals.get(name, 0) + year_count["count"]
    return release_size_bands(
        totals, edges=edges, min_members=min_members, max_share=max_share
    )
