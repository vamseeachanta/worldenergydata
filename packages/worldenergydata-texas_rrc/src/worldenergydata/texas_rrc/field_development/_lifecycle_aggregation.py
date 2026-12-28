"""Vectorized lifecycle aggregation for field-development metrics."""

from __future__ import annotations

import datetime as dt
import logging
import warnings
from collections.abc import Sequence

import numpy as np
import pandas as pd
from dateutil.parser import parse

from worldenergydata.common.result_display import is_missing
from worldenergydata.texas_rrc.field_development._metrics_helpers import ensure_columns

logger = logging.getLogger(__name__)

#: ``attrs`` key: wells left out because a field key is missing or blank.
WELLS_WITHOUT_FIELD_KEY = "wells_without_field_key"


def aggregate_lifecycle(
    lifecycle: pd.DataFrame,
    field_keys: Sequence[str],
    input_columns: list[str],
    empty_frame: pd.DataFrame,
) -> pd.DataFrame:
    """Aggregate well-level lifecycle rows into field-level metrics.

    A well whose field key is missing or blank belongs to no field. It is left
    out of every field and counted in ``attrs["wells_without_field_key"]``
    with a warning (#2511), so a blank key does not become a field of its own.

    Only a frame with no rows returns early. ``DataFrame.empty`` is also true
    for rows with no columns, and those rows have no key, so they must be
    counted. Categorical keys group with ``observed=True``: a category whose
    only rows were left out must not come back as an empty field.
    """
    if len(lifecycle.index) == 0:
        return _with_left_out(empty_frame.copy(), 0)
    frame = lifecycle.copy()
    ensure_columns(frame, input_columns)
    keys = list(field_keys)
    selected_columns = list(dict.fromkeys(keys + input_columns))
    working = frame.loc[:, selected_columns].copy()
    keyless = ~pd.concat(
        [_present(working[key].astype("string").str.strip()) for key in keys],
        axis=1,
    ).all(axis=1)
    left_out = int(keyless.sum())
    if left_out:
        logger.warning(
            "Texas RRC lifecycle: %d of %d wells have no %s and are left out "
            "of every field",
            left_out,
            len(working),
            " / ".join(keys),
        )
    working = working.loc[~keyless].copy()
    if len(working.index) == 0:
        return _with_left_out(empty_frame.copy(), left_out)
    _add_lifecycle_aggregation_columns(working)
    grouped = working.groupby(keys, sort=True, dropna=True, observed=True)
    counts = grouped.size()
    result = pd.DataFrame(index=counts.index)
    result["well_count"] = counts
    result["lifecycle_field_name"] = grouped["_field_name_value"].first()
    result["active_well_count"] = grouped["_active_well"].sum()
    result["plugged_well_count"] = grouped["_plugged_well"].sum()
    result["permit_count"] = grouped["_permit_present"].sum()
    result["completion_count"] = grouped["_completion_present"].sum()
    result["horizontal_well_count"] = grouped["_horizontal_well"].sum()
    result["directional_well_count"] = grouped["_directional_well"].sum()
    result["median_permit_to_completion_days"] = grouped[
        "_permit_to_completion_days"
    ].median()
    result["completion_dates"] = grouped["_completion_date_value"].agg(
        _completion_dates
    )
    result["lifecycle_lease_count"] = grouped["_lease_number_value"].nunique(
        dropna=True
    )
    result["lifecycle_operator_count"] = grouped["_operator_number_value"].nunique(
        dropna=True
    )
    return _with_left_out(result.reset_index(), left_out)


def _with_left_out(frame: pd.DataFrame, left_out: int) -> pd.DataFrame:
    frame.attrs[WELLS_WITHOUT_FIELD_KEY] = left_out
    return frame


def _add_lifecycle_aggregation_columns(frame: pd.DataFrame) -> None:
    status = frame["well_status"].astype("string").str.upper()
    profile = _profile_text(frame)
    completion_dates = _lifecycle_dates(frame["completion_date"], "completion_date")
    permit_dates = _lifecycle_dates(frame["permit_issued_date"], "permit_issued_date")
    permit_to_completion = (completion_dates - permit_dates).dt.days

    frame["_field_name_value"] = _value_series(frame["field_name"])
    frame["_lease_number_value"] = _value_series(frame["lease_number"])
    frame["_operator_number_value"] = _value_series(frame["operator_number"])
    frame["_active_well"] = status.str.contains(
        "PRODUCING|ACTIVE|FLOWING|SHUT IN",
        regex=True,
        na=False,
    )
    frame["_plugged_well"] = status.str.contains("PLUG", regex=False, na=False)
    frame["_permit_present"] = _present(frame["permit_number"])
    frame["_completion_present"] = completion_dates.notna()
    frame["_horizontal_well"] = profile.str.contains(
        "HORIZONTAL", regex=False, na=False
    ) | profile.str.contains(r"(?:^|\s)HZ", regex=True, na=False)
    frame["_directional_well"] = profile.str.contains(
        "DIRECTIONAL", regex=False, na=False
    ) | profile.str.contains(r"(?:^|\s)DIR", regex=True, na=False)
    frame["_permit_to_completion_days"] = permit_to_completion.where(
        permit_to_completion >= 0
    )
    frame["_completion_date_value"] = completion_dates


def _lifecycle_dates(values: pd.Series, column: str) -> pd.Series:
    """Read a lifecycle date column; a blank is missing, anything else must read.

    Accepted per cell: a date or datetime (including ``pd.Timestamp`` and
    ``np.datetime64``) or date text that pandas reads on its own, for example
    ``2020-02-29`` or ``20200229``; each cell is read alone, so one layout
    does not decide the rest. ``None``, NaN, ``pd.NA``, ``NaT`` and blank
    text are missing (NaT). Anything else raises ``ValueError`` naming the
    column, the count and examples: impossible or malformed text (also text
    with a clock but no complete date, no digit or a control character),
    booleans, numbers (an int is not a calendar date), timedelta, complex and
    masked entries, a time zone, and dates outside 1677-09-22 to 2262-04-11.
    Coercing them to NaT dropped the well from the completion dates and the
    permit-to-completion median without a message (#2511).
    """
    parsed: list[pd.Timestamp] = []
    bad: list[object] = []
    for value in values.tolist():
        if is_missing(value) or (isinstance(value, str) and not value.strip()):
            parsed.append(pd.NaT)
            continue
        stamp = _one_date(value)
        if stamp is None:
            bad.append(value)
            stamp = pd.NaT
        parsed.append(stamp)
    if bad:
        examples = ", ".join(repr(value) for value in bad[:3])
        raise ValueError(
            f"{column} has {len(bad)} unreadable date(s) ({examples}); "
            "the lifecycle counts would omit them"
        )
    return pd.Series(pd.to_datetime(parsed), index=values.index, dtype="datetime64[ns]")


def _one_date(value: object) -> pd.Timestamp | None:
    stamp = _one_stamp(value)
    # A time zone or a date outside the nanosecond range cannot
    # join the naive datetime64[ns] column.
    if stamp is None or stamp.tzinfo is not None:
        return None
    try:
        return stamp.as_unit("ns")
    except (ValueError, OverflowError):
        return None


def _one_stamp(value: object) -> pd.Timestamp | None:
    """Parse a date, datetime, NumPy timestamp or dated text from a nonmissing cell.

    A clock such as 12:34 needs a complete calendar date, in either order.
    Return None for invalid input. _one_date checks timezone and range.
    """
    if isinstance(value, (bool, np.bool_)):
        return None
    if isinstance(value, (dt.date, np.datetime64)):
        try:
            return pd.Timestamp(value)
        except (ValueError, OverflowError):
            return None
    # Text with no digit ("nan", "now", "today") is not a recorded date, and
    # pandas reads past a NUL or other control character.
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text.isprintable() or not any(c.isdigit() for c in text):
        return None
    try:
        # pandas 2.x can drop an unknown timezone before the tzinfo check.
        with warnings.catch_warnings():
            warnings.filterwarnings("error", ".*un-recognized timezone", FutureWarning)
            stamp = pd.Timestamp(text)
        # pandas fills missing calendar fields in clock text from today.
        # Vary all three defaults to detect any missing year, month or day.
        # Keep the original stamp for nanosecond precision and timezone checks.
        if ":" in text:
            early = parse(text, default=dt.datetime.min, ignoretz=True)
            late = parse(text, default=dt.datetime.max, ignoretz=True)
            if early.date() != late.date():
                return None
    except (ValueError, OverflowError, FutureWarning):
        return None
    return None if pd.isna(stamp) else stamp


def _profile_text(frame: pd.DataFrame) -> pd.Series:
    profile = frame["wellbore_profile"].astype("string").fillna("")
    well_type = frame["well_type"].astype("string").fillna("")
    return (profile + " " + well_type).str.upper()


def _present(values: pd.Series) -> pd.Series:
    text = values.astype("string")
    return text.notna() & text.ne("")


def _value_series(values: pd.Series) -> pd.Series:
    text = values.astype("string")
    return text.where(_present(values), pd.NA)


def _completion_dates(values: pd.Series) -> tuple[pd.Timestamp, ...]:
    return tuple(value for value in values if not pd.isna(value))


__all__ = ["WELLS_WITHOUT_FIELD_KEY", "aggregate_lifecycle"]
