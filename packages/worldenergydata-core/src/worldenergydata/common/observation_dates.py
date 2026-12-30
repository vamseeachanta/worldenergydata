"""Calendar dates for observations with a reporting period."""

import re
from datetime import date

import numpy as np

# Check for all three components before pandas can fill in a missing date.
# The parser still checks calendar validity and the optional time and zone.
_DATE = re.compile(
    r"(?:\d{8}|\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{4})(?=$|[Tt\s])"
)


def has_calendar_date(value):
    """Accept date objects or complete numeric dates, including timestamps."""
    if isinstance(value, str):
        return _DATE.match(value.strip()) is not None
    return isinstance(value, (date, np.datetime64))
