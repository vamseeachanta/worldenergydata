"""Duplicate check shared by the production loaders that feed totals (PRO-140).

A production record that appears twice would be summed twice by every
downstream group-by.  The rule applied by every loader that uses this module:

* an exact copy of a row (every column equal) is dropped, counted in
  ``frame.attrs["duplicate_rows_dropped"]`` and logged as a warning;
* two rows with the same record key but different values in any other column
  raise :class:`DuplicateProductionError` (a ``ValueError``) naming the key
  values and the differing columns.  Neither value can be chosen without a
  source decision, and summing both would count the record twice.

BSEE OGOR-A record key
----------------------
OGOR-A reports production per lease, completion and month, but that triple is
not unique: one completion can report separate producing intervals in the same
month.  The committed Green Canyon 478 extract
(``examples/workflows/bsee-production-summary/ogora2024_GC478.csv``) has five
such pairs for completion SS006 (``PROD_INTERVAL_CD`` S01 and S02, August to
December 2024).  :data:`OGOR_RECORD_KEY` therefore also carries the producing
interval, the unit agreement and allocation suffix (unitised production is
allocated per agreement), the API well number and the product code.  It is the
key the life-to-date loader already used, and it is unique on every committed
OGOR-A extract (704 rows; PRO-140 section of
``docs/audits/dropped-rows-2026-12-20.md``).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence

import pandas as pd

logger = logging.getLogger(__name__)

DUPLICATE_ROWS_DROPPED = "duplicate_rows_dropped"

OGOR_RECORD_KEY: tuple[str, ...] = (
    "LEASE_NUMBER",
    "API_WELL_NUMBER",
    "COMPLETION_NAME",
    "PRODUCTION_DATE",
    "PROD_INTERVAL_CD",
    "UNIT_AGT_NUMBER",
    "UNIT_ALOC_SUFFIX",
    "PRODUCT_CODE",
)

_MAX_EXAMPLES = 5


class DuplicateProductionError(ValueError):
    """Two production rows share a record key but carry different values."""


def check_production_duplicates(
    frame: pd.DataFrame,
    key: Sequence[str] = OGOR_RECORD_KEY,
    *,
    source: str = "production rows",
    compare: Iterable[str] | None = None,
) -> pd.DataFrame:
    """Drop exact copies of production rows and refuse conflicting ones.

    Parameters
    ----------
    frame:
        Production rows.  The index is kept, so callers can tell which rows
        were dropped.
    key:
        Columns that identify one production record.
    source:
        Short description used in the warning and the error message.
    compare:
        Columns compared to decide whether two rows are exact copies and which
        columns differ.  Defaults to every column of ``frame``.

    Returns
    -------
    pd.DataFrame
        ``frame`` without the exact copies (first occurrence kept).  Its
        ``attrs`` are those of ``frame`` plus ``duplicate_rows_dropped``
        (an ``int``, 0 when nothing was dropped).

    Raises
    ------
    DuplicateProductionError
        Rows share ``key`` but differ in at least one compared column.
    ValueError
        A key column is missing.
    """
    key = list(key)
    columns = list(frame.columns) if compare is None else list(compare)
    missing = [column for column in key + columns if column not in frame.columns]
    if missing:
        raise ValueError(f"{source}: duplicate check needs columns {missing}")

    exact = frame.duplicated(subset=columns, keep="first")
    kept = frame.loc[~exact]
    clash = kept.duplicated(subset=key, keep=False)
    if clash.any():
        raise DuplicateProductionError(
            _conflict_message(kept.loc[clash], key, columns, source)
        )

    result = kept.copy()
    result.attrs = dict(frame.attrs)
    dropped = int(exact.sum())
    result.attrs[DUPLICATE_ROWS_DROPPED] = dropped
    if dropped:
        logger.warning(
            "%s: %d exact duplicate row(s) dropped (each would be summed twice); key %s",
            source,
            dropped,
            key,
        )
    return result


def _conflict_message(
    rows: pd.DataFrame, key: list[str], columns: list[str], source: str
) -> str:
    groups = rows.groupby(key, dropna=False, sort=False)
    examples = []
    for values, group in groups:
        if len(examples) == _MAX_EXAMPLES:
            break
        if not isinstance(values, tuple):
            values = (values,)
        differing = [
            column
            for column in columns
            if column not in key and group[column].nunique(dropna=False) > 1
        ]
        named = ", ".join(
            f"{name}={getattr(value, 'item', lambda: value)()!r}"
            for name, value in zip(key, values)
        )
        examples.append(f"({named}) differs in {differing}")
    return (
        f"{source}: {groups.ngroups} duplicate production key(s) with different "
        f"values; summing them would count the record twice and neither can be "
        f"chosen: " + "; ".join(examples)
    )
