"""Calendar dates for observations with a reporting period."""

import re
from datetime import date, datetime

import numpy as np
from dateutil import parser

# Two defaults that differ in year, month and day. If parsing the same text
# with each gives different calendar dates, the text left one of them out and
# the parser filled it in (a clock-only time, a month or a bare year).
_DEFAULTS = (datetime(2000, 1, 1), datetime(2001, 2, 2))
_DATE_UNITS = {"D", "h", "m", "s", "ms", "us", "ns", "ps", "fs", "as"}
# The text after the last sign, e.g. "-05:00" in "2024-01-07T12:00-05:00".
_SIGNED_SUFFIX = re.compile(r"[+-][^+-]*\Z")
# Hours 00-23 and minutes 00-59 (RFC 3339, section 5.6). The compact +HHMM
# form and whole-hour +HH are kept too: PostgreSQL prints a whole-hour offset
# as "-08" (PostgreSQL docs, section 8.5.2, date/time output).
_NUMERIC_OFFSET = re.compile(r"[+-](?:[01][0-9]|2[0-3])(?::?[0-5][0-9])?")


def has_calendar_date(value: object) -> bool:
    """Return True only for a value that states a year, a month and a day.

    Accepts ``datetime.date``/``datetime``/``pd.Timestamp`` objects, day or
    finer ``np.datetime64`` values and text such as ``2024-01-07``,
    ``20240107``, ``1/7/2024`` or ``14-Jan-2024``, with an optional time and
    zone. A numeric offset must be ``±HH``, ``±HHMM`` or ``±HH:MM`` with
    hours 00-23 and minutes 00-59. A trailing zone comment such as
    ``-0600 (CST)`` is accepted when dateutil parses the whole timestamp.
    Refuses NaT, None, NaN, numbers, booleans, timedeltas, complex values,
    month or year precision and text missing any date component.
    Text naming an impossible day such as February 30 is refused too, and so
    is a complete date followed by a malformed offset such as ``-05:60``,
    which the parser would otherwise carry into the hour.
    """
    if isinstance(value, np.datetime64):
        return not np.isnat(value) and np.datetime_data(value)[0] in _DATE_UNITS
    if isinstance(value, date):
        return value == value  # NaT is a datetime subclass that is not equal
    if not isinstance(value, str) or not value.strip():
        return False
    text = value.strip()
    # RFC 5322 §3.3 allows a comment after the zone. Check only the offset
    # here and leave the complete text, including the comment, to dateutil.
    before, opening, comment = text.partition("(")
    if opening and not re.fullmatch(r"[^()]*\)", comment):
        return False
    suffix = _SIGNED_SUFFIX.search(before.rstrip())
    # A sign after a complete date starts the offset; a hyphen inside a date
    # (2024-01-07, 14-Jan-2024) leaves an incomplete date before it.
    if (
        suffix
        and not _NUMERIC_OFFSET.fullmatch(suffix[0].strip())
        and _states_date(text[: suffix.start()])
    ):
        return False
    return _states_date(text)


def _states_date(value: str) -> bool:
    try:
        parsed = [parser.parse(value, default=default) for default in _DEFAULTS]
    except (ValueError, OverflowError, TypeError):
        return False
    return parsed[0].date() == parsed[1].date()
