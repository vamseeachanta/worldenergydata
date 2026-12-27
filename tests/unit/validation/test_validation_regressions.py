"""Regression tests for pandas labels and the exported validation schemas."""

import pandas as pd
import pytest

from worldenergydata.validation import DataValidator, ValidationSchema
from worldenergydata.validation.base import FieldValidator
from worldenergydata.validation.exceptions import (
    CrossFieldValidationError,
    ValidationError,
)
from worldenergydata.validation.schema import BSEESchemas, DataType, FieldSchema


def test_integer_date_columns_report_reversal():
    schema = ValidationSchema("interval")
    schema.add_cross_field_rule({"type": "date_consistency", "fields": [0, 1]})
    validator = DataValidator(schema, strict=False)
    frame = pd.DataFrame([["2026-02-02", "2026-02-01"]])
    valid, errors = validator.validate(frame)
    assert not valid and len(errors) == 1
    assert errors[0].fields == [0, 1]
    assert "Fields: 0, 1" in str(errors[0])
    assert validator.validate(pd.DataFrame([["2026-02-01", "2026-02-02"]])) == (
        True,
        [],
    )


def test_missing_series_name():
    result = FieldValidator("oil_bbl").validate(pd.Series([12], name=pd.NA))
    assert [(e.field, e.rule) for e in result.errors] == [
        ("oil_bbl", "field_existence")
    ]


def test_dataframe_columns_in_error():
    columns = pd.DataFrame(columns=["start", "end"]).columns
    error = CrossFieldValidationError("end before start", fields=columns)
    assert error.fields == ["start", "end"]
    assert "Fields: start, end" in str(error)


def test_missing_field_label_preserves_value():
    error = ValidationError("bad pressure", field=pd.NA, value=-1)
    assert error.value == -1
    assert "bad pressure" in str(error) and "Value: -1" in str(error)


def test_lease_area_code():
    validator = DataValidator(BSEESchemas.lease_schema(), strict=False)
    lease = dict(LEASE_NUMBER="G35967", BLOCK_NUMBER="388", LEASE_EFF_DATE="2017-07-01")
    assert validator.validate(dict(lease, AREA_CODE="MC")) == (True, [])
    for code in ("GOM", "ATL", "ALA", "PAC", "ZZ"):
        valid, errors = validator.validate(dict(lease, AREA_CODE=code))
        assert not valid and errors[0].field == "AREA_CODE"


def test_lease_expiration_must_be_later():
    schema = BSEESchemas.lease_schema()
    lease = dict(
        LEASE_NUMBER="G35967",
        AREA_CODE=schema.get_field("AREA_CODE").allowed_values[0],
        BLOCK_NUMBER="388",
        LEASE_EFF_DATE="2023-02-01",
    )
    validator = DataValidator(schema, strict=False)
    assert validator.validate(dict(lease, LEASE_EXPIR_DATE="2023-02-02")) == (True, [])
    valid, errors = validator.validate(dict(lease, LEASE_EXPIR_DATE="2023-02-01"))
    assert not valid and errors[0].rule == "date_consistency"


@pytest.fixture
def production():
    return dict(
        PRODUCTION_DATE="202302",
        API_WELL_NUMBER="170000000001",
        LEASE_NUMBER="G35967",
        MON_O_PROD_VOL=100,
        MON_G_PROD_VOL=0,
        DAYS_ON_PROD=1,
    )


@pytest.mark.parametrize("field", ["MON_WTR_PROD_VOL", "MON_W_PROD_VOL"])
def test_water_volume_bounds(production, field):
    validator = DataValidator(BSEESchemas.production_schema(), strict=False)
    production[field] = 50
    assert validator.validate(production) == (True, [])
    production[field] = -50
    valid, errors = validator.validate(production)
    assert not valid and errors[0].field == field


def test_published_water_at_zero_days(production):
    validator = DataValidator(BSEESchemas.production_schema(), strict=False)
    production.update(MON_O_PROD_VOL=0, DAYS_ON_PROD=0, MON_WTR_PROD_VOL=500)
    valid, errors = validator.validate(production)
    assert not valid and errors[0].rule == "production_consistency"
    production["MON_WTR_PROD_VOL"] = 0
    assert validator.validate(production) == (True, [])


@pytest.mark.parametrize(
    "bounds",
    [
        {"min_value": -90, "max_value": float("nan")},
        {"min_value": float("-inf")},
        {"max_value": float("inf")},
        {"min_value": False},
        {"max_value": True},
        {"max_value": "90"},
    ],
)
def test_invalid_bounds_rejected(bounds):
    with pytest.raises(ValueError, match="LAT"):
        FieldSchema("LAT", DataType.FLOAT, **bounds)


def test_export_cannot_disable_production_rule(production):
    schema = BSEESchemas.production_schema()
    validator = DataValidator(schema, strict=False)
    production.update(DAYS_ON_PROD=0, MON_O_PROD_VOL=500)
    assert not validator.validate(production)[0]
    exported = schema.to_dict()
    exported["cross_field_rules"][0]["fields"].clear()
    exported["cross_field_rules"].clear()
    valid, errors = validator.validate(production)
    assert not valid and errors[0].rule == "production_consistency"
    assert "DAYS_ON_PROD" in schema.cross_field_rules[0]["fields"]


def test_export_isolates_mutable_field_settings():
    schema = ValidationSchema("settings", custom_validators=["check"])
    schema.add_field(
        FieldSchema("col", DataType.ARRAY, allowed_values=[[1]], default_value=[1])
    )
    exported = schema.to_dict()
    exported["custom_validators"].clear()
    exported["fields"][0]["allowed_values"][0].clear()
    exported["fields"][0]["default_value"].clear()
    assert schema.custom_validators == ["check"]
    assert schema.fields[0].allowed_values == [[1]]
    assert schema.fields[0].default_value == [1]
