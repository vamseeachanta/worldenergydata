"""USCG marine casualty scraper, tested through its public methods.

The supported interface is ``scrape()``, ``get_statistics()`` and
``export_to_json()`` (issue #2447). Earlier tests called ``fetch_page``,
``parse_incident_html``, ``scrape_incidents``, ``download_pdf``,
``extract_pdf_text`` and ``parse_pdf_metadata``, which the class never had.

No test reaches the network: the scraper's HTTP session and ``pdfplumber.open``
are replaced by stubs that serve the pages below. Every expected value is read
off those pages by hand, not computed by the code under test.
"""

import json
from datetime import datetime
from pathlib import Path

import pytest
import requests

from worldenergydata.marine_safety.scrapers import uscg_scraper
from worldenergydata.marine_safety.scrapers.uscg_scraper import (
    USCGMarineCasualtyScraper,
)

LISTING_URL = USCGMarineCasualtyScraper.CASUALTY_REPORTS_URL
BASE = USCGMarineCasualtyScraper.BASE_URL

HTML_REPORT = f"{BASE}/reports/investigation-1234"
PDF_REPORT = f"{BASE}/docs/report_5678.pdf"

HTML_PAGE = b"""
<html><body>
  <h1>Marine casualty investigation</h1>
  <p>Date of incident: 01/15/2024</p>
  <p>The two vessels were in a collision in the Houston Ship Channel at night.</p>
</body></html>
"""

PDF_TEXT = (
    "Report of investigation\n"
    "Incident occurred 03/02/2023 when the vessel ran aground.\n"
    "Vessel: SEA SPIRIT\n"
    "There were 2 fatalities and 3 injuries.\n"
    "Summary: The vessel grounding followed a loss of propulsion.\n\n"
    "Causes\nLoss of propulsion."
)


def _listing(*hrefs: str) -> bytes:
    links = "".join(f'<a href="{href}">Report</a>' for href in hrefs)
    return f"<html><body>{links}</body></html>".encode()


def _response(url: str, status: int = 200, body: bytes = b"") -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response.url = url
    response._content = body
    response._content_consumed = True
    return response


class FakeSession:
    """Serves queued responses or errors per URL and records each request."""

    def __init__(self, pages):
        self.pages = {url: list(items) for url, items in pages.items()}
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append(url)
        queue = self.pages[url]
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(item, Exception):
            raise item
        status, body = item
        return _response(url, status, body)

    def count(self, url):
        return self.calls.count(url)


class FakePdf:
    def __init__(self, text):
        self.pages = [type("Page", (), {"extract_text": lambda _self: text})()]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def sleeps(monkeypatch):
    """Record backoff waits instead of sleeping."""
    waits = []
    monkeypatch.setattr(uscg_scraper.time, "sleep", waits.append)
    return waits


@pytest.fixture
def pdf_text(monkeypatch):
    """Serve the given text as the content of every downloaded PDF."""
    holder = {"text": PDF_TEXT}
    monkeypatch.setattr(
        uscg_scraper.pdfplumber, "open", lambda path: FakePdf(holder["text"])
    )
    return holder


def _scraper(tmp_path, pages, **kwargs):
    kwargs.setdefault("start_year", 2000)
    kwargs.setdefault("end_year", 2030)
    scraper = USCGMarineCasualtyScraper(
        checkpoint_dir=tmp_path,
        rate_limit_delay=0,
        resume_from_checkpoint=False,
        **kwargs,
    )
    scraper.session = FakeSession(pages)
    return scraper


class TestUSCGScraper:
    @pytest.mark.unit
    def test_scraper_initialization(self, tmp_path):
        scraper = USCGMarineCasualtyScraper(
            checkpoint_dir=tmp_path, rate_limit_delay=0.1, max_retries=3, timeout=5
        )
        assert scraper.rate_limit_delay == 0.1
        assert scraper.max_retries == 3
        assert scraper.timeout == 5

    @pytest.mark.unit
    def test_scrape_reads_an_html_report(self, tmp_path, sleeps):
        scraper = _scraper(
            tmp_path,
            {
                LISTING_URL: [(200, _listing("/reports/investigation-1234"))],
                HTML_REPORT: [(200, HTML_PAGE)],
            },
        )

        [incident] = scraper.scrape()

        assert incident["incident_id"] == "USCG-1234"
        assert incident["incident_date"] == datetime(2024, 1, 15)
        assert incident["incident_type"] == "Collision"
        assert incident["description"].startswith("The two vessels were in a collision")
        assert incident["report_url"] == HTML_REPORT
        assert incident["source"] == "USCG"

    @pytest.mark.unit
    def test_scrape_reads_a_pdf_report(self, tmp_path, sleeps, pdf_text):
        scraper = _scraper(
            tmp_path,
            {
                LISTING_URL: [(200, _listing("/docs/report_5678.pdf"))],
                PDF_REPORT: [(200, b"%PDF-1.4 stub")],
            },
        )

        [incident] = scraper.scrape()

        assert incident["incident_id"] == "USCG-5678"
        assert incident["incident_date"] == datetime(2023, 3, 2)
        assert incident["incident_type"] == "Grounding"
        assert incident["vessel"]["name"] == "SEA SPIRIT"
        assert incident["casualties"]["fatalities"] == 2
        assert incident["casualties"]["injuries"] == 3
        assert incident["description"] == (
            "The vessel grounding followed a loss of propulsion."
        )
        assert incident["pdf_url"] == PDF_REPORT
        assert not (tmp_path / "USCG-5678.pdf").exists()

    @pytest.mark.unit
    def test_scrape_reads_a_written_out_date(self, tmp_path, sleeps, pdf_text):
        pdf_text["text"] = "Collision on 15 January 2024 in the Gulf of Mexico."
        scraper = _scraper(
            tmp_path,
            {
                LISTING_URL: [(200, _listing("/docs/report_5678.pdf"))],
                PDF_REPORT: [(200, b"%PDF-1.4 stub")],
            },
        )

        [incident] = scraper.scrape()

        assert incident["incident_date"] == datetime(2024, 1, 15)

    @pytest.mark.unit
    def test_a_report_without_a_date_is_left_out(self, tmp_path, sleeps, pdf_text):
        """No date is invented: the scrape day used to be filled in."""
        pdf_text["text"] = "A collision was reported. 1 injuries."
        scraper = _scraper(
            tmp_path,
            {
                LISTING_URL: [(200, _listing("/docs/report_5678.pdf"))],
                PDF_REPORT: [(200, b"%PDF-1.4 stub")],
            },
        )

        assert scraper.scrape() == []
        assert scraper.get_statistics() == {"total_incidents": 0}

    @pytest.mark.unit
    def test_scrape_keeps_only_the_requested_years(self, tmp_path, sleeps, pdf_text):
        scraper = _scraper(
            tmp_path,
            {
                LISTING_URL: [
                    (
                        200,
                        _listing(
                            "/reports/investigation-1234", "/docs/report_5678.pdf"
                        ),
                    )
                ],
                HTML_REPORT: [(200, HTML_PAGE)],
                PDF_REPORT: [(200, b"%PDF-1.4 stub")],
            },
            start_year=2024,
            end_year=2024,
        )

        incidents = scraper.scrape()

        # The HTML report is dated 2024, the PDF report 2023.
        assert [i["incident_id"] for i in incidents] == ["USCG-1234"]

    @pytest.mark.unit
    def test_an_empty_listing_gives_no_incidents(self, tmp_path, sleeps):
        scraper = _scraper(
            tmp_path, {LISTING_URL: [(200, b"<html><body></body></html>")]}
        )

        assert scraper.scrape() == []
        assert scraper.session.calls == [LISTING_URL]

    @pytest.mark.unit
    def test_malformed_listing_html_does_not_crash(self, tmp_path, sleeps):
        scraper = _scraper(
            tmp_path, {LISTING_URL: [(200, b"<html><body><table><tr><td>Incomplete")]}
        )

        assert scraper.scrape() == []

    @pytest.mark.unit
    def test_report_id_without_a_number_does_not_depend_on_hash(
        self, tmp_path, monkeypatch
    ):
        """A resumed scrape must recognise reports from an earlier run.

        The built-in hash() of a string differs between processes (PYTHONHASHSEED),
        so an identifier built from it changed on every run. Here hash() is made to
        give a different answer on each call; the identifier must not change.
        """
        import builtins
        import itertools

        scraper = USCGMarineCasualtyScraper(checkpoint_dir=tmp_path)
        url = "https://example.org/a/b.htm"
        first = scraper._extract_report_id(url, "Summary")
        counter = itertools.count(1)
        monkeypatch.setattr(builtins, "hash", lambda value: next(counter) * 7919)

        assert scraper._extract_report_id(url, "Summary") == first
        assert scraper._extract_report_id(url, "Summary") == first
        assert first.startswith("USCG-")


class TestRetries:
    @pytest.mark.unit
    def test_transient_failures_are_retried(self, tmp_path, sleeps):
        scraper = _scraper(
            tmp_path,
            {
                LISTING_URL: [
                    requests.ConnectionError("Connection failed"),
                    requests.Timeout("Timed out"),
                    (200, _listing("/reports/investigation-1234")),
                ],
                HTML_REPORT: [(200, HTML_PAGE)],
            },
            max_retries=3,
        )

        incidents = scraper.scrape()

        assert [i["incident_id"] for i in incidents] == ["USCG-1234"]
        assert scraper.session.count(LISTING_URL) == 3
        assert len(sleeps) == 2
        assert all(2 <= wait <= 30 for wait in sleeps)

    @pytest.mark.unit
    @pytest.mark.parametrize("max_retries", [0, 1, 4])
    def test_max_retries_is_respected(self, tmp_path, sleeps, max_retries):
        scraper = _scraper(
            tmp_path,
            {LISTING_URL: [requests.ConnectionError("Connection failed")]},
            max_retries=max_retries,
        )

        assert scraper.scrape() == []
        assert scraper.session.count(LISTING_URL) == max_retries + 1

    @pytest.mark.unit
    def test_server_error_is_retried(self, tmp_path, sleeps):
        scraper = _scraper(
            tmp_path,
            {
                LISTING_URL: [
                    (500, b""),
                    (200, _listing("/reports/investigation-1234")),
                ],
                HTML_REPORT: [(200, HTML_PAGE)],
            },
        )

        assert len(scraper.scrape()) == 1
        assert scraper.session.count(LISTING_URL) == 2

    @pytest.mark.unit
    def test_ssl_error_is_retried_then_given_up(self, tmp_path, sleeps):
        scraper = _scraper(
            tmp_path,
            {LISTING_URL: [requests.exceptions.SSLError("SSL error")]},
            max_retries=2,
        )

        assert scraper.scrape() == []
        assert scraper.session.count(LISTING_URL) == 3

    @pytest.mark.unit
    def test_missing_report_is_not_retried(self, tmp_path, sleeps):
        scraper = _scraper(
            tmp_path,
            {
                LISTING_URL: [(200, _listing("/reports/investigation-1234"))],
                HTML_REPORT: [(404, b"Not found")],
            },
        )

        assert scraper.scrape() == []
        assert scraper.session.count(HTML_REPORT) == 1
        assert sleeps == []


class TestStatisticsAndExport:
    @pytest.mark.unit
    def test_statistics_and_export_of_two_reports(self, tmp_path, sleeps, pdf_text):
        scraper = _scraper(
            tmp_path,
            {
                LISTING_URL: [
                    (
                        200,
                        _listing(
                            "/reports/investigation-1234", "/docs/report_5678.pdf"
                        ),
                    )
                ],
                HTML_REPORT: [(200, HTML_PAGE)],
                PDF_REPORT: [(200, b"%PDF-1.4 stub")],
            },
        )
        scraper.scrape()

        stats = scraper.get_statistics()

        assert stats["total_incidents"] == 2
        assert stats["incident_types"] == {"Collision": 1, "Grounding": 1}
        assert stats["total_fatalities"] == 2
        assert stats["total_injuries"] == 3
        assert stats["year_distribution"] == {2023: 1, 2024: 1}
        assert stats["date_range"] == {
            "start": "2023-03-02T00:00:00",
            "end": "2024-01-15T00:00:00",
        }

        output = tmp_path / "out" / "uscg.json"
        scraper.export_to_json(output)
        records = json.loads(Path(output).read_text(encoding="utf-8"))
        assert sorted(r["incident_id"] for r in records) == ["USCG-1234", "USCG-5678"]
