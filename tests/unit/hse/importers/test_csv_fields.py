"""Missing cells, identifiers and yes/no text in the incident and penalty files."""

import math

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from worldenergydata.hse.database.models import Base, HSEIncident, ViolationIncident
from worldenergydata.hse.importers._csv_fields import to_amount, to_bool, to_float
from worldenergydata.hse.importers.bsee_incidents_importer import BSEEIncidentsImporter
from worldenergydata.hse.importers.bsee_penalties_importer import BSEEPenaltiesImporter


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db_session:
        yield db_session


def write(path, header, *rows):
    path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
    return str(path)


def test_incident_with_blank_cells_is_stored_as_missing(session, tmp_path):
    path = write(
        tmp_path / "incidents.csv",
        "incident_id,incident_date,operator_name,incident_type,severity,"
        "facility,lease,lat,lon,description",
        "0012,2024-01-15,Operator A,injury,recordable,,00733,,NA,",
        "0013,2024-01-16,Operator A,injury,recordable,Platform,00734,28.5,-89.2,None",
    )
    stats = BSEEIncidentsImporter(session, csv_file_path=path).import_data()
    assert (stats["imported_count"], stats["error_count"]) == (2, 0)

    blank, full = session.query(HSEIncident).order_by(HSEIncident.id).all()
    assert (blank.bsee_incident_id, blank.lease_number) == ("0012", "00733")
    assert blank.facility_name is None
    assert blank.latitude is None
    assert blank.longitude is None
    assert blank.description is None
    assert (full.latitude, full.longitude) == (28.5, -89.2)
    assert full.description == "None"


def test_blank_operator_is_rejected(session, tmp_path):
    """Before, the blank was a NaN, which passed the required-field check."""
    path = write(
        tmp_path / "incidents.csv",
        "incident_id,incident_date,operator_name,incident_type,severity",
        "1,2024-01-15,,injury,recordable",
    )
    importer = BSEEIncidentsImporter(session, csv_file_path=path)
    assert importer.import_data()["error_count"] == 1
    assert "Missing required field: operator" in importer.validation_errors
    assert session.query(HSEIncident).count() == 0


def test_penalty_values_are_read_or_left_missing(session, tmp_path):
    path = write(
        tmp_path / "penalties.csv",
        "incident_id,incident_date,operator_name,severity,"
        "penalty_amount,compliance_achieved",
        '1,2024-01-15,Operator A,minor,"$75,000.50",Yes',
        "2,2024-01-15,Operator A,minor,,No",
        "3,2024-01-15,Operator A,minor,0,",
        "4,2024-01-15,Operator A,minor,pending,in review",
    )
    stats = BSEEPenaltiesImporter(session, csv_file_path=path).import_data()
    assert stats["imported_count"] == 4
    rows = session.query(ViolationIncident).order_by(ViolationIncident.id).all()
    assert [(row.penalty_amount, row.compliance_achieved) for row in rows] == [
        (75000.5, True),
        (None, False),
        (0.0, None),
        (None, None),
    ]


@pytest.mark.parametrize(
    ("value", "expected"),
    [("1,234", 1234.0), ("$1,234,567.8", 1234567.8), ("12", 12.0), (5, 5.0)],
)
def test_amounts(value, expected):
    assert to_amount("x", value) == expected


@pytest.mark.parametrize("value", ["1,23", "12,3456", "(500)", "nan", "inf", math.nan])
def test_text_that_is_not_an_amount_is_missing_with_a_warning(value, caplog):
    assert to_amount("penalty_amount", value) is None
    assert "penalty_amount" in caplog.text


def test_unreadable_number_and_flag_are_missing(caplog):
    assert to_float("lat", "north") is None
    assert to_bool("compliance_achieved", "partly") is None
    assert "north" in caplog.text and "partly" in caplog.text
