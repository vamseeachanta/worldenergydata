"""Exercise BSEE refreshes through the real duplicate check and SQLite writes."""

from datetime import datetime, timedelta
from io import BytesIO
from zipfile import ZipFile

import numpy as np
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from worldenergydata.hse.database.models import Base, HSEIncident, ViolationIncident
from worldenergydata.hse.importers.bsee_incidents_importer_url import (
    BSEEIncidentsImporterURL,
)
from worldenergydata.hse.importers.bsee_incinv_importer import BSEEIncInvImporter
from worldenergydata.hse.importers.bsee_penalties_importer_url import (
    BSEEPenaltiesImporterURL,
)

INVESTIGATIONS = "DATE_OCCURRED,MILITARY_TIME,LEASE_NUMBER,AREA_BLOCK,ACCIDENT_TYPE,PANEL_DISTRICT,STATUS"
INCS = "INC_DATE,REGION,BUS_ASC_CODE,BUS_ASC_NAME,WARNING_INCS,COMP_SHUTIN_INCS,FAC_SHUTIN_INCS"
PAID = (
    "incident_id,incident_date,operator_name,severity,penalty_amount,penalty_status\n"
)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db


@pytest.mark.parametrize(
    "importer_type,header,original,inserted,same_day,original_count",
    [
        (
            BSEEIncidentsImporterURL,
            INVESTIGATIONS,
            "1/15/2024,07:30,00001,AA 1,Injury,North,Closed",
            "1/17/2024,07:30,00001,AA 1,Injury,North,Open",
            "1/15/2024,08:30,00001,AA 1,Injury,North,Closed",
            1,
        ),
        (
            BSEEPenaltiesImporterURL,
            INCS,
            "1/15/2024,G,00012,Example,3,0,1",
            "1/17/2024,G,00012,Example,0,2,0",
            "1/15/2024,P,00012,Example,1,0,0",
            2,
        ),
    ],
)
def test_archive_refresh_keeps_event_and_category_ids(
    session,
    monkeypatch,
    importer_type,
    header,
    original,
    inserted,
    same_day,
    original_count,
):
    def refresh(*rows):
        importer = importer_type(session)
        data = BytesIO()
        with ZipFile(data, "w") as archive:
            archive.writestr(importer.processor.member, "\n".join((header, *rows)))
        monkeypatch.setattr(
            importer.scraper, "download_zip_to_memory", lambda *a, **kw: data.getvalue()
        )
        stats = importer.import_data()
        assert stats["error_count"] == 0
        return stats["imported_count"], stats["skipped_count"]

    assert refresh(original) == (original_count, 0)
    assert refresh(inserted, original) == (1, original_count)
    assert refresh(original, inserted) == (0, original_count + 1)
    incidents = session.query(HSEIncident).order_by(HSEIncident.id)
    assert [row.incident_date.day for row in incidents] == [15] * original_count + [17]
    if importer_type is BSEEPenaltiesImporterURL:
        assert [row.violation_incident.violation_type for row in incidents] == [
            "warning",
            "fac_shutin",
            "comp_shutin",
        ]
    assert refresh(same_day, original, inserted) == (1, original_count + 1)
    assert refresh(inserted, same_day, original) == (0, original_count + 2)
    assert incidents.count() == original_count + 2
    assert all(len(row.bsee_incident_id) <= 50 for row in incidents)


def test_archive_requires_zip_bytes(session):
    processor = BSEEIncidentsImporterURL(session).processor
    for bad in (
        True,
        np.bool_(True),
        np.ma.masked,
        float("nan"),
        None,
        timedelta(days=1),
        np.timedelta64(1, "ns"),
        datetime(2024, 1, 15),
        np.datetime64("2024-01-15"),
        1j,
        np.int32(1),
        "bad zip",
    ):
        with pytest.raises(TypeError, match="bytes"):
            processor.process_zip_in_memory(bad)


@pytest.mark.parametrize("route", ["file", "url"])
@pytest.mark.parametrize(
    "row,description,incident_type,suffix",
    [
        (
            b"3/28/2025,16:43,G22868,MC 300,- Pollution - Incident >$25K"
            b" - BLACK OUT\x96 DRIFT OFF- EDS,DISTRICT,Complete",
            "black out– drift off- eds",
            "spill",
            "40785469958013085",
        ),
        (
            b"2/14/2006,18:00,G12362,MP 299,- H2S,DISTRICT,Complete",
            "h2s",
            "unknown",
            "51707369353217674",
        ),
    ],
)
def test_publisher_labels_survive_both_readers(
    tmp_path, session, monkeypatch, route, row, description, incident_type, suffix
):
    table = INVESTIGATIONS.encode() + b"\n" + row + b"\n"
    if route == "file":
        local = BSEEIncInvImporter(tmp_path)
        local.file_path.parent.mkdir()
        local.file_path.write_bytes(table)
        (record,) = local.load()
    else:
        importer = BSEEIncidentsImporterURL(session)
        data = BytesIO()
        with ZipFile(data, "w") as archive:
            archive.writestr(importer.processor.member, table)
        monkeypatch.setattr(
            importer.scraper, "download_zip_to_memory", lambda *a, **kw: data.getvalue()
        )
        (record,) = importer.fetch_data()
        assert record["incident_id"].endswith("-" + suffix)
    assert description in record["description"]
    assert (record["incident_type"], record["severity"]) == (incident_type, "unknown")


@pytest.mark.parametrize(
    "row,expected",
    [
        ("5/8/2018,9:15,,GC 787,- Shutdown from Gas Release", "spill"),
        ("5/27/2009,12:00,G22620,VR 122,- Underwater gas release", "spill"),
        (
            "3/14/2026,9:36,G01241,ST 52,- Shutdown from Gas Release"
            " - Fire - Incident >$25K - Required Muster",
            "spill",
        ),
        (
            "12/15/2023,5:20,G02280,SM 130,- Shutdown from Gas Release Damaged/Disabled"
            " Safety Sys. - Fire - Incident >$25K - Structural Damage - Required Muster",
            "spill",
        ),
        ("12/4/2003,1:00,G22820,MO 862,- Loss well control/H2S release", "spill"),
        ("5/22/2000,9:00,00605,ST 86,- Release of H2S", "spill"),
        ("3/31/2006,8:45,00385,WD 29,- Crane Failure", "equipment_failure"),
        ("7/25/2005,19:30,00064,SS 114,- Crane Failure", "equipment_failure"),
        ("2/17/2006,10:00,G01142,VR 218,- Crane boom failure", "equipment_failure"),
    ],
)
def test_release_and_crane_labels_in_file_and_sqlite(
    tmp_path, session, monkeypatch, row, expected
):
    table = f"{INVESTIGATIONS}\n{row},DISTRICT,Complete\n"
    local = BSEEIncInvImporter(tmp_path)
    local.file_path.parent.mkdir()
    local.file_path.write_text(table, encoding="cp1252")
    (record,) = local.load()
    assert (record["incident_type"], record["severity"]) == (expected, "unknown")

    importer = BSEEIncidentsImporterURL(session)
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr(importer.processor.member, table)
    monkeypatch.setattr(
        importer.scraper, "download_zip_to_memory", lambda *a, **kw: data.getvalue()
    )
    assert importer.import_data()["error_count"] == 0
    incident = session.query(HSEIncident).one()
    assert (incident.incident_type, incident.severity) == (expected, "unknown")


@pytest.mark.parametrize(
    "table",
    [
        "DATE_OCCURRED\n",
        "DATE_OCCURRED,ACCIDENT_TYPE\n3/28/2025\n",
        "DATE_OCCURRED,ACCIDENT_TYPE\n3/28/2025,\n",
        "DATE_OCCURRED,ACCIDENT_TYPE\n3/28/2025,NaN\n",
        "DATE_OCCURRED,ACCIDENT_TYPE\n3/28/2025,LTA\x00bad\n",
    ],
)
def test_file_refuses_invalid_accident_type(tmp_path, table):
    importer = BSEEIncInvImporter(tmp_path)
    importer.file_path.parent.mkdir()
    importer.file_path.write_text(table)
    with pytest.raises(ValueError, match="ACCIDENT_TYPE"):
        importer.load()


@pytest.mark.parametrize(
    "rows",
    [
        '"   ",2024-01-15,Example,minor,12500,paid\n"   ",2024-01-16,Other,minor,25000,paid',
        "C1,2024-01-15,Example,minor,12500,paid\nC1,2024-01-15,Example,minor,25000,paid",
        "C1,2024-01-15,Example,minor,12500,paid\n C1 ,2024-01-16,Other,minor,12500,paid",
        "NaN,2024-01-15,Example,minor,12500,paid",
        "C1,2024-01-15,Example,minor,1_000,paid",
    ],
)
def test_invalid_or_conflicting_paid_cases_fail_before_writes(session, tmp_path, rows):
    path = tmp_path / "paid.csv"
    path.write_text(PAID + rows + "\n")
    importer = BSEEPenaltiesImporterURL(session, paid_summary_csv=path)
    with pytest.raises(ValueError, match="paid"):
        importer.import_data()
    assert session.query(HSEIncident).count() == 0
    assert session.query(ViolationIncident).count() == 0


def test_paid_case_conflict_with_prior_import_prevents_partial_writes(
    session, tmp_path
):
    path = tmp_path / "paid.csv"
    path.write_text(PAID + "C1,2024-01-15,Example,minor,12500,paid\n")
    BSEEPenaltiesImporterURL(session, paid_summary_csv=path).import_data()
    path.write_text(
        PAID
        + "C2,2024-01-16,Other,minor,25000,paid\n"
        + "C1,2024-01-15,Example,minor,0,paid\n"
    )
    with pytest.raises(ValueError, match="paid"):
        BSEEPenaltiesImporterURL(session, paid_summary_csv=path).import_data()
    assert session.query(ViolationIncident).one().penalty_amount == 12500


def test_paid_case_ids_keep_zeros_and_only_skip_equivalent_payments(session, tmp_path):
    path = tmp_path / "paid.csv"
    path.write_text(
        PAID
        + ' 001 ,2024-01-15,Example,minor,"$12,500.00",paid\n'
        + "001,2024-01-15,Example,minor,12500,paid\n"
        + "1,2024-01-16,Other,minor,25000,paid\n"
    )
    first = BSEEPenaltiesImporterURL(session, paid_summary_csv=path).import_data()
    assert (first["imported_count"], first["skipped_count"]) == (2, 1)
    again = BSEEPenaltiesImporterURL(session, paid_summary_csv=path).import_data()
    assert (again["imported_count"], again["skipped_count"]) == (0, 3)
    rows = session.query(HSEIncident).order_by(HSEIncident.id).all()
    assert [row.bsee_incident_id for row in rows] == ["001", "1"]
    assert sum(row.violation_incident.penalty_amount for row in rows) == 37500


def test_missing_operator_keys_cannot_collapse_distinct_incs(session):
    importer = BSEEPenaltiesImporterURL(session)
    for row in ("1/15/2024,G, ,Example,1,0,0", "1/15/2024,,00012,Example,1,0,0"):
        data = BytesIO()
        with ZipFile(data, "w") as archive:
            archive.writestr(importer.processor.member, INCS + "\n" + row)
        with pytest.raises(ValueError, match="INC"):
            importer.processor.process_zip_in_memory(data.getvalue())


@pytest.mark.parametrize(
    "field,extra",
    [
        ("penalty_amount", "25000"),
        ("incident_id", "C2"),
        ("incident_date", "2024-01-16"),
        ("operator_name", "Other"),
        ("severity", "recordable"),
        ("penalty_status", "proposed"),
    ],
)
def test_duplicate_paid_header_rejected_before_writes(session, tmp_path, field, extra):
    header = PAID.strip().split(",")
    values = ["C1", "2024-01-15", "Example", "minor", "12500", "paid"]
    index = header.index(field) + 1
    header.insert(index, f'"{field}"')
    values.insert(index, extra)
    path = tmp_path / "paid.csv"
    path.write_text(",".join(header) + "\n" + ",".join(values) + "\n")
    with pytest.raises(ValueError, match="paid"):
        BSEEPenaltiesImporterURL(session, paid_summary_csv=path).import_data()
    assert session.query(HSEIncident).count() == 0
    assert session.query(ViolationIncident).count() == 0


def test_paid_summary_requires_unambiguous_columns(session, tmp_path):
    path = tmp_path / "paid.csv"
    row = "C1,2024-01-15,Example,minor,12500,paid\n"
    for text in (
        PAID.replace("penalty_amount,", "") + row.replace("12500,", ""),
        PAID + row.replace("12500", "NaN"),
        PAID + row + row.replace("12500", ""),
        PAID.replace("penalty_amount", "penalty_amount, penalty_amount ")
        + row.replace("12500", "12500,25000"),
        PAID + "extra," + row,
        PAID + row.replace("paid", '"paid'),
    ):
        path.write_text(text)
        with pytest.raises(ValueError, match="paid"):
            BSEEPenaltiesImporterURL(session, paid_summary_csv=path).import_data()
        assert session.query(HSEIncident).count() == 0


def test_investigation_classification_in_sqlite(session, monkeypatch):
    importer = BSEEIncidentsImporterURL(session)
    data = BytesIO()
    rows = [
        "5/2/2026,2:15,G03520,WC 498,- RW/JT (1-3 days) - Required Evacuation,DISTRICT,Complete",
        "5/24/2026,11:38,G01315,MP 298,- Fire,DISTRICT,Complete",
        "1/17/2013,18:05,G26519,HI A119,- Spill,DISTRICT,Complete",
        "8/3/2026,1:16,G19545,KC 291,- LTA (>3 days) - Required Evacuation,DISTRICT,Complete",
        "1/1/2024,7:00,00001,AA 1,- Crane - LTA (1-3 days),DISTRICT,Complete",
        "1/2/2024,7:00,00001,AA 1,- LTA - Lifting Device,DISTRICT,Complete",
        "1/3/2024,7:00,00001,AA 1,- Crane - Voltage,DISTRICT,Complete",
        "1/4/2024,7:00,00001,AA 1,- LTA - Fatality,DISTRICT,Complete",
        "3/9/2001,23:30,G05863,MC 687,- FATALITY-USCG jurisdiction,DISTRICT,Complete",
        "8/22/2012,8:30,G02279,SM 106,- RW/JT (1-3 days) - Required Evacuation"
        " - Required evacuation-LTA>3days,DISTRICT,Complete",
        "2/10/2017,2:23,G24194,GC 859,- Required Evacuation,DISTRICT,Complete",
        "10/23/2008,17:30,G02280,SM 130,- Required Evacuation - Injury to person,DISTRICT,Complete",
    ]
    with ZipFile(data, "w") as archive:
        archive.writestr(importer.processor.member, "\n".join([INVESTIGATIONS, *rows]))
    monkeypatch.setattr(
        importer.scraper, "download_zip_to_memory", lambda *a, **kw: data.getvalue()
    )
    assert importer.import_data()["error_count"] == 0
    incidents = session.query(HSEIncident).order_by(HSEIncident.id)
    assert [(row.incident_type, row.severity) for row in incidents] == [
        ("injury", "recordable"),
        ("unknown", "unknown"),
        ("spill", "unknown"),
        ("injury", "lost_time"),
        ("injury", "lost_time"),
        ("injury", "lost_time"),
        ("unknown", "unknown"),
        ("injury", "fatality"),
        ("injury", "fatality"),
        ("injury", "lost_time"),
        ("injury", "unknown"),
        ("injury", "unknown"),
    ]
