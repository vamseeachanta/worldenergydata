"""PRO-123: the shared result formatter names missing and undefined results."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from worldenergydata.common.result_display import (
    coverage_note,
    format_amount,
    format_irr,
    format_payback,
    format_rate,
    is_missing,
    metric_status,
)


@pytest.mark.parametrize("value", [None, float("nan"), np.nan, pd.NA, pd.NaT])
def test_missing_values_read_not_evaluated(value):
    assert is_missing(value)
    assert format_amount(value) == "not evaluated"
    assert format_rate(value) == "not evaluated"
    assert format_payback(value) == "not evaluated"


def test_signed_amount_keeps_its_sign():
    assert format_amount(-1234.4) == "-$1,234"
    assert format_amount(0.0) == "$0"
    assert format_amount(-0.4) == "$0"  # rounds to zero: no "-$0"
    assert format_amount(math.inf) == "not finite"


def test_irr_that_does_not_exist():
    assert format_irr(None) == "does not exist"
    assert format_irr(float("nan"), reason="no sign change") == (
        "does not exist (no sign change)"
    )
    assert format_irr(-0.042) == "-4.2%"


def test_payback_never_reached():
    assert format_payback(math.inf) == "not reached"
    assert (
        format_payback(math.inf, horizon="36 months") == "not reached within 36 months"
    )
    assert format_payback(2.25, unit="years") == "2.2 years"


def test_metric_status_and_coverage():
    assert metric_status("irr", None, "no rate") == "does not exist: no rate"
    assert metric_status("payback", math.inf) == "not reached"
    assert metric_status("npv", -5.0) == "evaluated"
    assert coverage_note(41, 43) == "total over 41 of 43 wells; 2 without data"
    assert coverage_note(3, 3) == "total over all 3 wells"


def test_strings_and_arrays_are_not_missing():
    assert not is_missing("")
    assert not is_missing(np.array([np.nan]))
