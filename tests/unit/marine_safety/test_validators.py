"""Tests for the marine_safety record validators.

The public contract is the Pydantic models in
``worldenergydata.marine_safety.utils.validators`` and their ``validate_*``
functions: a record is built from a dictionary, and an invalid record raises.
There is no service object that returns an ``is_valid`` result (issue #2448).

Each invalid case below changes one field of an otherwise valid record, so a
failure can come only from the rule the test is named for.
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from worldenergydata.marine_safety.exceptions import InvalidDataError
from worldenergydata.marine_safety.utils.validators import (
    IncidentValidator,
    VesselValidator,
    validate_incident,
    validate_vessel,
)

# IMO ship identification numbers have seven digits; the last is the sum of
# the first six weighted 7, 6, 5, 4, 3, 2, modulo 10. 9074729 is the worked
# example in the Wikipedia article "IMO number" (section "Structure"):
# 9x7 + 0x6 + 7x5 + 4x4 + 7x3 + 2x2 = 139, check digit 9.
VALID_IMO = "9074729"
BAD_CHECK_DIGIT_IMO = "9074728"


def _incident(**changes):
    record = {
        "source_agency": "uscg",
        "source_incident_id": "TEST-0001",
        "incident_date": date(2024, 1, 15),
        "incident_type": "collision",
        "latitude": Decimal("29.123456"),
        "longitude": Decimal("-94.123456"),
        "location_name": "Gulf of Mexico",
    }
    record.update(changes)
    return record


def _vessel(**changes):
    record = {
        "vessel_name": "Test Vessel",
        "vessel_type": "tanker",
        "imo_number": VALID_IMO,
        "flag_state": "USA",
        "gross_tonnage": Decimal("50000"),
        "year_built": 2010,
    }
    record.update(changes)
    return record


class TestIncidentValidator:
    """Incident records: required fields, counts, dates and coordinates."""

    @pytest.mark.unit
    def test_valid_incident_data(self):
        """A complete record is accepted and keeps its values."""
        incident = validate_incident(_incident(injuries=2))

        assert incident.source_incident_id == "TEST-0001"
        assert incident.incident_date == date(2024, 1, 15)
        assert incident.injuries == 2
        assert incident.latitude == Decimal("29.123456")

    @pytest.mark.unit
    @pytest.mark.parametrize(
        "field",
        ["source_agency", "source_incident_id", "incident_date", "incident_type"],
    )
    def test_missing_required_fields(self, field):
        """Each required field is refused on its own, and the error names it."""
        record = _incident()
        del record[field]

        with pytest.raises(ValidationError) as caught:
            IncidentValidator(**record)

        assert [error["loc"] for error in caught.value.errors()] == [(field,)]

    @pytest.mark.unit
    @pytest.mark.parametrize("field", ["fatalities", "injuries", "missing_persons"])
    def test_negative_casualties(self, field):
        """A negative person count is refused, never clipped to zero."""
        with pytest.raises(ValidationError) as caught:
            IncidentValidator(**_incident(**{field: -1}))

        assert [error["loc"] for error in caught.value.errors()] == [(field,)]

    @pytest.mark.unit
    def test_casualties_validation(self):
        """Zero and positive person counts are accepted as given."""
        incident = IncidentValidator(
            **_incident(fatalities=0, injuries=3, missing_persons=0)
        )

        assert (incident.fatalities, incident.injuries) == (0, 3)
        assert incident.missing_persons == 0

    @pytest.mark.unit
    @pytest.mark.parametrize("level", [0, 6])
    def test_severity_level_range(self, level):
        """Severity is an integer from 1 to 5; values outside are refused."""
        with pytest.raises(ValidationError) as caught:
            IncidentValidator(**_incident(severity_level=level))

        assert [error["loc"] for error in caught.value.errors()] == [
            ("severity_level",)
        ]

    @pytest.mark.unit
    def test_severity_type_consistency(self):
        """A record with deaths or injuries is not left at a low severity.

        The model raises severity to at least 4 when anyone died or is missing
        and to at least 3 for injuries only, as its docstring states.
        """
        died = IncidentValidator(**_incident(fatalities=2, severity_level=1))
        missing = IncidentValidator(**_incident(missing_persons=1, severity_level=1))
        injured = IncidentValidator(**_incident(injuries=1, severity_level=1))
        no_casualty = IncidentValidator(**_incident(severity_level=1))

        assert died.severity_level == 4
        assert missing.severity_level == 4
        assert injured.severity_level == 3
        assert no_casualty.severity_level == 1

    @pytest.mark.unit
    def test_future_incident_date(self):
        """An incident cannot be dated after today."""
        tomorrow = date.today() + timedelta(days=1)

        with pytest.raises(InvalidDataError) as caught:
            IncidentValidator(**_incident(incident_date=tomorrow))

        assert caught.value.context["field"] == "incident_date"

    @pytest.mark.unit
    @pytest.mark.parametrize("missing", ["latitude", "longitude"])
    def test_location_validation(self, missing):
        """Latitude and longitude come together; one alone is refused."""
        record = _incident()
        del record[missing]

        with pytest.raises(InvalidDataError) as caught:
            IncidentValidator(**record)

        assert caught.value.context["field"] == "coordinates"

    @pytest.mark.unit
    def test_coordinates_without_location_name(self):
        """A coordinate pair is enough; a location name is optional."""
        record = _incident()
        del record["location_name"]

        incident = IncidentValidator(**record)

        assert incident.location_name is None
        assert incident.longitude == Decimal("-94.123456")

    @pytest.mark.unit
    @pytest.mark.parametrize(
        "field, value", [("latitude", "90.5"), ("longitude", "-180.5")]
    )
    def test_coordinates_out_of_range(self, field, value):
        """Latitude beyond +/-90 and longitude beyond +/-180 degrees are refused."""
        with pytest.raises(ValidationError) as caught:
            IncidentValidator(**_incident(**{field: Decimal(value)}))

        assert [error["loc"] for error in caught.value.errors()] == [(field,)]


class TestVesselValidator:
    """Vessel records: name, IMO number, tonnage and build year."""

    @pytest.mark.unit
    def test_valid_vessel_data(self):
        """A complete record is accepted and keeps its values."""
        vessel = validate_vessel(_vessel())

        assert vessel.vessel_name == "Test Vessel"
        assert vessel.imo_number == VALID_IMO
        assert vessel.year_built == 2010

    @pytest.mark.unit
    @pytest.mark.parametrize("name", [None, ""])
    def test_vessel_name_required(self, name):
        """A vessel record needs a non-empty name."""
        record = _vessel()
        if name is None:
            del record["vessel_name"]
        else:
            record["vessel_name"] = name

        with pytest.raises(ValidationError) as caught:
            VesselValidator(**record)

        assert [error["loc"] for error in caught.value.errors()] == [
            ("vessel_name",)
        ]

    @pytest.mark.unit
    def test_gross_tonnage_positive(self):
        """Negative gross tonnage is refused."""
        with pytest.raises(ValidationError) as caught:
            VesselValidator(**_vessel(gross_tonnage=Decimal("-1000")))

        assert [error["loc"] for error in caught.value.errors()] == [
            ("gross_tonnage",)
        ]

    @pytest.mark.unit
    def test_year_built_range(self):
        """A vessel cannot be built after the current year."""
        next_year = date.today().year + 1

        with pytest.raises(ValidationError) as caught:
            VesselValidator(**_vessel(year_built=next_year))

        assert [error["loc"] for error in caught.value.errors()] == [("year_built",)]

    @pytest.mark.unit
    def test_imo_check_digit(self):
        """An IMO number whose check digit does not match is refused."""
        with pytest.raises(InvalidDataError) as caught:
            VesselValidator(**_vessel(imo_number=BAD_CHECK_DIGIT_IMO))

        assert caught.value.context["field"] == "imo_number"
