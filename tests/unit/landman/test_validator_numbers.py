"""Numbers that are not usable must not pass the landman validators (#924)."""

from decimal import Decimal

import pytest

from worldenergydata.landman.validators import LandmanDataValidator

VALIDATOR = LandmanDataValidator()
NOT_FINITE = [float("nan"), float("inf"), float("-inf"), "nan", "inf", Decimal("NaN")]


@pytest.mark.parametrize("value", NOT_FINITE)
@pytest.mark.parametrize(
    "check", ["validate_mineral_interest", "validate_royalty_rate", "validate_acreage"]
)
def test_value_that_is_not_finite_is_rejected(check, value):
    valid, error = getattr(VALIDATOR, check)(value)
    assert valid is False
    assert "Invalid" in error


@pytest.mark.parametrize("value", [5.7, 0.5, Decimal("3.25"), *NOT_FINITE])
@pytest.mark.parametrize("position", ["primary", "secondary"])
def test_term_that_is_not_whole_years_is_rejected(position, value):
    terms = (value, None) if position == "primary" else (5, value)
    valid, error = VALIDATOR.validate_lease_term(*terms)
    assert valid is False
    assert f"Invalid {position} term value" in error


@pytest.mark.parametrize("value", [5, 5.0, "5", Decimal("5")])
def test_whole_years_are_still_accepted(value):
    assert VALIDATOR.validate_lease_term(value, value) == (True, None)


def test_record_validation_reports_the_unusable_numbers():
    valid, errors = VALIDATOR.validate_ownership_record(
        {"mineral_interest_percent": float("nan"), "net_mineral_acres": float("nan")}
    )
    assert valid is False
    assert len(errors) == 2
