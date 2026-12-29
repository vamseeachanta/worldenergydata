"""Regression cases for declared field and cross-field constraints."""

from io import StringIO

import pandas as pd
import pytest

from worldenergydata.validation.rules import CrossFieldRule
from worldenergydata.validation.schemas import (
    BSEEProductionSchema,
    FinancialDataSchema,
    ValidationSchema,
)


@pytest.fixture
def production():
    return {
        "API_WELL_NUMBER": "123456789012",
        "PRODUCTION_DATE": "2024-06-01",
        "LEASE_NUMBER": "OCS-G-12345",
        "FIELD_NAME": "Test Field",
        "WELL_STATUS": "ACTIVE",
        "OIL_VOLUME": 100,
        "GAS_VOLUME": 0,
        "WATER_VOLUME": 0,
        "DAYS_ON_PRODUCTION": 30,
    }


@pytest.mark.parametrize(
    "field,value",
    [
        ("OIL_VOLUME", -5),
        ("OIL_VOLUME", "bad"),
        ("DAYS_ON_PRODUCTION", 32),
        ("WELL_STATUS", None),
    ],
)
def test_declared_production_fields(production, field, value):
    if value is None:
        del production[field]
    else:
        production[field] = value
    result = BSEEProductionSchema().validate(pd.DataFrame([production]))
    assert field in {e.field.upper() for e in result.errors}


def test_monthly_oil_volume(production):
    schema = BSEEProductionSchema()
    description = schema.fields["oil_volume"].description
    assert "barrels" in description and "month" in description
    for barrels, valid in [(300000, True), (300030, False)]:
        production["OIL_VOLUME"] = barrels
        assert schema.validate(pd.DataFrame([production])).is_valid is valid


@pytest.mark.parametrize("month,limit", [("2024-06-01", 300000), ("202407", 310000)])
def test_missing_days_rate_limit(production, month, limit):
    schema = BSEEProductionSchema()
    production.update(PRODUCTION_DATE=month, DAYS_ON_PRODUCTION=None, OIL_VOLUME=limit)
    assert schema.validate(pd.DataFrame([production])).is_valid
    production["OIL_VOLUME"] = limit + 1
    result = schema.validate(pd.DataFrame([production]))
    assert any("10,000 bbl/day" in error.message for error in result.errors)


@pytest.mark.parametrize("days", [{}, {"DAYS_ON_PRODUCTION": float("nan")}])
def test_high_oil_with_blank_or_omitted_days(production, days):
    del production["DAYS_ON_PRODUCTION"]
    production.update(days, OIL_VOLUME=5_000_000)
    result = BSEEProductionSchema().validate(pd.DataFrame([production]))
    assert result.get_errors_by_field("cross_field")


def test_csv_integer_well_number(production):
    csv = pd.DataFrame([production]).to_csv(index=False)
    frame = pd.read_csv(StringIO(csv))
    assert pd.api.types.is_integer_dtype(frame["API_WELL_NUMBER"])
    assert BSEEProductionSchema().validate(frame).is_valid


def test_integer_production_month(production):
    production["PRODUCTION_DATE"] = 202406
    assert BSEEProductionSchema().validate(pd.DataFrame([production])).is_valid


@pytest.mark.parametrize("volume", ["OIL_VOLUME", "GAS_VOLUME", "WATER_VOLUME"])
def test_single_production_volume(production, volume):
    row = {k: v for k, v in production.items() if not k.endswith("_VOLUME")}
    row[volume] = 100
    assert BSEEProductionSchema().validate(pd.DataFrame([row])).is_valid


def test_nullable_operating_days_and_dated_rows(production):
    production["PRODUCTION_DATE"] = pd.Timestamp("2024-06-01")
    frame = pd.DataFrame([production, dict(production, DAYS_ON_PRODUCTION=None)])
    schema = BSEEProductionSchema()
    assert schema.validate(frame).is_valid
    frame.loc[0, "DAYS_ON_PRODUCTION"] = 1.5
    assert not schema.validate(frame).is_valid


@pytest.mark.parametrize("volume", ["OIL_VOLUME", "GAS_VOLUME", "WATER_VOLUME"])
def test_positive_volume_requires_operating_days(production, volume):
    production.update(OIL_VOLUME=0, DAYS_ON_PRODUCTION=0)
    production[volume] = 100
    result = BSEEProductionSchema().validate(pd.DataFrame([production]))
    assert result.get_errors_by_field("cross_field")


@pytest.mark.parametrize(
    "row", [{"NPV": 10}, {"PROJECT_YEAR": 1}, {"DISCOUNT_RATE": 10}]
)
def test_required_financial_columns(row):
    required = {"PROJECT_YEAR": 1, "DISCOUNT_RATE": 10}
    schema = FinancialDataSchema()
    assert schema.validate(pd.DataFrame([required])).is_valid
    result = schema.validate(pd.DataFrame([row]))
    assert {e.field for e in result.errors} == required.keys() - row.keys()


def test_registered_capacity_rule():
    def check_capacity(df):
        return ["over capacity"] if (df.rate > df.capacity).any() else []

    schema = ValidationSchema("rates")
    schema.add_cross_field_rule(CrossFieldRule(check_capacity, ["rate", "capacity"]))
    at_limit = {"rate": 50, "capacity": 50}
    over = {"rate": 90, "capacity": 50}
    assert schema.validate(at_limit).is_valid
    for data in (over, [at_limit, over], pd.DataFrame([over])):
        assert [e.message for e in schema.validate(data).errors] == ["over capacity"]


def test_registered_record_rule():
    schema = ValidationSchema("totals")
    schema.add_cross_field_rule(
        {
            "type": "sum_consistency",
            "component_fields": ["a", "b"],
            "total_field": "total",
        }
    )
    result = schema.validate({"a": 1, "b": 2, "total": 4})
    assert result.errors[0].rule == "sum_consistency"
