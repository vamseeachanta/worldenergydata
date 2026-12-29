"""Incident matching, stored links and the correlate commands on a real database."""

import shutil
from datetime import date

import pytest
from click.testing import CliRunner
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from tests.helpers.sqlite_engine import unsynced_sqlite_engine
from worldenergydata.marine_safety.analysis.correlation import (
    IncidentDeduplicator,
    IncidentMatcher,
    MatchType,
)
from worldenergydata.marine_safety.cli_correlate import correlate
from worldenergydata.marine_safety.cli_import import import_cmd
from worldenergydata.marine_safety.constants import (
    DataSource,
    IncidentType,
    SeverityLevel,
    VesselType,
)
from worldenergydata.marine_safety.database.models import (
    Base,
    Incident,
    IncidentLink,
    Vessel,
)

DAY = date(2020, 1, 10)


def _score(first, second):
    return (
        IncidentMatcher()
        .calculate_confidence({"incident_id": 1, **first}, {"incident_id": 2, **second})
        .confidence_score
    )


SHIP = {"imo_number": "9123456", "vessel_name": "ATLANTIC STAR"}
PLACE = {"latitude": 50.0, "longitude": -5.0}


@pytest.mark.parametrize(
    "shared, dates",
    [
        (SHIP, (DAY, date(2010, 1, 10))),
        ({**SHIP, **PLACE}, (DAY, date(2010, 1, 10))),
        ({"vessel_name": "ATLANTIC STAR", **PLACE}, (DAY, date(2020, 1, 14))),
        ({}, (DAY, DAY)),
        (PLACE, (None, None)),
        (SHIP, (None, None)),
    ],
    ids=[
        "same ship, ten years apart",
        "same ship and place, ten years apart",
        "same name and place, four days apart",
        "same day only",
        "same place only",
        "same ship only",
    ],
)
def test_too_little_in_common_is_no_match(shared, dates):
    first, second = ({**shared, "incident_date": day} for day in dates)
    assert _score(first, second) == 0.0


@pytest.mark.parametrize(
    "shared, dates, expected",
    [
        (SHIP, (DAY, DAY), 1.0),
        ({"imo_number": "9123456"}, (DAY, date(2020, 1, 13)), 1.0),
        (PLACE, (DAY, DAY), 1.0),
        ({"vessel_name": "ATLANTIC STAR"}, (DAY, DAY), 1.0),
    ],
)
def test_same_event_still_matches(shared, dates, expected):
    first, second = ({**shared, "incident_date": day} for day in dates)
    assert _score(first, second) == pytest.approx(expected)


@pytest.fixture(scope="module")
def seeded_database(tmp_path_factory):
    """Create the schema and three synthetic incidents once per worker."""
    path = tmp_path_factory.mktemp("seed") / "marine.db"
    url = f"sqlite:///{path.as_posix()}"
    engine = unsynced_sqlite_engine(url)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        ship = Vessel(
            vessel_name="ATLANTIC STAR",
            imo_number="9123456",
            vessel_type=list(VesselType)[0],
        )
        for source, number, vessel in (
            (DataSource.NTSB, "N1", ship),
            (DataSource.ATSB, "A1", ship),
            (DataSource.IMO, "A1", None),
        ):
            session.add(
                Incident(
                    source_agency=source,
                    source_incident_id=number,
                    incident_date=DAY,
                    incident_type=IncidentType.COLLISION,
                    severity_level=list(SeverityLevel)[0],
                    title=number,
                    vessel=vessel,
                )
            )
        session.commit()
    engine.dispose()
    return path


@pytest.fixture
def db_url(tmp_path, seeded_database):
    """CLI commands commit changes, so each test needs a separate copy."""
    database = tmp_path / "marine.db"
    shutil.copyfile(seeded_database, database)
    return f"sqlite:///{database.as_posix()}"


@pytest.fixture
def session(db_url):
    engine = create_engine(db_url)
    with Session(engine) as session:
        yield session
    engine.dispose()


def _run(*args):
    return CliRunner().invoke(correlate, list(args), env={"COLUMNS": "200"})


def test_each_pair_is_reported_once(session):
    results = list(IncidentDeduplicator(session).find_cross_source_matches())
    assert [len(result.matches) for result in results] == [1]


def test_link_is_stored_and_not_offered_again(session):
    first, second, _ = session.query(Incident).order_by(Incident.incident_id)
    deduplicator = IncidentDeduplicator(session)
    link = deduplicator.link_incidents(
        second.incident_id, first.incident_id, MatchType.IMO, 0.95
    )
    again = deduplicator.link_incidents(
        first.incident_id, second.incident_id, MatchType.NAME, 0.5
    )
    assert again == link
    assert session.query(IncidentLink).count() == 1

    later = IncidentDeduplicator(session)
    assert list(later.find_cross_source_matches()) == []
    assert later.get_linked_incidents(first.incident_id) == [link]


def test_find_matches_command(db_url):
    result = _run("find-matches", "--db-url", db_url)
    assert result.exit_code == 0, result.output
    assert "Found 1 potential matches" in result.output
    assert "ntsb:N1" in result.output and "atsb:A1" in result.output


@pytest.mark.parametrize("option", [("--source", "imo"), ("--limit", "0")])
def test_find_matches_options_are_applied(db_url, option):
    result = _run("find-matches", "--db-url", db_url, *option)
    assert result.exit_code == 0, result.output
    assert "No matches found" in result.output


def test_find_matches_reports_a_database_failure(tmp_path):
    empty = f"sqlite:///{(tmp_path / 'empty.db').as_posix()}"
    result = _run("find-matches", "--db-url", empty)
    assert result.exit_code == 1
    assert "No matches found" not in result.output


def test_link_and_stats_commands(db_url, session):
    result = _run("link", "N1", "atsb:A1", "--db-url", db_url)
    assert result.exit_code == 0, result.output
    stored = session.query(IncidentLink).one()
    assert (stored.match_type, stored.verified) == ("manual", True)

    result = _run("stats", "--db-url", db_url)
    assert result.exit_code == 0, result.output
    assert "Total Links" in result.output and "1.00" in result.output


@pytest.mark.parametrize(
    "references, reason",
    [
        (("N1", "A1"), "not unique"),
        (("N1", "missing"), "No incident missing"),
        (("N1", "ntsb:N1"), "itself"),
    ],
)
def test_link_refuses_unclear_incidents(db_url, session, references, reason):
    result = _run("link", *references, "--db-url", db_url)
    assert result.exit_code == 1
    assert reason in result.output
    assert session.query(IncidentLink).count() == 0


def test_import_command_uses_the_given_database(db_url, session, tmp_path):
    source = tmp_path / "ntsb.csv"
    source.write_text(
        "NTSB_ID,MODE,EVENT_DATE,ACCIDENT_TYPE,VESSEL_NAME\n"
        "N2,Marine,2020-02-11,Fire,BLUE SKY\n"
    )
    for _ in range(2):
        result = CliRunner().invoke(
            import_cmd, ["ntsb", str(source), "--db-url", db_url]
        )
        assert result.exit_code == 0, result.output
    assert session.query(Incident).filter_by(source_incident_id="N2").count() == 1
