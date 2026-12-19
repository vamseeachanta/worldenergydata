"""The BSEE zip downloader streams to a temporary file (#2374). No network."""

import io
import tempfile
import zipfile

import pandas as pd
import pytest
import requests

from worldenergydata.bsee.zip_data_dwnld import dwnld_from_zipurl as module

URL = "https://example.test/Files/SampleRawData.zip"


class FakeResponse:
    """A streamed response. Reading ``content`` fails, as it would fill memory."""

    def __init__(self, chunks, error=None):
        self.chunks, self.error, self.served, self.closed = chunks, error, 0, False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.closed = True

    def raise_for_status(self):
        pass

    def iter_content(self, chunk_size):
        for chunk in self.chunks:
            self.served += 1
            yield chunk
        if self.error:
            raise self.error

    @property
    def content(self):
        raise AssertionError("the whole body was read into memory")


@pytest.fixture
def run(tmp_path, monkeypatch):
    """Run one download; return its value and check no temporary file is left."""
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    out = tmp_path / "result"

    def _run(response):
        def fake_get(url, timeout, stream):
            assert (url, stream) == (URL, True)
            return response

        monkeypatch.setattr(module.requests, "get", fake_get)
        try:
            return module.DownloadFromZipUrl().download_and_process_zip_url_data(
                URL, {"Analysis": {"result_folder": str(out)}}
            )
        finally:
            assert list(scratch.iterdir()) == []
            assert response.closed

    _run.out = out
    return _run


def _zip_bytes():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("SampleRawData/", "")
        archive.writestr(
            "SampleRawData/mv_one.txt", "API,NAME\n1,Caf\xe9\n".encode("latin-1")
        )
        archive.writestr("SampleRawData/mv_two.txt", "X\n5\n6\n")
    return buffer.getvalue()


def test_zip_members_are_written_as_csv(run):
    body = _zip_bytes()
    response = FakeResponse([body[i : i + 50] for i in range(0, len(body), 50)])
    assert run(response) is None
    folder = run.out / "Data" / "online_query_raw_data"
    assert sorted(path.name for path in folder.iterdir()) == [
        "SampleRawData_mv_one.csv",
        "SampleRawData_mv_two.csv",
    ]
    one = pd.read_csv(folder / "SampleRawData_mv_one.csv")
    assert one.to_dict("records") == [{"API": 1, "NAME": "Caf\xe9"}]
    assert pd.read_csv(folder / "SampleRawData_mv_two.csv")["X"].tolist() == [5, 6]


def test_response_over_the_cap_raises_and_stops_reading(run, monkeypatch):
    monkeypatch.setattr(module, "MAX_ARCHIVE_BYTES", 100)
    response = FakeResponse([b"x" * 40] * 10)
    with pytest.raises(module.ArchiveTooLargeError, match="over the cap of 100 bytes"):
        run(response)
    assert response.served == 3
    assert not run.out.exists()


def test_response_at_the_cap_is_accepted(run, monkeypatch):
    body = _zip_bytes()
    monkeypatch.setattr(module, "MAX_ARCHIVE_BYTES", len(body))
    run(FakeResponse([body]))
    assert run.out.exists()


@pytest.mark.parametrize(
    "response",
    [
        FakeResponse([b"not a zip"]),
        FakeResponse([b"PK"], requests.exceptions.ChunkedEncodingError("cut off")),
    ],
    ids=["broken zip", "connection lost"],
)
def test_failed_download_writes_nothing(run, response):
    assert run(response) is None
    assert not run.out.exists()
