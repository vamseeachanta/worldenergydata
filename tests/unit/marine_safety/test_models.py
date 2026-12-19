"""Marine safety SQLAlchemy models on an in-memory SQLite database (#2445).

The models build on SQLite: the PostgreSQL ENUM columns fall back to VARCHAR
and the trigram indexes are created as plain indexes. These tests therefore run
in every PR check; they replace the earlier module-level skip, whose reason
("Investigation and Personnel models not yet implemented") stopped being true
when both models were added.

What SQLite does not check: the PostgreSQL ENUM types. SQLite stores any
string in those columns, so enum membership is enforced only on PostgreSQL.
"""

from datetime import date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from worldenergydata.marine_safety.constants import (
    CauseCategory,
    DEFAULT_SEVERITY,
    DEFAULT_STATUS,
    DataSource,
    IncidentType,
    VesselType,
)
from worldenergydata.marine_safety.database.models import (
    Base,
    Company,
    Incident,
    IncidentCause,
    IncidentDocument,
    IncidentLink,
    Investigation,
    Location,
    Personnel,
    Vessel,
)

pytestmark = pytest.mark.unit

EXPECTED_TABLES = {
    "companies",
    "incident_causes",
    "incident_documents",
    "incident_links",
    "incidents",
    "investigations",
    "locations",
    "personnel",
    "scrape_logs",
    "vessels",
}


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def _foreign_keys_on(dbapi_connection, _record):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    with Session(engine) as s:
        yield s
    engine.dispose()


def _incident(source_id="MAIB-1", **kwargs):
    fields = dict(
        source_agency=DataSource.MAIB,
        source_incident_id=source_id,
        incident_date=date(2024, 1, 15),
        incident_type=IncidentType.FIRE,
    )
    fields.update(kwargs)
    return Incident(**fields)


def test_every_table_is_created_on_sqlite(session):
    assert set(inspect(session.get_bind()).get_table_names()) == EXPECTED_TABLES


def test_minimal_incident_takes_the_documented_defaults(session):
    incident = _incident()
    session.add(incident)
    session.commit()

    assert incident.incident_id is not None
    assert incident.severity_level == DEFAULT_SEVERITY
    assert incident.status == DEFAULT_STATUS
    assert (incident.fatalities, incident.injuries, incident.missing_persons) == (
        0,
        0,
        0,
    )
    assert isinstance(incident.created_at, datetime)


def test_enum_columns_store_the_member_name(session):
    session.add(_incident())
    session.commit()
    row = session.execute(
        text("SELECT source_agency, incident_type, status FROM incidents")
    ).one()
    assert tuple(row) == ("MAIB", "FIRE", "REPORTED")


@pytest.mark.parametrize("field", ["incident_date", "source_incident_id"])
def test_required_incident_fields_are_enforced(session, field):
    incident = _incident()
    setattr(incident, field, None)
    session.add(incident)
    with pytest.raises(IntegrityError):
        session.commit()


def test_source_key_is_unique_per_agency(session):
    session.add(_incident("A"))
    session.commit()
    session.add(_incident("A"))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()

    session.add(_incident("A", source_agency=DataSource.TSB))
    session.commit()
    assert session.query(Incident).count() == 2


def test_updated_at_moves_on_update(session):
    incident = _incident()
    session.add(incident)
    session.commit()
    first = incident.updated_at

    incident.description = "Engine room fire during transit"
    session.commit()
    assert incident.updated_at > first


def test_company_vessel_incident_relationships(session):
    company = Company(company_name="Operator A")
    vessel = Vessel(
        vessel_name="Vessel A",
        vessel_type=VesselType.DRILLING_RIG,
        imo_number="9876543",
        company=company,
    )
    incident = _incident(vessel=vessel, company=company)
    session.add(incident)
    session.commit()

    assert company.is_active is True
    assert vessel.company is company
    assert company.vessels == [vessel]
    assert vessel.incidents == [incident]
    assert company.incidents == [incident]


def test_vessel_imo_number_is_unique(session):
    for name in ("Vessel A", "Vessel B"):
        session.add(
            Vessel(
                vessel_name=name,
                vessel_type=VesselType.DRILLING_RIG,
                imo_number="1111111",
            )
        )
    with pytest.raises(IntegrityError):
        session.commit()


def test_company_name_is_unique(session):
    session.add_all([Company(company_name="Same"), Company(company_name="Same")])
    with pytest.raises(IntegrityError):
        session.commit()


@pytest.mark.parametrize(
    "lat, lon, accepted",
    [
        (Decimal("90"), Decimal("-180"), True),
        (Decimal("-90"), Decimal("180"), True),
        (Decimal("90.0000001"), Decimal("0"), False),
        (Decimal("0"), Decimal("-180.0000001"), False),
    ],
)
def test_location_coordinate_ranges(session, lat, lon, accepted):
    session.add(Location(latitude=lat, longitude=lon))
    if accepted:
        session.commit()
        assert session.query(Location).count() == 1
    else:
        with pytest.raises(IntegrityError):
            session.commit()


def _two_incidents(session):
    first, second = _incident("A"), _incident("B")
    session.add_all([first, second])
    session.commit()
    return first, second


def test_incident_link_requires_ordered_pair(session):
    first, second = _two_incidents(session)
    session.add(
        IncidentLink(
            incident_id_1=second.incident_id,
            incident_id_2=first.incident_id,
            confidence_score=Decimal("0.50"),
            match_type="date_vessel",
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()


@pytest.mark.parametrize("score", [Decimal("-0.01"), Decimal("1.01")])
def test_incident_link_confidence_lies_in_0_to_1(session, score):
    first, second = _two_incidents(session)
    session.add(
        IncidentLink(
            incident_id_1=first.incident_id,
            incident_id_2=second.incident_id,
            confidence_score=score,
            match_type="date_vessel",
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()


def test_investigation_and_personnel_attach_to_an_incident(session):
    incident = _incident()
    investigation = Investigation(
        incident=incident, lead_agency="MAIB", status="open"
    )
    person = Personnel(incident=incident, role="master", injured=True)
    session.add_all([investigation, person])
    session.commit()

    assert incident.investigations == [investigation]
    assert incident.personnel == [person]
    assert person.fatality is False


def test_deleting_an_incident_removes_its_dependent_records(session):
    """Investigation, cause and document rows cascade; personnel are kept.

    Before #2445 the investigation relationship had no ORM cascade, so the
    delete tried to set the NOT NULL investigations.incident_id to NULL and
    failed with an IntegrityError.
    """
    incident = _incident()
    session.add_all(
        [
            Investigation(incident=incident, lead_agency="MAIB"),
            Personnel(incident=incident, role="master"),
            IncidentCause(incident=incident, cause_category=CauseCategory.WEATHER),
            IncidentDocument(
                incident=incident,
                document_type="report",
                document_url="https://example.org/report.pdf",
            ),
        ]
    )
    session.commit()

    session.delete(incident)
    session.commit()

    assert session.query(Investigation).count() == 0
    assert session.query(IncidentCause).count() == 0
    assert session.query(IncidentDocument).count() == 0
    person = session.query(Personnel).one()
    assert person.incident_id is None
