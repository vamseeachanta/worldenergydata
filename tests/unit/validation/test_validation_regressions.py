"""Regression tests for pandas labels and the exported validation schemas."""

from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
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


# Area_Code enumeration of the BSEE Lease List (68 codes) and the AREA_CODE
# domain of the BSEE protraction layer metadata (69 codes): 75 in their union.
BSEE_LEASE_LIST_CODES = (
    "AB AC AP AT BA BM BS CA CC CD CH CP CS DC DD DT EB EC EF EI EL EW FM GA GB "
    "GC GH GI GV HE HH HI KC KW LL LP LU MA MC MI MO MP MQ MU PA PB PE PI PL PN "
    "PR PS RK SA SM SP SS ST SX TP TS VK VN VR WC WD WP WR"
).split()
BSEE_PROTRACTION_CODES = (
    "AC AM AP AT BA BM BS CA CC CE CH CP CS DC DD DT EB EC EI EL EW FM FP GA GB "
    "GC GI GV HC HE HH HI KC KW LL LP LS LU MA MC MI MO MP MQ MU PB PE PI PL PN "
    "PR PS RK SA SE SM SP SS ST SX TP TS TV VK VN VR WC WD WR"
).split()


# Additional BOTM_AREA_CODE values by REGION_CODE in the tracked BSEE
# data/modules/bsee/current/wells/well_data.csv snapshot.
REGIONAL_CODES = {
    "P": "LA LB SL SR NP SC SF UK SI CB",
    "Y": "BP IB FI AN HB U3 V4 BI KR V7 V5 AF 0G MK NS NO U4 V6 YA 3A KO IL DI 0F",
    "A": "WI LC JV HY BW BR",
}


def test_lease_area_codes_match_bsee_sources():
    assert (len(BSEE_LEASE_LIST_CODES), len(BSEE_PROTRACTION_CODES)) == (68, 69)
    allowed = BSEESchemas.lease_schema().get_field("AREA_CODE").allowed_values
    gulf = set(BSEE_LEASE_LIST_CODES) | set(BSEE_PROTRACTION_CODES)
    assert len(gulf) == 75

    # The snapshot establishes bottomhole usage. Lease applicability is assumed.
    wells = pd.read_csv(
        Path(__file__).resolve().parents[3]
        / "data/modules/bsee/current/wells/well_data.csv",
        usecols=["REGION_CODE", "BOTM_AREA_CODE"],
        dtype=str,
        keep_default_na=False,
    )
    extra = wells[~wells["BOTM_AREA_CODE"].isin(gulf)]
    observed = extra.groupby("REGION_CODE")["BOTM_AREA_CODE"].agg(set).to_dict()
    assert observed == {
        region: set(codes.split()) for region, codes in REGIONAL_CODES.items()
    }
    regional = set(extra["BOTM_AREA_CODE"])
    assert len(regional) == 40
    assert len(allowed) == len(set(allowed)) == 115
    assert set(allowed) == gulf | regional


def test_regional_well_area_codes_pass():
    validator = DataValidator(BSEESchemas.lease_schema(), strict=False)
    lease = dict(LEASE_NUMBER="G35967", BLOCK_NUMBER="388", LEASE_EFF_DATE="2017-07-01")
    for codes in REGIONAL_CODES.values():
        for code in codes.split():
            assert validator.validate(dict(lease, AREA_CODE=code)) == (True, []), code


@pytest.mark.parametrize("code", ["HE", "AP", "FM", "AB", "WP", "TV", "MC"])
def test_published_gulf_area_codes_pass(code):
    validator = DataValidator(BSEESchemas.lease_schema(), strict=False)
    lease = dict(LEASE_NUMBER="G35967", BLOCK_NUMBER="388", LEASE_EFF_DATE="2017-07-01")
    assert validator.validate(dict(lease, AREA_CODE=code)) == (True, [])


@pytest.mark.parametrize(
    "code",
    [
        "HN",
        "FG",
        "mc",
        " MC",
        "MC\n",
        "",
        None,
        float("nan"),
        pd.NaT,
        True,
        np.bool_(True),
        np.int32(3),
        np.timedelta64(1, "D"),
        datetime(2017, 7, 1),
        timedelta(days=1),
        1j,
    ],
)
def test_unpublished_or_malformed_area_codes_fail(code):
    validator = DataValidator(BSEESchemas.lease_schema(), strict=False)
    lease = dict(LEASE_NUMBER="G35967", BLOCK_NUMBER="388", LEASE_EFF_DATE="2017-07-01")
    valid, errors = validator.validate(dict(lease, AREA_CODE=code))
    assert not valid and [e.field for e in errors] == ["AREA_CODE"]


def test_missing_and_masked_area_codes_report_field_errors():
    validator = DataValidator(BSEESchemas.lease_schema(), strict=False)
    lease = dict(LEASE_NUMBER="G35967", BLOCK_NUMBER="388", LEASE_EFF_DATE="2017-07-01")
    for code in (
        pd.NA,
        np.ma.masked,
        np.ma.array("MC", mask=True),
        np.datetime64("NaT"),
    ):
        valid, errors = validator.validate(dict(lease, AREA_CODE=code))
        assert not valid and [e.field for e in errors] == ["AREA_CODE"]

    frame = pd.DataFrame([lease, lease])
    frame["AREA_CODE"] = pd.Series([pd.NA, pd.NA], dtype="string")
    valid, errors = validator.validate(frame)
    assert not valid
    assert [(e.field, e.row_index) for e in errors] == [
        ("AREA_CODE", 0),
        ("AREA_CODE", 1),
    ]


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


@pytest.mark.parametrize("side", ["min_value", "max_value"])
def test_numeric_bounds_distinguish_integers_from_durations(side):
    FieldSchema("LAT", DataType.FLOAT, **{side: np.int32(0)})
    for value in (
        np.timedelta64(1, "ns"),
        np.timedelta64(1, "D"),
        timedelta(days=1),
        np.datetime64("2017-07-01"),
        datetime(2017, 7, 1),
        np.ma.masked,
        pd.NA,
        np.bool_(False),
        True,
        np.nan,
        1j,
        "bad",
    ):
        with pytest.raises(ValueError, match="LAT"):
            FieldSchema("LAT", DataType.FLOAT, **{side: value})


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
