"""Tests for counts and row selection in the EPA TRI importer."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from worldenergydata.hse.database.models import Base, ToxicRelease
from worldenergydata.hse.importers.epa_tri_importer import EPATRIImporter

HEADER = "TRIFD,FACILITY NAME,CHEMICAL,YEAR"


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as active:
        yield active
    engine.dispose()


def _write(path, *rows):
    path.write_text("\n".join([HEADER, *rows]) + "\n", encoding="utf-8")
    return path


def _stats(imported, skipped, errors):
    return {
        "imported_count": imported,
        "skipped_count": skipped,
        "error_count": errors,
        "total_records": imported + skipped + errors,
    }


def test_directory_counts_each_row_once(session, tmp_path):
    _write(
        tmp_path / "tri_basic_2020.csv",
        "F1,Plant,Benzene,2020",
        "F1,Plant,Toluene,2020",
    )
    _write(
        tmp_path / "tri_basic_2021.csv",
        "F1,Plant,Benzene,2021",
        "F1,Plant,Benzene,2020",  # already imported from the first file
    )
    _write(tmp_path / "tri_basic_2022.csv", "F1,Plant,Benzene,unknown")

    stats = EPATRIImporter(session).import_directory(tmp_path)

    assert stats == _stats(imported=3, skipped=1, errors=1)
    assert session.query(ToxicRelease).count() == 3


def test_second_file_reports_only_its_own_rows(session, tmp_path):
    importer = EPATRIImporter(session)
    importer.import_file(_write(tmp_path / "a.csv", "F1,Plant,Benzene,2020"))
    second = importer.import_file(_write(tmp_path / "b.csv", "F1,Plant,Benzene,2021"))
    assert second == _stats(imported=1, skipped=0, errors=0)
    assert importer.imported_count == 2  # the running total


@pytest.mark.parametrize("batch_size", [1, 500])
def test_repeated_key_is_skipped_for_any_batch_size(session, tmp_path, batch_size):
    path = _write(tmp_path / "a.csv", "F1,Plant,Benzene,2020", "F1,Plant,Benzene,2020")
    stats = EPATRIImporter(session, batch_size=batch_size).import_file(path)
    assert stats == _stats(imported=1, skipped=1, errors=0)
    assert session.query(ToxicRelease).count() == 1


@pytest.mark.parametrize(
    "row",
    [
        ",Plant,Benzene,2020",
        "F1,,Benzene,2020",
        "F1,Plant,,2020",
        "F1,Plant,Benzene,",
        "F1,Plant,Benzene,inf",
    ],
)
def test_row_without_a_required_value_is_an_error(session, tmp_path, row):
    stats = EPATRIImporter(session).import_file(_write(tmp_path / "a.csv", row))
    assert stats == _stats(imported=0, skipped=0, errors=1)
    assert session.query(ToxicRelease).count() == 0


# --- Column disposition (issue #366): no source column is dropped silently ---


def test_column_disposition_names_every_source_column():
    from worldenergydata.hse.importers.epa_tri_importer import column_disposition

    columns = [
        "TRIFD",
        "Facility Name",
        "ON-SITE RELEASE TOTAL",
        "TOTAL ON- AND OFF-SITE RELEASES",
        "CHEMICAL",
        "YEAR",
        "PARENT CO NAME",
        "CARCINOGEN",
    ]
    report = column_disposition(columns)

    assert report["stored"] == {
        "TRIFD": "tri_facility_id",
        "Facility Name": "facility_name",
        "ON-SITE RELEASE TOTAL": "total_releases_pounds",
        "CHEMICAL": "chemical_name",
        "YEAR": "reporting_year",
    }
    # The off-site-inclusive total is a different quantity; it is reported,
    # not merged into the on-site figure.
    assert report["shadowed"] == {
        "TOTAL ON- AND OFF-SITE RELEASES": "total_releases_pounds"
    }
    assert report["unmapped"] == ["PARENT CO NAME", "CARCINOGEN"]
    accounted = (
        set(report["stored"]) | set(report["shadowed"]) | set(report["unmapped"])
    )
    assert accounted == set(columns)


def test_import_records_and_warns_about_columns_not_stored(session, tmp_path, caplog):
    path = tmp_path / "tri_basic_2020.csv"
    path.write_text(
        "TRIFD,FACILITY NAME,CHEMICAL,YEAR,ON-SITE RELEASE TOTAL,"
        "TOTAL ON- AND OFF-SITE RELEASES,CARCINOGEN\n"
        "F1,Plant,Benzene,2020,10,25,YES\n",
        encoding="utf-8",
    )
    importer = EPATRIImporter(session)
    with caplog.at_level("WARNING"):
        stats = importer.import_file(path)

    assert stats == _stats(imported=1, skipped=0, errors=0)
    report = importer.column_reports["tri_basic_2020.csv"]
    assert report["unmapped"] == ["CARCINOGEN"]
    assert report["shadowed"] == {
        "TOTAL ON- AND OFF-SITE RELEASES": "total_releases_pounds"
    }
    assert "CARCINOGEN" in caplog.text
    # The first matching column fills the field, as before; values unchanged.
    assert session.query(ToxicRelease).one().total_releases_pounds == 10.0


def test_fully_mapped_header_logs_no_warning(session, tmp_path, caplog):
    path = _write(tmp_path / "tri_basic_2021.csv", "F1,Plant,Benzene,2021")
    importer = EPATRIImporter(session)
    with caplog.at_level("WARNING"):
        importer.import_file(path)
    report = importer.column_reports["tri_basic_2021.csv"]
    assert report["unmapped"] == [] and report["shadowed"] == {}
    assert "not stored" not in caplog.text


@pytest.mark.parametrize(
    "later,value", [("Total Releases", "25"), (" TOTAL RELEASES ", "")]
)
def test_normalized_header_collision_stores_reported_column(
    session, tmp_path, later, value
):
    path = tmp_path / "tri.csv"
    path.write_text(
        f"{HEADER},TOTAL RELEASES,{later}\nF1,Plant,Benzene,2020,10,{value}\n",
        encoding="utf-8",
    )
    importer = EPATRIImporter(session)
    importer.import_file(path)
    report = importer.column_reports[path.name]
    assert report["stored"]["TOTAL RELEASES"] == "total_releases_pounds"
    assert report["shadowed"] == {later: "total_releases_pounds"}
    assert session.query(ToxicRelease).one().total_releases_pounds == 10.0
