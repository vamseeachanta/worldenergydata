"""Boundary decisions of the validators at values worked out by hand."""

import pandas as pd
import pytest

from worldenergydata.validation.exceptions import ConsistencyError
from worldenergydata.validation.rules import CrossFieldRules, RangeRule
from worldenergydata.validation.schemas import BSEEProductionSchema


def rate_errors(oil_bbl, days):
    frame = pd.DataFrame(
        {
            "OIL_VOLUME": oil_bbl,
            "GAS_VOLUME": [1.0] * len(oil_bbl),
            "WATER_VOLUME": [1.0] * len(oil_bbl),
            "DAYS_ON_PRODUCTION": days,
        }
    )
    errors = []
    for rule in BSEEProductionSchema().cross_field_rules:
        errors += [error.message for error in rule.validate(frame).errors]
    return errors


def test_oil_rate_limit_uses_volume_over_days():
    """310,000 bbl / 31 d = 10,000 bbl/d is at the limit and passes.

    310,031 / 31 = 10,001 and 150,000 / 10 = 15,000 bbl/d are over it, although
    the second volume is the smaller one. 280,000 / 28 = 10,000 passes.
    """
    assert rate_errors([310000.0, 280000.0], [31, 28]) == []
    (message,) = rate_errors([310000.0, 310031.0, 150000.0], [31, 31, 10])
    assert message.startswith("Found 2 records")


def test_hydrostatic_pressure_range_includes_its_limit():
    """p = rho g h for seawater at 1025 kg/m3 and 9.80665 m/s2.

    Gradient: 1025 x 9.80665 = 10051.81625 Pa/m. At 100, 200 and 300 m that is
    1005181.625, 2010363.25 and 3015544.875 Pa. With the limit set to the 200 m
    value, only the 300 m point is outside.
    """
    pressure_pa = pd.Series(
        [1005181.625, 2010363.25, 3015544.875], index=["100 m", "200 m", "300 m"]
    )
    result = RangeRule(min_value=0.0, max_value=2010363.25).validate(pressure_pa)
    assert [error.field for error in result.errors] == ["300 m"]


def test_component_sum_reports_the_hand_sum():
    """600 + 300.5 + 99.5 = 1000 bbl; a stated total of 1000.5 is 0.5 off."""
    record = {"oil": 600.0, "condensate": 300.5, "other": 99.5, "total": 1000.5}
    parts = ["oil", "condensate", "other"]
    with pytest.raises(ConsistencyError, match=r"\(1000\.0\).*\(1000\.5\)"):
        CrossFieldRules.validate_sum_consistency(record, parts, "total", tolerance=0.25)
    # A difference equal to the tolerance is accepted (0.5 is exact in binary).
    assert CrossFieldRules.validate_sum_consistency(
        record, parts, "total", tolerance=0.5
    )
