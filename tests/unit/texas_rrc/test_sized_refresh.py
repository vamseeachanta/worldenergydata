"""Size-limited Texas RRC refresh: refuse before download, stop during it."""

from __future__ import annotations

import io

import pytest

from worldenergydata.texas_rrc.sized_refresh import (
    HARD_LIMIT_BYTES,
    CappedTransport,
    DownloadTooLarge,
    list_godrive_files,
    parse_size_label,
    plan_sized_refresh,
)

LISTING = """
<tbody id="fileTable_data">
  <tr data-ri="0" data-rk="1">
    <td class="NameColumn"><a id="fileTable:0:j_id_2f" href="#">{name0}</a></td>
    <td class="ModifiedOnColumn">7/2/26 10:00:54 AM</td>
    <td class="SizeColumn">{size0}</td>
  </tr>
  <tr data-ri="1" data-rk="2">
    <td class="NameColumn"><a id="fileTable:1:j_id_2f" href="#">{name1}</a></td>
    <td class="ModifiedOnColumn">12/2/26 9:19:29 AM</td>
    <td class="SizeColumn">{size1}</td>
  </tr>
</tbody>
<script>PrimeFaces.cw("DataTable","files",{{paginator:{{rows:250,rowCount:2,page:0}}}});</script>
"""

PDQ_ENTRY = {
    "download_strategy": "official_godrive_file",
    "snapshot_filename": "PDQ_DSV.zip",
}
WELLBORE_ENTRY = {
    "download_strategy": "official_godrive_file",
    "snapshot_filename": "OG_WELLBORE_EWA_Report.csv",
    "remote_filename_pattern": r"OG_WELLBORE_EWA_Report_(\d{4}-\d{2}-\d{2})\.csv",
}


def _listing(name0, size0, name1, size1):
    return LISTING.format(name0=name0, size0=size0, name1=name1, size1=size1)


def test_size_labels_are_binary_units():
    # 3,679,665,630 bytes is shown by GoDrive as 3.43 GB.
    assert parse_size_label("3.43 GB") == int(3.43 * 1024**3)
    assert abs(parse_size_label("3.43 GB") - 3_679_665_630) < 0.01 * 1024**3
    assert parse_size_label("474.45 MB") == int(474.45 * 1024**2)
    assert parse_size_label("610.56 KB") == int(610.56 * 1024)
    assert parse_size_label("n/a") is None


def test_listing_keeps_non_zip_files():
    files, count = list_godrive_files(
        _listing("a.csv", "1 MB", "daf420.dat", "1.97 MB")
    )
    assert [f.filename for f in files] == ["a.csv", "daf420.dat"]
    assert count == 2


def test_pdq_above_two_gib_is_refused_before_download():
    html = _listing("PDQ_DSV.zip", "3.43 GB", "other.zip", "1 KB")
    plan = plan_sized_refresh("production_pdq", PDQ_ENTRY, html)
    assert not plan.allowed
    assert "above" in plan.reason
    assert plan.max_bytes == HARD_LIMIT_BYTES == 2 * 1024**3


def test_newest_dated_wellbore_file_within_limit_is_allowed():
    html = _listing(
        "OG_WELLBORE_EWA_Report_2026-07-02.csv",
        "473.55 MB",
        "OG_WELLBORE_EWA_Report_2026-12-02.csv",
        "474.45 MB",
    )
    plan = plan_sized_refresh("wellbore_query", WELLBORE_ENTRY, html)
    assert plan.allowed
    assert plan.filename == "OG_WELLBORE_EWA_Report_2026-12-02.csv"


def test_a_lower_limit_refuses_the_wellbore_file():
    html = _listing(
        "OG_WELLBORE_EWA_Report_2026-07-02.csv",
        "473.55 MB",
        "OG_WELLBORE_EWA_Report_2026-12-02.csv",
        "474.45 MB",
    )
    plan = plan_sized_refresh("wellbore_query", WELLBORE_ENTRY, html, 100 * 1024**2)
    assert not plan.allowed


def test_limit_cannot_be_raised_above_two_gib():
    with pytest.raises(ValueError):
        plan_sized_refresh("x", PDQ_ENTRY, "", HARD_LIMIT_BYTES + 1)
    with pytest.raises(ValueError):
        CappedTransport(HARD_LIMIT_BYTES + 1)


class _Response:
    def __init__(self, body: bytes, headers: dict[str, str]):
        self._body = io.BytesIO(body)
        self.headers = headers
        self.status = 200

    def read(self, size: int = -1) -> bytes:
        return self._body.read(size)

    def geturl(self) -> str:
        return "https://mft.rrc.texas.gov/link/godrivedownload"


def test_download_stops_when_bytes_pass_the_limit(tmp_path):
    transport = CappedTransport(max_bytes=10)
    target = tmp_path / "file.part"
    with pytest.raises(DownloadTooLarge):
        transport._stream_response_to_artifact(_Response(b"x" * 11, {}), target)
    assert not target.exists()


def test_declared_size_above_limit_is_refused(tmp_path):
    transport = CappedTransport(max_bytes=10)
    with pytest.raises(DownloadTooLarge, match="declares"):
        transport._stream_response_to_artifact(
            _Response(b"x", {"Content-Length": "11"}), tmp_path / "f"
        )


def test_download_within_limit_is_written(tmp_path):
    transport = CappedTransport(max_bytes=10)
    artifact = transport._stream_response_to_artifact(
        _Response(b"x" * 10, {"Content-Length": "10"}), tmp_path / "f"
    )
    assert artifact.byte_size == 10
    assert (tmp_path / "f").read_bytes() == b"x" * 10


@pytest.mark.parametrize(
    "source",
    [
        "field_lease_operator",
        "rrc_ewa_lease_query_validation",
        "patchops_rrc_validation",
        "completion_data",
    ],
)
def test_capped_cli_refuses_unsupported_sources_before_listing(
    tmp_path, monkeypatch, source
):
    from typer.testing import CliRunner

    from worldenergydata.cli.commands.texas_rrc import app

    def no_listing(*args):
        pytest.fail("unsupported source requested a listing")

    monkeypatch.setattr(CappedTransport, "get", no_listing)
    result = CliRunner().invoke(
        app,
        ["refresh-capped", "-s", source, "--output-root", str(tmp_path), "--dry-run"],
    )
    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert "refused" in result.output
    assert "single-file" in result.output
