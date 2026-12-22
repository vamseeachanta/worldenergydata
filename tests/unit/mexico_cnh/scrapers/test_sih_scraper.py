"""Tests for SIH scraper exception classes and constants."""

import pytest

from worldenergydata.mexico_cnh.scrapers.sih_scraper import (
    DownloadTimeoutError,
    ExportError,
    NavigationError,
    SeleniumNotInstalledError,
    SIHScraper,
    SIHScraperError,
)

# ---------------------------------------------------------------------------
# Exception classes
# ---------------------------------------------------------------------------


class TestSeleniumNotInstalledError:
    def test_is_import_error(self):
        err = SeleniumNotInstalledError()
        assert isinstance(err, ImportError)
        assert "Selenium" in str(err)


class TestSIHScraperError:
    def test_is_exception(self):
        err = SIHScraperError("test error")
        assert isinstance(err, Exception)


class TestNavigationError:
    def test_message(self):
        err = NavigationError("https://example.com", "timeout")
        assert "example.com" in str(err)
        assert "timeout" in str(err)
        assert err.url == "https://example.com"
        assert err.reason == "timeout"

    def test_is_sih_error(self):
        err = NavigationError("url", "reason")
        assert isinstance(err, SIHScraperError)


class TestExportError:
    def test_message(self):
        err = ExportError("Excel", "button not found")
        assert "Excel" in str(err)
        assert "button not found" in str(err)
        assert err.export_type == "Excel"
        assert err.reason == "button not found"


class TestDownloadTimeoutError:
    def test_message(self):
        err = DownloadTimeoutError(60)
        assert "60" in str(err)
        assert err.timeout == 60


# ---------------------------------------------------------------------------
# SIHScraper constants
# ---------------------------------------------------------------------------


class TestSIHScraperConstants:
    def test_sih_url(self):
        assert "hidrocarburos.gob.mx" in SIHScraper.SIH_URL

    def test_production_url(self):
        assert "produccion" in SIHScraper.PRODUCTION_URL

    def test_selectors(self):
        sel = SIHScraper.SELECTORS
        assert "export_button" in sel
        assert "date_from" in sel
        assert "date_to" in sel
        assert "field_select" in sel
        assert "well_select" in sel
        assert "search_button" in sel
        assert "data_table" in sel
        assert "loading_spinner" in sel

    def test_rate_limiting(self):
        assert SIHScraper.MIN_ACTION_DELAY > 0
        assert SIHScraper.PAGE_LOAD_DELAY > 0


def test_chrome_prefs_keep_language_and_downloads(monkeypatch, tmp_path):
    """Selenium keeps only the last "prefs" value, so both must be in one (#1282)."""
    from worldenergydata.mexico_cnh.scrapers import sih_scraper

    class RecordingOptions:
        def __init__(self):
            self.experimental = {}

        def add_argument(self, argument):
            pass

        def add_experimental_option(self, name, value):
            self.experimental[name] = value

    monkeypatch.setattr(sih_scraper, "Options", RecordingOptions, raising=False)
    scraper = object.__new__(SIHScraper)
    scraper.headless = True
    scraper.download_dir = tmp_path
    prefs = scraper._create_chrome_options().experimental["prefs"]
    assert prefs["intl.accept_languages"] == "es-MX,es,en"
    assert prefs["download.default_directory"] == str(tmp_path.absolute())


# ---------------------------------------------------------------------------
# Download wait (issue 431): a file that finishes before the wait starts
# ---------------------------------------------------------------------------


class _FakeClock:
    """Deterministic time: sleep advances the clock instantly."""

    def __init__(self):
        self.now = 0.0

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def _bare_scraper(tmp_path, monkeypatch):
    from unittest.mock import MagicMock

    from worldenergydata.mexico_cnh.scrapers import sih_scraper

    monkeypatch.setattr(sih_scraper, "time", _FakeClock())
    scraper = SIHScraper.__new__(SIHScraper)
    scraper.download_dir = tmp_path
    scraper.driver = MagicMock(current_url=SIHScraper.PRODUCTION_URL + "#x")
    scraper._ensure_driver = lambda: None
    scraper._set_date_filter = lambda *a: None
    scraper._set_field_filter = lambda *a: None
    scraper.take_screenshot = lambda name: None
    return scraper


def test_export_finds_download_that_finished_before_wait(tmp_path, monkeypatch):
    scraper = _bare_scraper(tmp_path, monkeypatch)
    (tmp_path / "old.xlsx").write_bytes(b"old")
    done = tmp_path / "produccion.xlsx"

    # The click completes the download at once, before the wait begins.
    scraper._click_export_button = lambda: done.write_bytes(b"data")

    assert scraper.export_production_data() == done


def test_wait_ignores_files_present_before_snapshot(tmp_path, monkeypatch):
    scraper = _bare_scraper(tmp_path, monkeypatch)
    old = tmp_path / "old.xlsx"
    old.write_bytes(b"old")

    with pytest.raises(DownloadTimeoutError):
        scraper.wait_for_download(timeout=5, initial_files={old})
