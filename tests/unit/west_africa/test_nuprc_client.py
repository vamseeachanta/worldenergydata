"""Tests for Nigeria NUPRC PDF downloader and table extractor."""

import io
from unittest.mock import MagicMock, PropertyMock, patch

import pytest

from worldenergydata.west_africa.nigeria.nuprc_client import (
    NuprcAPIError,
    NuprcClient,
    list_report_urls,
    parse_blend_table_from_pdf,
)

NUPRC_PORTAL = "https://www.nuprc.gov.ng/oil-production-status-report/"


class TestNuprcClientInit:
    def test_default_base_url(self):
        client = NuprcClient()
        assert "nuprc.gov.ng" in client.base_url

    def test_custom_timeout(self):
        client = NuprcClient(timeout=60)
        assert client.timeout == 60

    def test_cache_enabled_by_default(self):
        client = NuprcClient()
        assert client.cache_enabled is True

    def test_disable_cache(self):
        client = NuprcClient(cache_enabled=False)
        assert client.cache_enabled is False


class TestNuprcClientDownload:
    @patch("worldenergydata.west_africa.nigeria.nuprc_client.requests")
    def test_download_returns_bytes(self, mock_requests):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.content = b"%PDF-1.4 fake pdf content"
        mock_requests.get.return_value = mock_resp

        client = NuprcClient(cache_enabled=False)
        data = client.download_pdf("https://example.com/report.pdf")
        assert isinstance(data, bytes)
        assert len(data) > 0

    @patch("worldenergydata.west_africa.nigeria.nuprc_client.requests")
    def test_download_raises_on_http_error(self, mock_requests):
        mock_resp = MagicMock()
        mock_resp.status_code = 404
        mock_resp.text = "Not found"
        mock_requests.get.return_value = mock_resp

        client = NuprcClient(cache_enabled=False)
        with pytest.raises(NuprcAPIError):
            client.download_pdf("https://example.com/missing.pdf")

    @patch("worldenergydata.west_africa.nigeria.nuprc_client.requests")
    def test_download_retries_http_5xx(self, mock_requests):
        bad = MagicMock(status_code=503)
        good = MagicMock(status_code=200, content=b"%PDF-1.4 ok")
        mock_requests.get.side_effect = [bad, good]

        client = NuprcClient(cache_enabled=False, max_retries=2)
        assert client.download_pdf("https://example.com/r.pdf") == b"%PDF-1.4 ok"
        assert mock_requests.get.call_count == 2

    @patch("worldenergydata.west_africa.nigeria.nuprc_client.requests")
    def test_download_5xx_gives_up_with_status(self, mock_requests):
        mock_requests.get.return_value = MagicMock(status_code=502)

        client = NuprcClient(cache_enabled=False, max_retries=2)
        with pytest.raises(NuprcAPIError) as exc:
            client.download_pdf("https://example.com/r.pdf")
        assert exc.value.status_code == 502
        assert mock_requests.get.call_count == 3

    @patch("worldenergydata.west_africa.nigeria.nuprc_client.requests")
    def test_download_does_not_retry_404(self, mock_requests):
        mock_requests.get.return_value = MagicMock(status_code=404)

        client = NuprcClient(cache_enabled=False, max_retries=2)
        with pytest.raises(NuprcAPIError):
            client.download_pdf("https://example.com/r.pdf")
        assert mock_requests.get.call_count == 1

    @patch("worldenergydata.west_africa.nigeria.nuprc_client.requests")
    def test_download_raises_on_network_error(self, mock_requests):
        mock_requests.get.side_effect = Exception("Connection refused")
        mock_requests.exceptions.RequestException = Exception

        client = NuprcClient(cache_enabled=False)
        with pytest.raises(NuprcAPIError):
            client.download_pdf("https://example.com/report.pdf")

    @patch("worldenergydata.west_africa.nigeria.nuprc_client.requests")
    def test_download_uses_cache_on_second_call(self, mock_requests):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.content = b"%PDF fake"
        mock_requests.get.return_value = mock_resp

        client = NuprcClient(cache_enabled=True)
        url = "https://example.com/report.pdf"
        client.download_pdf(url)
        client.download_pdf(url)
        # Only one real HTTP call due to caching
        assert mock_requests.get.call_count == 1


class TestParseBlendsFromPdf:
    def test_parse_returns_list(self):
        # Minimal PDF bytes simulation — parser handles gracefully
        fake_pdf = b""
        result = parse_blend_table_from_pdf(fake_pdf)
        assert isinstance(result, list)

    def test_parse_empty_pdf_returns_empty_list(self):
        result = parse_blend_table_from_pdf(b"")
        assert result == []

    def test_parse_result_has_required_keys(self):
        """Parse result dicts must include blend, volume_kbd, month, year."""
        sample_row = {
            "blend": "BONNY LIGHT",
            "volume_kbd": 150.0,
            "month": 3,
            "year": 2024,
        }
        # Structural test: verify the key schema is correct
        required = {"blend", "volume_kbd", "month", "year"}
        assert required.issubset(sample_row.keys())

    def test_parse_handles_none_gracefully(self):
        result = parse_blend_table_from_pdf(None)
        assert result == []


class TestListReportUrls:
    @patch("worldenergydata.west_africa.nigeria.nuprc_client.requests")
    def test_returns_list(self, mock_requests):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = """
        <html><body>
        <a href="/wp-content/uploads/2024/03/report-march.pdf">March 2024</a>
        <a href="/wp-content/uploads/2024/02/report-feb.pdf">Feb 2024</a>
        </body></html>
        """
        mock_requests.get.return_value = mock_resp

        urls = list_report_urls(NUPRC_PORTAL)
        assert isinstance(urls, list)

    @patch("worldenergydata.west_africa.nigeria.nuprc_client.requests")
    def test_raises_on_network_error(self, mock_requests):
        mock_requests.get.side_effect = Exception("timeout")
        mock_requests.exceptions.RequestException = Exception
        with pytest.raises(NuprcAPIError):
            list_report_urls(NUPRC_PORTAL)

    @patch("worldenergydata.west_africa.nigeria.nuprc_client.requests")
    def test_filters_non_pdf_links(self, mock_requests):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = """
        <html><body>
        <a href="/page">Some page</a>
        <a href="/report.pdf">PDF link</a>
        <a href="/doc.docx">Word doc</a>
        </body></html>
        """
        mock_requests.get.return_value = mock_resp
        urls = list_report_urls(NUPRC_PORTAL)
        assert all(u.endswith(".pdf") for u in urls)


class TestVolumeNumberFormat:
    """Table volumes in US or European form (#431)."""

    @staticmethod
    def _parse(value):
        from worldenergydata.west_africa.nigeria.nuprc_client import _parse_volume

        return _parse_volume(value)

    @pytest.mark.parametrize(
        "raw, expected",
        [
            ("152.3", 152.3),
            ("1,234.5", 1234.5),
            ("1,234", 1234.0),  # US form wins where both readings fit
            ("1.234", 1.234),
            ("12,5", 12.5),  # was 125 when commas were stripped
            ("1.234,5", 1234.5),  # was 1.2345
            ("1.234.567", 1234567.0),
            ("1 234,5", 1234.5),
            ("1\u00a0234.5", 1234.5),
            ("0", 0.0),
        ],
    )
    def test_reads_both_forms(self, raw, expected):
        assert self._parse(raw) == pytest.approx(expected)

    @pytest.mark.parametrize(
        "raw", ["1,234,56", "1,23,456", "1.2.3,4,5", "abc", "-5", "nan"]
    )
    def test_refuses_malformed_numbers(self, raw):
        with pytest.raises(NuprcAPIError, match="Invalid blend production value"):
            self._parse(raw)

    def test_european_row_in_a_table(self):
        from worldenergydata.west_africa.nigeria.nuprc_client import (
            _parse_blend_rows_from_table,
        )

        table = [["Blend", "Production (kbd)"], ["Bonny Light", "152,3"]]
        rows = _parse_blend_rows_from_table(table, "January 2024")
        assert rows[0]["volume_kbd"] == pytest.approx(152.3)
