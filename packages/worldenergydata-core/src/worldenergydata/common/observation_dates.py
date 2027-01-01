"""Calendar dates for observations with a reporting period."""

from datetime import date, datetime

import numpy as np
from dateutil import parser

# Two defaults that differ in year, month and day. If parsing the same text
# with each gives different calendar dates, the text left one of them out and
# the parser filled it in (a clock-only time, a month or a bare year).
_DEFAULTS = (datetime(2000, 1, 1), datetime(2001, 2, 2))
_DATE_UNITS = {"D", "h", "m", "s", "ms", "us", "ns", "ps", "fs", "as"}


def has_calendar_date(value: object) -> bool:
    """Return True only for a value that states a year, a month and a day.

    Accepts ``datetime.date``/``datetime``/``pd.Timestamp`` objects, day or
    finer ``np.datetime64`` values and text such as ``2024-01-07``,
    ``20240107``, ``1/7/2024`` or ``14-Jan-2024``, with an optional time and
    zone. Refuses NaT, None, NaN, numbers, Booleans, timedeltas, complex
    values, month or year precision and text missing any date component.
    Text naming an impossible day such as February 30 is refused too.
    """
    if isinstance(value, np.datetime64):
        return not np.isnat(value) and np.datetime_data(value)[0] in _DATE_UNITS
    if isinstance(value, date):
        return value == value  # NaT is a datetime subclass that is not equal
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        parsed = [parser.parse(value, default=default) for default in _DEFAULTS]
    except (ValueError, OverflowError, TypeError):
        return False
    return parsed[0].date() == parsed[1].date()
