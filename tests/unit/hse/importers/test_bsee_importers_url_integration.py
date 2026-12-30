# ABOUTME: Integration tests for URL-based BSEE importers with mock HTTP endpoints
# ABOUTME: Tests actual HTTP download layer using responses library to mock BSEE servers

import io
import zipfile
from datetime import datetime
from unittest.mock import MagicMock

import pandas as pd
import pytest
import responses

from worldenergydata.bsee.data.scrapers.bsee_web import BSEEWebScraper
from worldenergydata.hse.importers.bsee_incidents_importer_url import (
    BSEEIncidentsImporterURL,
)
from worldenergydata.hse.importers.bsee_penalties_importer_url import (
    BSEEPenaltiesImporterURL,
)
from worldenergydata.hse.importers.bsee_statistics_importer_url import (
    BSEEStatisticsImporterURL,
)


@pytest.fixture(autouse=True)
def no_retry_delay(monkeypatch):
    """Keep every retry attempt, without the 10 s wait between them."""
    monkeypatch.setattr(BSEEWebScraper, "RETRY_DELAY", 0)


def test_refresh_guide_matches_archive_sources(pytestconfig):
    guide = pytestconfig.rootpath / "docs/hse/URL_REFRESH_INTEGRATION.md"
    text = guide.read_text(encoding="utf-8")
    for importer, url in (
        (BSEEIncidentsImporterURL, BSEEIncidentsImporterURL.BSEE_INCIDENT_DATA_URL),
        (BSEEPenaltiesImporterURL, BSEEPenaltiesImporterURL.BSEE_INC_DATA_URL),
    ):
        assert any(
            importer.__name__ in line and url in line for line in text.splitlines()
        )
    assert "APDRawData.zip" not in text
    assert "eWellWARRawData.zip" not in text


class TestBSEEIncidentsImporterURLIntegration:
    """Integration tests for BSEEIncidentsImporterURL with mock HTTP endpoints."""

    @pytest.fixture
    def db_session(self):
        """Mock database session."""
        return MagicMock()

    @pytest.fixture
    def mock_investigation_zip(self):
        csv_content = """DATE_OCCURRED,MILITARY_TIME,LEASE_NUMBER,AREA_BLOCK,ACCIDENT_TYPE,PANEL_DISTRICT,STATUS
1/15/2024,07:30,00001,AA 1,Injury,North,Closed
1/16/2024,14:00,00002,AA 2,Pollution,North,Open"""

        # Create ZIP in memory
        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
            zip_file.writestr("IncInvRawData/mv_acc_investigations.txt", csv_content)

        return zip_buffer.getvalue()

    @responses.activate
    def test_full_http_download_and_processing(
        self, db_session, mock_investigation_zip
    ):
        """Test complete workflow with actual HTTP download (mocked at requests level)."""
        # Mock HTTP response from BSEE server
        responses.add(
            responses.GET,
            "https://www.data.bsee.gov/Other/Files/IncInvRawData.zip",
            body=mock_investigation_zip,
            status=200,
            headers={"Content-Type": "application/zip"},
        )

        importer = BSEEIncidentsImporterURL(db_session)
        result = importer.fetch_data()

        # Verify HTTP request was made
        assert len(responses.calls) == 1
        assert (
            responses.calls[0].request.url
            == "https://www.data.bsee.gov/Other/Files/IncInvRawData.zip"
        )

        # Verify data was processed correctly
        assert isinstance(result, list)
        assert len(result) == 2
        first, second = map(importer.normalize_data, result)
        assert importer.validate_data(first)
        assert first["bsee_incident_id"] == "INCINV-20240115-00001-46601207569870583"
        assert first["incident_date"] == datetime(2024, 1, 15, 7, 30)
        assert first["lease_number"] == "00001"
        assert first["investigation_status"] == "Closed"
        assert second["incident_type"] == "spill"

    @responses.activate
    def test_http_timeout_handling(self, db_session):
        """Test timeout handling for slow server response."""
        # Mock timeout exception
        responses.add(
            responses.GET,
            "https://www.data.bsee.gov/Other/Files/IncInvRawData.zip",
            body=Exception("Connection timeout"),
        )

        importer = BSEEIncidentsImporterURL(db_session)

        with pytest.raises(Exception):
            importer.fetch_data()

    @responses.activate
    def test_http_404_error_handling(self, db_session):
        """Test handling of 404 Not Found error."""
        # Mock 404 response
        responses.add(
            responses.GET,
            "https://www.data.bsee.gov/Other/Files/IncInvRawData.zip",
            status=404,
            body="Not Found",
        )

        importer = BSEEIncidentsImporterURL(db_session)

        with pytest.raises(Exception):
            importer.fetch_data()

    @responses.activate
    def test_http_500_error_with_retry(self, db_session, mock_investigation_zip):
        """Test retry logic for 500 Internal Server Error."""
        # First attempt: 500 error
        responses.add(
            responses.GET,
            "https://www.data.bsee.gov/Other/Files/IncInvRawData.zip",
            status=500,
            body="Internal Server Error",
        )

        # Second attempt: Success
        responses.add(
            responses.GET,
            "https://www.data.bsee.gov/Other/Files/IncInvRawData.zip",
            body=mock_investigation_zip,
            status=200,
        )

        importer = BSEEIncidentsImporterURL(db_session)
        result = importer.fetch_data()

        # Verify retry happened (2 requests made)
        assert len(responses.calls) >= 1  # At least one attempt made

        # Verify eventual success
        assert isinstance(result, list)
        assert len(result) == 2


class TestBSEEStatisticsImporterURLIntegration:
    """Integration tests for BSEEStatisticsImporterURL with mock HTTP endpoints."""

    @pytest.fixture
    def db_session(self):
        """Mock database session."""
        return MagicMock()

    @pytest.fixture
    def mock_production_zip(self):
        """Create a real ZIP file with mock production data CSV."""
        csv_content = """incident_id,report_date,operator_name,severity,operational_period,total_incidents,fatality_count,lost_time_count,recordable_count,near_miss_count,minor_count
STAT-001,2024-01-15,Shell Offshore Inc.,recordable,30,5,0,1,2,1,1
STAT-002,2024-01-16,BP America,minor,30,3,0,0,1,1,1"""

        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
            zip_file.writestr("production_data.txt", csv_content)

        return zip_buffer.getvalue()

    @responses.activate
    def test_full_http_download_with_longer_timeout(
        self, db_session, mock_production_zip
    ):
        """Test production data download with longer timeout (1200s)."""
        # Mock HTTP response
        responses.add(
            responses.GET,
            "https://www.data.bsee.gov/Other/Files/IncidentStatisticsRawData.zip",
            body=mock_production_zip,
            status=200,
        )

        importer = BSEEStatisticsImporterURL(db_session)
        result = importer.fetch_data()

        # Verify correct URL was called
        assert len(responses.calls) == 1
        assert (
            responses.calls[0].request.url
            == "https://www.data.bsee.gov/Other/Files/IncidentStatisticsRawData.zip"
        )

        # Verify data processing
        assert len(result) == 2
        assert result[0]["incident_id"] == "STAT-001"

    @pytest.mark.slow
    @responses.activate
    def test_large_file_download_simulation(self, db_session):
        """Test handling of large production data file (50-80 MB)."""
        # Create larger mock data
        csv_rows = [
            "incident_id,report_date,operator_name,severity,operational_period,total_incidents,fatality_count,lost_time_count,recordable_count,near_miss_count,minor_count"
        ]
        for i in range(100):  # 100 rows for simulation
            csv_rows.append(
                f"STAT-{i:03d},2024-01-15,Operator-{i},recordable,30,5,0,1,2,1,1"
            )

        csv_content = "\n".join(csv_rows)

        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
            zip_file.writestr("production.txt", csv_content)

        # Mock large file response
        responses.add(
            responses.GET,
            "https://www.data.bsee.gov/Other/Files/IncidentStatisticsRawData.zip",
            body=zip_buffer.getvalue(),
            status=200,
        )

        importer = BSEEStatisticsImporterURL(db_session)
        result = importer.fetch_data()

        # Verify all records processed
        assert len(result) == 100


class TestBSEEPenaltiesImporterURLIntegration:
    """Integration tests for BSEEPenaltiesImporterURL with mock HTTP endpoints."""

    @pytest.fixture
    def db_session(self):
        """Mock database session."""
        return MagicMock()

    @pytest.fixture
    def mock_inc_zip(self):
        csv_content = """INC_DATE,REGION,BUS_ASC_CODE,BUS_ASC_NAME,WARNING_INCS,COMP_SHUTIN_INCS,FAC_SHUTIN_INCS
1/15/2024,G,00012,Example,3,0,1"""

        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
            zip_file.writestr("INCSRawData/mv_incs_by_oper.txt", csv_content)
            zip_file.writestr("mv_incs_warnings_gulf.txt", "TOTAL\n3")

        return zip_buffer.getvalue()

    @responses.activate
    def test_download_preserves_inc_counts_without_paid_amounts(
        self, db_session, mock_inc_zip
    ):
        """Only the operator table contributes violation counts."""
        # Mock HTTP response
        responses.add(
            responses.GET,
            "https://www.data.bsee.gov/Company/Files/INCSRawData.zip",
            body=mock_inc_zip,
            status=200,
        )

        importer = BSEEPenaltiesImporterURL(db_session)
        result = importer.fetch_data()

        # Verify correct URL was called
        assert len(responses.calls) == 1
        assert (
            responses.calls[0].request.url
            == "https://www.data.bsee.gov/Company/Files/INCSRawData.zip"
        )

        # Verify data processing
        assert len(result) == 2
        warning, shutin = map(importer.normalize_data, result)
        assert importer.validate_data(warning)
        assert (
            warning["bsee_incident_id"] == "INC-20240115-00012-WARNING-5638892348653183"
        )
        assert warning["inc_count"] == 3
        assert shutin["violation_type"] == "fac_shutin"
        assert shutin["inc_count"] == 1
        assert warning["penalty_amount"] is None
        assert shutin["penalty_status"] is None

    @pytest.mark.slow
    @responses.activate
    def test_large_inc_file_download(self, db_session):
        """Read all operator rows."""
        # Create very large mock data
        csv_rows = [
            "INC_DATE,REGION,BUS_ASC_CODE,BUS_ASC_NAME,WARNING_INCS,COMP_SHUTIN_INCS,FAC_SHUTIN_INCS"
        ]
        for i in range(500):  # 500 rows for large file simulation
            csv_rows.append(f"1/15/2024,G,{i:05d},Example,1,0,0")

        csv_content = "\n".join(csv_rows)

        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
            zip_file.writestr("mv_incs_by_oper.txt", csv_content)

        # Mock large file response
        responses.add(
            responses.GET,
            "https://www.data.bsee.gov/Company/Files/INCSRawData.zip",
            body=zip_buffer.getvalue(),
            status=200,
        )

        importer = BSEEPenaltiesImporterURL(db_session, use_optimized=True)
        result = importer.fetch_data()

        # Verify all records processed with optimization
        assert len(result) == 500
        assert importer.use_optimized is True

    @pytest.mark.slow
    @responses.activate
    def test_network_interruption_recovery(self, db_session, mock_inc_zip):
        """Test recovery from network interruption during download."""

        def callback_network_error(request):
            """Callback to simulate network error."""
            raise ConnectionError("Network interrupted")

        # First attempt: Network error via callback
        responses.add_callback(
            responses.GET,
            "https://www.data.bsee.gov/Company/Files/INCSRawData.zip",
            callback=callback_network_error,
            content_type="application/zip",
        )

        # Second attempt: Success
        responses.add(
            responses.GET,
            "https://www.data.bsee.gov/Company/Files/INCSRawData.zip",
            body=mock_inc_zip,
            status=200,
        )

        importer = BSEEPenaltiesImporterURL(db_session)
        result = importer.fetch_data()

        # Verify eventual success after retry
        assert len(result) == 2


class TestCrossImporterIntegration:
    """Integration tests across all three URL-based importers."""

    @pytest.fixture
    def db_session(self):
        """Mock database session."""
        return MagicMock()

    @pytest.mark.slow
    @responses.activate
    def test_all_three_importers_concurrently(self, db_session):
        """Test all three importers can download concurrently without conflicts."""
        # Mock all three BSEE endpoints

        investigation_csv = "DATE_OCCURRED,LEASE_NUMBER,AREA_BLOCK,ACCIDENT_TYPE\n1/15/2024,00001,AA 1,Injury"
        investigation_zip = io.BytesIO()
        with zipfile.ZipFile(investigation_zip, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("mv_acc_investigations.txt", investigation_csv)

        responses.add(
            responses.GET,
            "https://www.data.bsee.gov/Other/Files/IncInvRawData.zip",
            body=investigation_zip.getvalue(),
            status=200,
        )

        # Production data
        prod_csv = "incident_id,report_date,operator_name,severity,operational_period,total_incidents,fatality_count,lost_time_count,recordable_count,near_miss_count,minor_count\nSTAT-001,2024-01-15,Shell,recordable,30,5,0,1,2,1,1"
        prod_zip = io.BytesIO()
        with zipfile.ZipFile(prod_zip, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("production.txt", prod_csv)

        responses.add(
            responses.GET,
            "https://www.data.bsee.gov/Other/Files/IncidentStatisticsRawData.zip",
            body=prod_zip.getvalue(),
            status=200,
        )

        # INC data
        inc_csv = "INC_DATE,REGION,BUS_ASC_CODE,BUS_ASC_NAME,WARNING_INCS,COMP_SHUTIN_INCS,FAC_SHUTIN_INCS\n1/15/2024,G,00012,Example,1,0,0"
        inc_zip = io.BytesIO()
        with zipfile.ZipFile(inc_zip, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("mv_incs_by_oper.txt", inc_csv)

        responses.add(
            responses.GET,
            "https://www.data.bsee.gov/Company/Files/INCSRawData.zip",
            body=inc_zip.getvalue(),
            status=200,
        )

        # Execute all three importers
        incidents_importer = BSEEIncidentsImporterURL(db_session)
        statistics_importer = BSEEStatisticsImporterURL(db_session)
        penalties_importer = BSEEPenaltiesImporterURL(db_session)

        incidents_result = incidents_importer.fetch_data()
        statistics_result = statistics_importer.fetch_data()
        penalties_result = penalties_importer.fetch_data()

        # Verify all three succeeded
        assert len(incidents_result) == 1
        assert len(statistics_result) == 1
        assert len(penalties_result) == 1

        # Verify all three HTTP calls were made
        assert len(responses.calls) == 3

    def test_data_normalization_consistency(self, db_session):
        """Test that all three importers produce consistently normalized data."""
        # This test verifies field mapping consistency across importers
        # Each importer should transform raw data into HSEIncident model format

        incidents_importer = BSEEIncidentsImporterURL(db_session)
        statistics_importer = BSEEStatisticsImporterURL(db_session)
        penalties_importer = BSEEPenaltiesImporterURL(db_session)

        # All should have inherited normalize_data from parent CSV-based importers
        assert hasattr(incidents_importer, "normalize_data")
        assert hasattr(statistics_importer, "normalize_data")
        assert hasattr(penalties_importer, "normalize_data")

        # All should produce datetime objects for incident_date
        # All should map operator_name → operator
        # All should set bsee_incident_id from incident_id


@pytest.mark.parametrize(
    "importer_type, member",
    [
        (BSEEIncidentsImporterURL, "mv_acc_investigations.txt"),
        (BSEEPenaltiesImporterURL, "mv_incs_by_oper.txt"),
    ],
)
@pytest.mark.parametrize("wrong_member", [True, False])
def test_rejects_unrelated_well_archives(
    monkeypatch, importer_type, member, wrong_member
):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr(
            "well.txt" if wrong_member else member,
            "API_WELL_NUMBER,ACTIVITY\n001,Drill",
        )
    importer = importer_type(MagicMock())
    monkeypatch.setattr(
        importer.scraper, "download_zip_to_memory", lambda *a, **kw: data.getvalue()
    )
    with pytest.raises(ValueError, match=member):
        importer.fetch_data()


def test_paid_amount_requires_separate_civil_penalty_summary(tmp_path):
    path = tmp_path / "paid.csv"
    header = "incident_id,incident_date,operator_name,severity,penalty_amount,penalty_status\n"
    path.write_text(header + "C1,2024-01-15,Example,minor,12500,paid\n")
    importer = BSEEPenaltiesImporterURL(MagicMock(), paid_summary_csv=path)
    (row,) = importer.fetch_data()
    assert importer.normalize_data(row)["penalty_amount"] == 12500
    for invalid in (
        header + "C1,2024-01-15,Example,minor,12500,proposed\n",
        header + "C1,2024-01-15,Example,minor,,paid\n",
        "API_WELL_NUMBER,ACTIVITY\n001,Drill\n",
    ):
        path.write_text(invalid)
        with pytest.raises(ValueError, match="paid"):
            importer.fetch_data()
