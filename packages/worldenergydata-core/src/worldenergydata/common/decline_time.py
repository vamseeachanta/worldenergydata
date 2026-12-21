"""Elapsed months for decline-curve fits."""

from __future__ import annotations

import numpy as np
import pandas as pd


def producing_months(production: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    """Return elapsed months and rates for the producing months of a series.

    Months that are missing or not positive are left out of the fit, but the
    time they took still counts. Month 0 is the first producing month. With a
    date or period index that has at most one row per month, time comes from
    the calendar; otherwise each row is one month.
    """
    index = production.index
    month = np.arange(len(production))
    if isinstance(index, (pd.DatetimeIndex, pd.PeriodIndex)) and not index.hasnans:
        calendar = np.asarray(index.year * 12 + index.month)
        if np.all(np.diff(calendar) > 0):
            month = calendar

    producing = (production > 0).fillna(False).to_numpy(dtype=bool)
    month = month[producing]
    if len(month):
        month = month - month[0]
    return month, production[producing].to_numpy(dtype=float)
