"""A lookup must find the well, or say truthfully why it could not."""

import pandas as pd
import pytest

from worldenergydata.canada.aer.api_client import AERClient
from worldenergydata.canada.cache import FileDownloadCache
from worldenergydata.canada.errors import CanadaAERError

SLASHED = "100/06-12-078-06W6/00"
COMPACT = "100061207806W600"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(FileDownloadCache, "DEFAULT_CACHE_DIR", tmp_path)
    with AERClient(cache_dir=tmp_path) as active:
        yield active


def _serve(client, monkeypatch, frame):
    monkeypatch.setattr(client, "download_well_infrastructure", lambda **_: frame)


@pytest.mark.parametrize("asked", [SLASHED, COMPACT])
@pytest.mark.parametrize("stored", [SLASHED, COMPACT])
def test_lookup_ignores_separators(client, monkeypatch, asked, stored):
    _serve(client, monkeypatch, pd.DataFrame({"UWI": ["x", stored], "ID": [1, 2]}))
    assert client.query_well_by_uwi(asked)["ID"] == 2


def test_absent_well_is_reported_as_not_found(client, monkeypatch):
    _serve(client, monkeypatch, pd.DataFrame({"UWI": ["x"]}))
    with pytest.raises(CanadaAERError, match="not found"):
        client.query_well_by_uwi(SLASHED)


def test_file_without_ids_is_not_a_missing_well(client, monkeypatch):
    _serve(client, monkeypatch, pd.DataFrame({"NAME": ["x"]}))
    with pytest.raises(CanadaAERError, match="no UWI column"):
        client.query_well_by_uwi(SLASHED)


def test_failed_download_is_not_a_missing_well(client, monkeypatch):
    def fail(**_):
        raise ConnectionError("server down")

    monkeypatch.setattr(client, "download_well_infrastructure", fail)
    with pytest.raises(ConnectionError, match="server down"):
        client.query_well_by_uwi(SLASHED)


def test_year_needs_a_date_column(client, monkeypatch, tmp_path):
    def save(text):
        def download(url, path, use_cache):
            path.write_text(text, encoding="utf-8")

        monkeypatch.setattr(client, "download_file", download)

    save("UWI,VOLUME\nA,1\n")
    with pytest.raises(CanadaAERError, match="no date column"):
        client.download_volumetrics(year=2024, output_dir=tmp_path)
    assert len(client.download_volumetrics(output_dir=tmp_path)) == 1

    save("PRODUCTION_MONTH,VOLUME\n2023-12,1\n2024-01,2\n")
    chosen = client.download_volumetrics(year=2024, output_dir=tmp_path)
    assert chosen["VOLUME"].tolist() == [2]
