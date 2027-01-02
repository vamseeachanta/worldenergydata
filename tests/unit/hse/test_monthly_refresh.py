# ABOUTME: Exercise monthly public HSE collection with synthetic offline responses.
# ABOUTME: Check provenance, access rules, retained files and strict configuration.

from __future__ import annotations

import hashlib
import io
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZIP_LZMA, ZipFile, ZipInfo

import httpx
import numpy as np
import pytest
import yaml

from worldenergydata.hse.monthly_refresh import (
    _publication_lock,
    load_config,
    main,
    run_refresh,
)
from worldenergydata.hse.monthly_refresh_fetch import check_content

ROOT = Path(__file__).resolve().parents[3]
NOW = datetime(2026, 11, 12, 9, 0, tzinfo=timezone.utc)
UA = "synthetic-hse-refresh/1 (+https://example.org/project)"


def source(**changes: Any) -> dict[str, Any]:
    return {
        "id": "synthetic",
        "authority": "Synthetic public authority",
        "description": "Synthetic test records",
        "licence": "Synthetic fixture",
        "terms_url": "https://example.org/terms",
        "kind": "bulk_file",
        "expect": "zip",
        "required": True,
        "enabled": True,
        "urls": ["https://example.org/data.zip"],
    } | changes


def config_file(tmp_path: Path, *rows: dict[str, Any]) -> Path:
    path = tmp_path / "sources.yml"
    payload = {
        "schema_version": 1,
        "user_agent": UA,
        "sources": list(rows or [source()]),
    }
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")
    return path


def archive(name: str = "records.csv") -> bytes:
    stream = io.BytesIO()
    with ZipFile(stream, "w") as zipped:
        zipped.writestr(ZipInfo(name), "id,value\n1,alpha\n2,beta\n")
        zipped.writestr(ZipInfo("readme.bin"), b"synthetic")
    return stream.getvalue()


def corrupt_archive(compression: int = ZIP_DEFLATED) -> bytes:
    stream = io.BytesIO()
    member = ZipInfo("records.csv", date_time=(1980, 1, 1, 0, 0, 0))
    member.compress_type = compression
    member.external_attr = 0o600 << 16
    with ZipFile(stream, "w") as zipped:
        zipped.writestr(member, "id,value\n1,synthetic\n")
    payload = bytearray(stream.getvalue())
    payload[30 + len("records.csv") + (4 if compression == ZIP_LZMA else 0)] = 255
    return bytes(payload)


def refresh(tmp_path: Path, handler: Any, *rows: dict[str, Any], **kwargs: Any) -> dict:
    config = load_config(config_file(tmp_path, *rows))
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        return run_refresh(
            config,
            tmp_path / "output",
            client=client,
            now=NOW,
            sleep=lambda _: None,
            **kwargs,
        )


def response_handler(
    payload: bytes, requests: list | None = None, content_type: str = "application/zip"
) -> Any:
    def handle(request: httpx.Request) -> httpx.Response:
        if requests is not None:
            requests.append(request)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(
            200,
            content=payload,
            headers={
                "Content-Type": content_type,
                "ETag": '"fixture-1"',
                "Last-Modified": "Thu, 12 Nov 2026 08:00:00 GMT",
            },
        )

    return handle


def test_valid_and_shipped_config(tmp_path: Path) -> None:
    config = load_config(config_file(tmp_path))
    assert config.user_agent == UA and config.sources[0].id == "synthetic"
    assert len(load_config(ROOT / "config/hse/monthly_sources.yml").sources) >= 5


@pytest.mark.parametrize("field", list(source()))
def test_missing_source_fields(tmp_path: Path, field: str) -> None:
    row = source()
    del row[field]
    with pytest.raises(ValueError, match=field):
        load_config(config_file(tmp_path, row))


@pytest.mark.parametrize(
    "changes",
    [
        {"unknown": 1},
        {"id": "Bad-ID"},
        {"id": "../escape"},
        {"authority": " "},
        {"description": None},
        {"licence": ""},
        {"kind": "api"},
        {"expect": "txt"},
        {"expect": ["zip"]},
        {"required": "true"},
        {"enabled": 1},
        {"urls": []},
        {"urls": "https://example.org/data.zip"},
        {"urls": ["http://example.org/data.zip"]},
        {"urls": ["https://account:secret@example.org/data.zip"]},
        {"urls": ["https://example.org:bad/data.zip"]},
        {"urls": ["https://example.org/bad path.zip"]},
        {"terms_url": "file:terms"},
        {"kind": "manual"},
        {"kind": "manual", "manual_drop_dir": "../escape"},
        {"kind": "manual", "manual_drop_dir": "C:\\escape"},
        {"kind": "manual", "manual_drop_dir": "/escape"},
        {"urls": ["https://example.org/a.zip", "https://example.org/other/a.zip"]},
        {"urls": ["https://example.org/manifest.json"]},
        {"urls": ["https://example.org/links.json"]},
        {"urls": ["https://example.org/%2e%2e"]},
    ],
)
def test_invalid_source(tmp_path: Path, changes: dict) -> None:
    with pytest.raises(ValueError):
        load_config(config_file(tmp_path, source(**changes)))


@pytest.mark.parametrize(
    "change",
    [
        {"schema_version": True},
        {"schema_version": "1"},
        {"schema_version": 2},
        {"sources": []},
        {"sources": {}},
        {"user_agent": ""},
        {"user_agent": "agent\r\nInjected: yes"},
        {"unknown": True},
    ],
)
def test_invalid_root(tmp_path: Path, change: dict) -> None:
    path = config_file(tmp_path)
    path.write_text(yaml.safe_dump(yaml.safe_load(path.read_text()) | change))
    with pytest.raises(ValueError):
        load_config(path)


def test_duplicate_sources_and_yaml_keys(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="duplicate"):
        load_config(config_file(tmp_path, source(), source()))
    path = config_file(tmp_path)
    path.write_text(path.read_text() + "schema_version: 1\n")
    with pytest.raises(ValueError, match="duplicate"):
        load_config(path)


def test_zip_success_provenance_and_unchanged(tmp_path: Path) -> None:
    payload, requests = archive(), []
    handler = response_handler(payload, requests)
    first = refresh(tmp_path, handler)
    manifest = first["sources"][0]
    assert manifest["status"] == "success"
    assert manifest["source_id"] == "synthetic"
    assert manifest["month"] == "2026-11"
    record = manifest["files"][0]
    assert record["sha256"] == hashlib.sha256(payload).hexdigest()
    assert record["bytes"] == len(payload)
    assert record["http_status"] == 200
    assert record["url"] == record["effective_url"] == "https://example.org/data.zip"
    assert record["content_type"] == "application/zip"
    assert record["etag"] == '"fixture-1"'
    assert record["last_modified"].endswith("GMT")
    assert record["retrieved_at_utc"] == "2026-11-12T09:00:00Z"
    assert record["members"][0] == {"name": "records.csv", "bytes": 24, "rows": 2}
    output = tmp_path / "output"
    assert (output / record["path"]).read_bytes() == payload
    latest_path = output / "synthetic/latest.json"
    assert json.loads(latest_path.read_text()) == manifest
    assert (
        first["config_sha256"]
        == hashlib.sha256((tmp_path / "sources.yml").read_bytes()).hexdigest()
    )
    assert json.loads((output / "refresh-summary.json").read_text()) == first
    second = refresh(tmp_path, handler, month="2026-12")
    assert second["sources"][0]["status"] == "unchanged"
    assert second["sources"][0]["files"][0]["path"] == record["path"]
    assert not (output / "synthetic/2026-12/data.zip").exists()
    assert json.loads(latest_path.read_text())["month"] == "2026-12"
    assert all(request.headers["User-Agent"] == UA for request in requests)


@pytest.mark.parametrize(
    "kind,status",
    [
        ("html", "unexpected_content"),
        (403, "blocked"),
        (401, "blocked"),
        (429, "blocked"),
        (500, "failed"),
    ],
)
def test_data_failure_not_retried(tmp_path: Path, kind: Any, status: str) -> None:
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(
            200 if kind == "html" else kind, text="<html>denied</html>"
        )

    summary = refresh(tmp_path, handler)
    assert summary["sources"][0]["status"] == status
    assert summary["sources"][0]["files"][0]["reason"]
    assert summary["required_failures"] == ["synthetic"]
    assert requests.count("https://example.org/data.zip") == 1
    assert not list((tmp_path / "output").rglob("*.zip"))


@pytest.mark.parametrize(
    "code,status",
    [(403, "blocked"), (401, "blocked"), (500, "robots_unavailable"), (429, "blocked")],
)
def test_robots_responses(tmp_path: Path, code: int, status: str) -> None:
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        return (
            httpx.Response(code)
            if request.url.path == "/robots.txt"
            else httpx.Response(200, content=archive())
        )

    assert refresh(tmp_path, handler)["sources"][0]["status"] == status
    assert len(requests) == (2 if status == "success" else 1)
    assert "https://example.org/data.zip" not in requests


def test_robots_disallow_and_timeout(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/robots.txt"
        return httpx.Response(
            200, text="User-agent: synthetic-hse-refresh\nDisallow: /\n"
        )

    assert refresh(tmp_path, handler)["sources"][0]["status"] == "disallowed_by_robots"

    def unavailable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("synthetic offline error", request=request)

    assert (
        refresh(tmp_path, unavailable)["sources"][0]["status"] == "robots_unavailable"
    )


@pytest.mark.parametrize("encoding", ["utf-8", "iso-8859-1"])
def test_listing_links_and_reuse(tmp_path: Path, encoding: str) -> None:
    html = """<html><a href="/reports/a.pdf">A café <b>report</b></a>
    <a href="/reports/a.pdf">Duplicate</a><a href="/sites/file">Site</a>
    <a href="https://example.org/media/item">Media</a><a href="https://[">Broken</a></html>"""
    listing = source(
        kind="listing_page", expect="html", urls=["https://example.org/listing"]
    )
    handler = response_handler(
        html.encode(encoding), content_type=f"text/html; charset={encoding}"
    )
    summary = refresh(tmp_path, handler, listing)
    assert summary["sources"][0]["status"] == "success"
    path = tmp_path / "output/synthetic/2026-11/links.json"
    assert json.loads(path.read_text()) == [
        {"url": "https://example.org/media/item", "text": "Media"},
        {"url": "https://example.org/reports/a.pdf", "text": "A café report"},
        {"url": "https://example.org/sites/file", "text": "Site"},
    ]
    refresh(tmp_path, handler, listing, month="2026-12")
    assert (path.parent.parent / "2026-12/links.json").read_bytes() == path.read_bytes()


def test_manual_pending_and_present(tmp_path: Path) -> None:
    row = source(kind="manual", manual_drop_dir="synthetic/manual")

    def no_network(request: httpx.Request) -> httpx.Response:
        pytest.fail("manual source attempted a request")

    summary = refresh(tmp_path, no_network, row)
    assert summary["sources"][0]["status"] == "manual_pending"
    assert "https://example.org/data.zip" in summary["sources"][0]["reason"]
    assert summary["required_failures"] == ["synthetic"]
    drop = tmp_path / "output/synthetic/manual"
    drop.mkdir()
    (drop / "manual.zip").write_bytes(archive())
    summary = refresh(tmp_path, no_network, row)
    assert summary["sources"][0]["status"] == "manual_present"
    record = summary["sources"][0]["files"][0]
    assert record["name"] == "manual.zip"
    assert record["sha256"] == hashlib.sha256(archive()).hexdigest()
    assert record["mtime"].endswith("Z")
    assert summary["required_failures"] == []


def _no_network(request: httpx.Request) -> httpx.Response:
    pytest.fail("manual source attempted a request")


def _drop(tmp_path: Path, age_days: float) -> None:
    drop = tmp_path / "output/synthetic/manual"
    drop.mkdir(parents=True, exist_ok=True)
    path = drop / "manual.zip"
    path.write_bytes(archive())
    stamp = NOW.timestamp() - age_days * 86400
    os.utime(path, (stamp, stamp))


def test_stale_manual_source_named_when_nothing_dropped(tmp_path: Path) -> None:
    row = source(kind="manual", manual_drop_dir="synthetic/manual")
    summary = refresh(tmp_path, _no_network, row)
    assert summary["stale_after_days"] == 35
    assert summary["stale_manual_sources"] == [
        {"source_id": "synthetic", "newest_file_utc": None, "age_days": None}
    ]


def test_stale_manual_source_named_when_newest_file_is_old(tmp_path: Path) -> None:
    row = source(kind="manual", manual_drop_dir="synthetic/manual")
    _drop(tmp_path, 36)
    summary = refresh(tmp_path, _no_network, row)
    assert summary["sources"][0]["status"] == "manual_present"
    stale = summary["stale_manual_sources"]
    assert [s["source_id"] for s in stale] == ["synthetic"]
    assert stale[0]["age_days"] == 36


def test_fresh_manual_source_is_not_stale(tmp_path: Path) -> None:
    row = source(kind="manual", manual_drop_dir="synthetic/manual")
    _drop(tmp_path, 35)
    summary = refresh(tmp_path, _no_network, row)
    assert summary["stale_manual_sources"] == []


def test_automatic_and_disabled_sources_are_never_stale(tmp_path: Path) -> None:
    disabled = source(
        id="off", kind="manual", manual_drop_dir="off/manual", enabled=False
    )
    summary = refresh(tmp_path, response_handler(archive()), source(), disabled)
    assert summary["stale_manual_sources"] == []


def test_dry_run_reports_no_stale_sources(tmp_path: Path) -> None:
    row = source(kind="manual", manual_drop_dir="synthetic/manual")
    config = load_config(config_file(tmp_path, row))
    result = run_refresh(config, tmp_path / "output", dry_run=True, now=NOW)
    assert result["stale_manual_sources"] == []


def test_shipped_config_keeps_blocked_sources_manual() -> None:
    config = load_config(Path("config/hse/monthly_sources.yml"))
    by_id = {s.id: s for s in config.sources}
    for source_id in (
        "uscg_nrc",
        "tsb_canada_marsis",
        "uscg_misle",
        "phmsa_pipeline_incidents",
    ):
        assert by_id[source_id].kind == "manual"
        assert by_id[source_id].manual_drop_dir == f"{source_id}/manual"


def test_archive_member_traversal_never_extracted(tmp_path: Path) -> None:
    summary = refresh(tmp_path, response_handler(archive("../../escaped.csv")))
    assert summary["sources"][0]["files"][0]["members"][0]["rows"] == 2
    assert not list(tmp_path.rglob("escaped.csv"))


def test_cli_failure_and_configuration_error(
    tmp_path: Path, monkeypatch: Any, capsys: Any
) -> None:
    import worldenergydata.hse.monthly_refresh as module

    real_client = httpx.Client
    monkeypatch.setattr(
        module.httpx,
        "Client",
        lambda **kw: real_client(
            transport=httpx.MockTransport(lambda req: httpx.Response(403))
        ),
    )
    args = [
        "--config",
        str(config_file(tmp_path)),
        "--output-root",
        str(tmp_path / "output"),
    ]
    assert main(args + ["--json"]) == 1
    assert json.loads(capsys.readouterr().out)["required_failures"] == ["synthetic"]
    assert main(args + ["--source", "unknown"]) == 2
    assert main(args + ["--month", "2026-13"]) == 2


def test_dry_run_disabled_and_environment_root(
    tmp_path: Path, monkeypatch: Any
) -> None:
    config = load_config(
        config_file(tmp_path, source(), source(id="disabled", enabled=False))
    )
    monkeypatch.delenv("WED_HSE_SOURCES_ROOT", raising=False)
    with pytest.raises(ValueError, match="output"):
        run_refresh(config, None)
    monkeypatch.setenv("WED_HSE_SOURCES_ROOT", str(tmp_path / "output"))
    result = run_refresh(config, None, dry_run=True, now=NOW)
    assert result["counts"] == {"dry_run": 1, "skipped_disabled": 1}
    assert not (tmp_path / "output").exists()


def test_same_month_reuse_and_older_month_does_not_replace_latest(
    tmp_path: Path,
) -> None:
    handler = response_handler(archive())
    refresh(tmp_path, handler)
    assert refresh(tmp_path, handler)["sources"][0]["status"] == "unchanged"
    assert (tmp_path / "output/synthetic/2026-11/data.zip").exists()
    refresh(tmp_path, handler, month="2026-10")
    latest = json.loads((tmp_path / "output/synthetic/latest.json").read_text())
    assert latest["month"] == "2026-11"
    (tmp_path / "output/synthetic/2026-11/data.zip").unlink()
    result = refresh(tmp_path, handler, month="2026-12")
    assert result["sources"][0]["status"] == "success"
    assert (tmp_path / "output/synthetic/2026-12/data.zip").is_file()


def test_redirects_checked_and_paced(tmp_path: Path) -> None:
    requests, sleeps = [], []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.host == "example.org":
            return httpx.Response(
                302, headers={"Location": "https://example.net/data.zip"}
            )
        return httpx.Response(200, content=archive())

    config = load_config(config_file(tmp_path))
    with httpx.Client(
        transport=httpx.MockTransport(handler), follow_redirects=True
    ) as client:
        result = run_refresh(
            config,
            tmp_path / "output",
            client=client,
            now=NOW,
            sleep=sleeps.append,
            clock=lambda: 0.0,
        )
    assert result["sources"][0]["status"] == "success"
    assert requests == [
        "https://example.org/robots.txt",
        "https://example.org/data.zip",
        "https://example.net/robots.txt",
        "https://example.net/data.zip",
    ]
    assert sleeps == [1.0, 1.0]


def test_insecure_redirect_never_requested(tmp_path: Path) -> None:
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        return (
            httpx.Response(404)
            if request.url.path == "/robots.txt"
            else httpx.Response(
                302, headers={"Location": "http://example.org/plain.zip"}
            )
        )

    assert refresh(tmp_path, handler)["sources"][0]["status"] == "failed"
    assert len(requests) == 2


@pytest.mark.parametrize("failure", ["network", "payload", "manifest"])
def test_partial_same_month_failure_preserves_latest_bytes(
    tmp_path: Path, monkeypatch: Any, failure: str
) -> None:
    row = source(
        urls=["https://example.org/first.zip", "https://example.org/second.zip"]
    )
    initial = refresh(tmp_path, response_handler(archive()), row)
    output = tmp_path / "output"
    latest_bytes = (output / "synthetic/latest.json").read_bytes()
    retained = {
        r["path"]: (output / r["path"]).read_bytes()
        for r in initial["sources"][0]["files"]
    }

    def partial(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if failure == "network" and request.url.path == "/second.zip":
            return httpx.Response(403)
        return httpx.Response(200, content=archive("changed.csv"))

    if failure != "network":
        import worldenergydata.hse.monthly_refresh as module

        original = module._write

        def fail_write(path: Path, payload: bytes) -> None:
            target = "second.zip" if failure == "payload" else "manifest.json"
            if path.name.endswith(target) and b'"status": "failed"' not in payload:
                raise OSError("synthetic storage failure")
            original(path, payload)

        monkeypatch.setattr(module, "_write", fail_write)
    result = refresh(tmp_path, partial, row)
    assert result["required_failures"] == ["synthetic"]
    assert (output / "synthetic/latest.json").read_bytes() == latest_bytes
    assert all(
        (output / path).read_bytes() == content for path, content in retained.items()
    )


def test_multiple_listing_pages_share_sorted_index(tmp_path: Path) -> None:
    row = source(
        kind="listing_page",
        expect="html",
        urls=["https://example.org/first", "https://example.org/second"],
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        link = "a" if request.url.path == "/first" else "b"
        return httpx.Response(
            200, text=f'<html><a href="/{link}.pdf">{link}</a></html>'
        )

    refresh(tmp_path, handler, row)
    links = json.loads((tmp_path / "output/synthetic/2026-11/links.json").read_text())
    assert [r["url"] for r in links] == [
        "https://example.org/a.pdf",
        "https://example.org/b.pdf",
    ]


def test_manual_symlink_escape_is_not_consumed(tmp_path: Path) -> None:
    (output := tmp_path / "output").mkdir()
    try:
        (output / "escape").symlink_to(tmp_path, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are unavailable")
    row = source(kind="manual", manual_drop_dir="escape")
    result = refresh(tmp_path, response_handler(archive()), row)
    assert result["sources"][0]["status"] == "failed"
    assert result["sources"][0]["files"] == []


@pytest.mark.parametrize("location", ["/robots-next.txt", "http://example.org/plain"])
def test_redirected_robots_failure_blocks_data(tmp_path: Path, location: str) -> None:
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(302, headers={"Location": location})
        return httpx.Response(503)

    assert refresh(tmp_path, handler)["sources"][0]["status"] == "robots_unavailable"
    assert "https://example.org/data.zip" not in requests


@pytest.mark.parametrize(
    "expect,payload,valid",
    [
        ("json", b'{"synthetic": true}', True),
        ("json", b"<html>error</html>", False),
        ("csv", b"id,value\n1,synthetic\n", True),
        ("csv", b"<html>error</html>", False),
        ("pdf", b"%PDF-1.7\nsynthetic", True),
        ("pdf", b"plain text", False),
        ("html", b"<html>synthetic</html>", True),
        ("html", b"plain text", False),
        ("zip", b"PKinvalid archive", False),
        ("xlsx", archive(), False),
        ("zip", corrupt_archive(), False),
        ("csv", b"plain text", False),
        ("zip", corrupt_archive(ZIP_LZMA), False),
    ],
    ids=[
        "json-valid",
        "json-html",
        "csv-valid",
        "csv-html",
        "pdf-valid",
        "pdf-plain-text",
        "html-valid",
        "html-plain-text",
        "zip-invalid",
        "xlsx-missing-workbook",
        "zip-corrupt-deflate",
        "csv-plain-text",
        "zip-corrupt-lzma",
    ],
)
def test_content_sniffs(
    tmp_path: Path, expect: str, payload: bytes, valid: bool
) -> None:
    row = source(expect=expect, urls=[f"https://example.org/file.{expect}"])
    handler = response_handler(payload)
    control = source(id="control", urls=["https://example.org/control.zip"])

    def responses(request: httpx.Request) -> httpx.Response:
        return (
            httpx.Response(200, content=archive())
            if request.url.path == "/control.zip"
            else handler(request)
        )

    result = refresh(tmp_path, responses, row, control)
    assert result["sources"][0]["status"] == (
        "success" if valid else "unexpected_content"
    )
    assert result["sources"][1]["status"] == "success"


def test_backfill_preserves_every_manifest_payload(tmp_path: Path) -> None:
    first, second, backfill = archive("a.csv"), archive("b.csv"), archive("c.csv")
    for month, payload in [
        ("2026-09", first),
        ("2026-10", first),
        ("2026-11", second),
        ("2026-09", backfill),
    ]:
        result = refresh(tmp_path, response_handler(payload), month=month)
        assert result["sources"][0]["status"] == (
            "unchanged" if month == "2026-10" else "success"
        )
    output = tmp_path / "output"
    manifests = list(output.rglob("manifest.json")) + list(output.rglob("latest.json"))
    assert len(manifests) == 4
    for path in manifests:
        for record in json.loads(path.read_text())["files"]:
            retained = output / record["path"]
            assert retained.is_file()
            assert hashlib.sha256(retained.read_bytes()).hexdigest() == record["sha256"]
    assert (output / "synthetic/2026-09/data.zip").read_bytes() == first
    assert (
        json.loads((output / "synthetic/latest.json").read_text())["month"] == "2026-11"
    )


def test_changed_same_month_payload_is_write_once(tmp_path: Path) -> None:
    original, changed = archive(), archive("changed.csv")
    first = refresh(tmp_path, response_handler(original))["sources"][0]
    second = refresh(tmp_path, response_handler(changed))["sources"][0]
    output = tmp_path / "output"
    assert (output / first["files"][0]["path"]).read_bytes() == original
    record = second["files"][0]
    assert record["path"] == f"synthetic/2026-11/{record['sha256'][:12]}-data.zip"
    assert (output / record["path"]).read_bytes() == changed
    third = refresh(tmp_path, response_handler(changed))["sources"][0]
    assert third["status"] == "unchanged"
    assert third["files"][0]["path"] == record["path"]
    assert len(list(output.rglob("*.zip"))) == 2


@pytest.mark.parametrize(
    "source_id,html,expected",
    [
        (
            "havtil_investigations_listing",
            '<a href="/en/supervision/investigation-reports/2026/'
            'investigation-of-an-incident/">Investigation of an incident</a>'
            '<a href="/en/about-us/contact/">Contact</a>',
            {
                "/en/supervision/investigation-reports/2026/"
                "investigation-of-an-incident/": "Investigation of an incident"
            },
        ),
        (
            "havtil_rnnp_listing",
            '<a href="/en/explore-technical-subjects2/rnnp/2026/">RNNP 2026</a>'
            '<a href="/reports/rnnp.pdf">Annual report</a>'
            '<a href="/en/about-us/contact/">Contact</a>',
            {
                "/en/explore-technical-subjects2/rnnp/2026/": "RNNP 2026",
                "/reports/rnnp.pdf": "Annual report",
            },
        ),
        (
            "csb_investigations_listing",
            '<a href="/example-plant-explosion-/" id="x" tt="inv" '
            'class="linkHd" TID="1"><span>Example Plant Explosion</span></a>'
            '<a href="/career-opportunities/" style="">Career Opportunities</a>'
            '<a href="/example-plant-explosion-/" class="rmore">'
            "full Investigation details</a>",
            {"/example-plant-explosion-/": "Example Plant Explosion"},
        ),
        (
            "imca_safety_flashes_listing",
            '<a href="/resources/safety/safety-flashes/'
            '1926-dropped-bulk-bag-during-loading-operations/">Dropped bulk bag</a>'
            '<a href="/resources/safety/safety-flashes/rss-feed/">RSS</a>'
            '<a href="/login/?redirectUrl=...">Login</a>',
            {
                "/resources/safety/safety-flashes/"
                "1926-dropped-bulk-bag-during-loading-operations/": "Dropped bulk bag"
            },
        ),
        (
            "emsa_emcip_listing",
            '<a href="/emcip/items.html?cid=141&amp;id=5844">Annual overview</a>'
            '<a href="/about.html">About</a>',
            {"/emcip/items.html?cid=141&id=5844": "Annual overview"},
        ),
        (
            "bsee_safety_alerts_listing",
            '<a href="/safety-alerts/safety-alert-526">Safety alert 526</a>'
            '<a href="/reports/alert.pdf">Alert PDF</a>'
            '<a href="/about-bsee">About</a>',
            {
                "/safety-alerts/safety-alert-526": "Safety alert 526",
                "/reports/alert.pdf": "Alert PDF",
            },
        ),
    ],
)
def test_configured_listing_shapes(
    tmp_path: Path, source_id: str, html: str, expected: dict[str, str]
) -> None:
    rows = yaml.safe_load((ROOT / "config/hse/monthly_sources.yml").read_text())[
        "sources"
    ]
    row = next(row for row in rows if row["id"] == source_id)
    # Synthetic origin retains the supplied official path and anchor shapes.
    row["urls"] = ["https://example.org/listing"]
    result = refresh(tmp_path, response_handler(html.encode()), row)
    assert result["sources"][0]["status"] == "success"
    links = tmp_path / f"output/{source_id}/2026-11/links.json"
    assert json.loads(links.read_text()) == [
        {"url": "https://example.org" + url, "text": text}
        for url, text in sorted(expected.items())
    ]


@pytest.mark.parametrize(
    "selectors",
    [
        {"link_patterns": "report"},
        {"link_classes": "title"},
        {"link_patterns": None},
        {"link_classes": {}},
        {"link_patterns": [5]},
        {"link_classes": [None]},
        {"link_patterns": ["["]},
        {"link_patterns": [""]},
        {"link_classes": [""]},
        {"link_classes": ["two tokens"]},
    ],
)
def test_invalid_listing_selectors(tmp_path: Path, selectors: dict) -> None:
    row = source(kind="listing_page", expect="html", **selectors)
    with pytest.raises(ValueError, match="link_"):
        load_config(config_file(tmp_path, row))


@pytest.mark.parametrize("kind", ["bulk_file", "manual"])
@pytest.mark.parametrize("field", ["link_patterns", "link_classes"])
def test_selectors_require_listing_kind(tmp_path: Path, kind: str, field: str) -> None:
    row = source(kind=kind, manual_drop_dir="manual", **{field: ["report"]})
    with pytest.raises(ValueError, match="listing_page"):
        load_config(config_file(tmp_path, row))


@pytest.mark.parametrize("required", [False, True])
@pytest.mark.parametrize("selectors", [{}, {"link_patterns": []}, {"link_classes": []}])
def test_listing_without_links_is_failure(
    tmp_path: Path, required: bool, selectors: dict
) -> None:
    row = source(kind="listing_page", expect="html", required=required, **selectors)
    # Explicit empty selectors must not fall back to the default PDF rule.
    html = b'<html><a href="/report.pdf">Report</a></html>' if selectors else b"<html/>"
    handler = response_handler(html)
    for _ in range(2):
        result = refresh(tmp_path, handler, row)
        manifest = result["sources"][0]
        assert manifest["status"] == "no_links"
        assert manifest["reason"]
        assert result["required_failures"] == (["synthetic"] if required else [])
    assert not (tmp_path / "output/synthetic/latest.json").exists()
    assert not (tmp_path / "output/synthetic/2026-11/links.json").exists()


def test_listing_selectors_or_and_first_nonempty_title(tmp_path: Path) -> None:
    row = source(
        kind="listing_page",
        expect="html",
        link_patterns=[r"https://example\.org/reports/"],
        link_classes=["linkHd"],
        urls=["https://example.org/first", "https://example.org/second"],
    )
    pages = {
        "/first": '<a href="/class" class="other linkHd"> </a>'
        '<a href="/reports/a"> </a><a href="/reports/a">Title</a>'
        '<a href="/reports/a">Duplicate</a><a href="/default.pdf">Dropped</a>'
        '<a href="/substring" class="linkHdOther">Dropped</a>',
        "/second": '<a href="/class" class="linkHd">Class title</a>'
        '<a href="/reports/a">Later title</a>',
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text=pages[request.url.path])

    result = refresh(tmp_path, handler, row)
    assert result["sources"][0]["status"] == "success"
    index = tmp_path / "output/synthetic/2026-11/links.json"
    assert json.loads(index.read_text()) == [
        {"url": "https://example.org/class", "text": "Class title"},
        {"url": "https://example.org/reports/a", "text": "Title"},
    ]


def test_listing_retains_links_only_and_compares_page_digests(tmp_path: Path) -> None:
    row = source(
        kind="listing_page", expect="html", urls=["https://example.org/listing.html"]
    )
    original = b'<html><a href="/report.pdf">Report</a><nav>Navigation</nav></html>'
    for month, payload, status in [
        ("2026-09", original, "success"),
        ("2026-10", original, "unchanged"),
        ("2026-10", original + b"<!-- changed -->", "success"),
    ]:
        result = refresh(tmp_path, response_handler(payload), row, month=month)
        manifest = result["sources"][0]
        assert manifest["status"] == status
        record = manifest["files"][0]
        assert "path" not in record
        assert record["retained"] == "links_only"
        assert record["url"] == row["urls"][0]
        assert record["http_status"] == 200
        assert record["bytes"] == len(payload)
        assert record["sha256"] == hashlib.sha256(payload).hexdigest()
        assert record["retrieved_at_utc"] == "2026-11-12T09:00:00Z"
        directory = tmp_path / f"output/synthetic/{month}"
        assert json.loads((directory / "manifest.json").read_text()) == manifest
        assert json.loads((directory / "links.json").read_text()) == [
            {"url": "https://example.org/report.pdf", "text": "Report"}
        ]
        assert not list((tmp_path / "output").rglob("*.html"))
    assert {p.name for p in directory.iterdir()} == {"links.json", "manifest.json"}


def test_pending_payload_filename_collision_preserves_both_records(
    tmp_path: Path,
) -> None:
    original, changed, other = archive(), archive("changed.csv"), archive("other.csv")
    refresh(tmp_path, response_handler(original))
    prefix = hashlib.sha256(changed).hexdigest()[:12]
    row = source(
        urls=[
            "https://example.org/data.zip",
            f"https://example.org/{prefix}-data.zip",
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        payload = changed if request.url.path == "/data.zip" else other
        return httpx.Response(200, content=payload)

    result = refresh(tmp_path, handler, row)
    assert result["sources"][0]["status"] == "success"
    records = result["sources"][0]["files"]
    assert len({record["path"] for record in records}) == 2
    output = tmp_path / "output"
    assert (output / "synthetic/2026-11/data.zip").read_bytes() == original
    for record in records:
        payload = (output / record["path"]).read_bytes()
        assert hashlib.sha256(payload).hexdigest() == record["sha256"]


@pytest.mark.parametrize("preceding_payload", [False, True])
def test_existing_digest_path_collision_fails_without_replacing_bytes(
    tmp_path: Path, preceding_payload: bool
) -> None:
    original, changed = archive(), archive("changed.csv")
    urls = ["https://example.org/data.zip"]
    if preceding_payload:
        urls.insert(0, "https://example.org/first.zip")
    row = source(urls=urls)
    refresh(tmp_path, response_handler(original), row)
    output = tmp_path / "output/synthetic"
    latest = (output / "latest.json").read_bytes()
    prefix = hashlib.sha256(changed).hexdigest()[:12]
    collision = output / f"2026-11/{prefix}-data.zip"
    collision.write_bytes(original)
    result = refresh(tmp_path, response_handler(changed), row)
    assert result["sources"][0]["status"] == "failed"
    assert result["required_failures"] == ["synthetic"]
    assert collision.read_bytes() == original
    assert (output / "2026-11/data.zip").read_bytes() == original
    assert (output / "latest.json").read_bytes() == latest
    manifest = json.loads((output / "2026-11/manifest.json").read_text())
    for record in manifest["files"]:
        if "path" in record:
            payload = (tmp_path / "output" / record["path"]).read_bytes()
            assert hashlib.sha256(payload).hexdigest() == record["sha256"]


def test_empty_selection_overrides_unchanged_page(tmp_path: Path) -> None:
    row = source(kind="listing_page", expect="html")
    handler = response_handler(b'<html><a href="/report.pdf">Report</a></html>')
    refresh(tmp_path, handler, row)
    latest = (tmp_path / "output/synthetic/latest.json").read_bytes()
    result = refresh(tmp_path, handler, row | {"link_classes": ["missing"]})
    assert result["sources"][0]["status"] == "no_links"
    assert result["required_failures"] == ["synthetic"]
    assert (tmp_path / "output/synthetic/latest.json").read_bytes() == latest


def test_rerun_without_links_keeps_the_successful_index(tmp_path: Path) -> None:
    row = source(kind="listing_page", expect="html")
    good = response_handler(b'<html><a href="/report.pdf">Report</a></html>')
    assert refresh(tmp_path, good, row)["sources"][0]["status"] == "success"
    output = tmp_path / "output/synthetic"
    index = (output / "2026-11/links.json").read_bytes()
    latest = (output / "latest.json").read_bytes()
    assert json.loads(index) == [
        {"url": "https://example.org/report.pdf", "text": "Report"}
    ]
    # Same month, changed page with no kept link.
    empty = response_handler(b"<html><p>Maintenance</p></html>")
    result = refresh(tmp_path, empty, row)
    assert result["sources"][0]["status"] == "no_links"
    assert (output / "2026-11/links.json").read_bytes() == index
    assert (output / "latest.json").read_bytes() == latest
    assert json.loads(latest)["status"] == "success"


def test_robots_429_blocks_all_urls_on_origin(tmp_path: Path) -> None:
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        return httpx.Response(429)

    row = source(urls=["https://example.org/a.zip", "https://example.org/b.zip"])
    result = refresh(tmp_path, handler, row)
    assert result["sources"][0]["status"] == "blocked"
    assert requests == ["https://example.org/robots.txt"]
    assert all(
        record["status"] == "blocked" for record in result["sources"][0]["files"]
    )


def _publish_later_runs(tmp_path, ready):
    def handle(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        ready.set()
        return httpx.Response(200, content=archive("second.csv"))

    for month in ("2026-11", "2026-12"):
        assert not refresh(tmp_path, handle, month=month)["required_failures"]


@pytest.mark.slow
def test_overlapping_refreshes_preserve_evidence(tmp_path, monkeypatch):
    import multiprocessing

    import worldenergydata.hse.monthly_refresh as module

    context = multiprocessing.get_context("spawn")
    ready = context.Event()
    other = context.Process(target=_publish_later_runs, args=(tmp_path, ready))
    commit = module._commit

    def overlap(outputs):
        other.start()
        assert ready.wait(15)
        # Give an unlocked writer time to publish both months before this commit.
        other.join(0.5)
        commit(outputs)

    monkeypatch.setattr(module, "_commit", overlap)
    first = refresh(tmp_path, response_handler(archive()))
    other.join(15)
    assert other.exitcode == 0
    output = tmp_path / "output"
    latest = json.loads((output / "synthetic/latest.json").read_text())
    assert latest["month"] == "2026-12"
    december = json.loads((output / "synthetic/2026-12/manifest.json").read_text())
    for manifest in (first["sources"][0], december):
        record = manifest["files"][0]
        assert (
            hashlib.sha256((output / record["path"]).read_bytes()).hexdigest()
            == record["sha256"]
        )


@pytest.mark.parametrize(
    "rules,allowed",
    [
        ("Disallow: /*.zip$", False),
        ("Allow: /\nDisallow: /Other/Files/", False),
        ("Disallow: /Other/\nAllow: /Other/Files/", True),
        ("Disallow: /*.zi$", True),
    ],
)
def test_robots_specificity_and_wildcards(tmp_path, rules, allowed):
    requested = []

    def handle(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\n" + rules)
        requested.append(request.url.path)
        return httpx.Response(200, content=archive())

    url = "https://www.data.bsee.gov/Other/Files/IncInvRawData.zip"
    result = refresh(tmp_path, handle, source(urls=[url]))
    assert bool(requested) is allowed
    assert result["counts"] == {("success" if allowed else "disallowed_by_robots"): 1}


def test_robots_index_permission_does_not_allow_directory(tmp_path):
    directory = "/investigations/completed-investigations/"
    listing = "https://www.csb.gov" + directory
    requested = []

    def handle(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(
                200,
                text=f"User-agent: *\nDisallow: {directory}\nAllow: {directory}index.html",
            )
        requested.append(request.url.path)
        return httpx.Response(200, text='<a href="/report.pdf">Report</a>')

    row = source(kind="listing_page", expect="html", urls=[listing])
    result = refresh(
        tmp_path, handle, row, row | {"id": "index", "urls": [listing + "index.html"]}
    )
    assert requested == [directory + "index.html"]
    assert result["counts"] == {"disallowed_by_robots": 1, "success": 1}
    assert result["required_failures"] == ["synthetic"]


@pytest.mark.parametrize("redirect", [False, True])
def test_robots_ignore_fragment_but_keep_query(tmp_path, redirect):
    origin = "https://www.hse.gov.uk"
    path = "/offshore/assets/docs/hsr2025.pdf"
    requested = []

    def handle(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /*.pdf$")
        if request.url.path == "/start":
            return httpx.Response(302, headers={"Location": path + "#page=3"})
        requested.append(request.url.raw_path)
        return httpx.Response(200, content=b"%PDF-1.7")

    target = "/start" if redirect else path + "#page=3"
    result = refresh(
        tmp_path,
        handle,
        source(expect="pdf", urls=[origin + target]),
        source(id="query", expect="pdf", urls=[origin + path + "?v=1#page=3"]),
    )
    assert requested == [(path + "?v=1").encode()]
    assert result["counts"] == {"disallowed_by_robots": 1, "success": 1}
    assert result["required_failures"] == ["synthetic"]


@pytest.mark.parametrize(
    "member,body",
    [
        (None, ""),
        ("error.html", "<html>error</html>"),
        ("other.csv", "id,value\n1,alpha\n"),
        ("mv_acc_investigations.txt", "DATE_OCCURRED,AREA_BLOCK,PANEL_DISTRICT\n\n"),
        ("mv_acc_investigations.txt", "DATE_OCCURRED,AREA_BLOCK,PANEL_DISTRICT\n,,\n"),
    ],
)
def test_investigations_require_data_before_advancing_latest(tmp_path, member, body):
    def zipped(name, text):
        stream = io.BytesIO()
        with ZipFile(stream, "w") as z:
            if name:
                z.writestr("IncInvRawData/" + name, text)
        return response_handler(stream.getvalue())

    row = source(id="bsee_incident_investigations")
    valid = zipped(
        "mv_acc_investigations.txt",
        "DATE_OCCURRED,AREA_BLOCK,PANEL_DISTRICT\n1/2/2024,MC 1,PANEL\n1/3/2024,MC 2,DISTRICT\n",
    )
    first = refresh(tmp_path, valid, row)
    assert first["sources"][0]["rows"] == 2
    latest = tmp_path / "output" / row["id"] / "latest.json"
    before = latest.read_bytes()
    result = refresh(tmp_path, zipped(member, body), row, month="2026-12")
    assert result["required_failures"] == [row["id"]]
    assert result["counts"] == {"unexpected_content": 1}
    assert latest.read_bytes() == before


@pytest.mark.parametrize(
    "partial,code", [("/robots.txt", 206), ("/panel", 206), ("/panel", 200)]
)
def test_partial_response_cannot_publish_links(tmp_path, partial, code):
    def handle(request):
        if request.url.path == partial:
            return httpx.Response(
                code,
                headers={"Content-Range": "bytes 0-35/20000"},
                content=b"<html><a href=/report.pdf>report</a>",
            )
        return httpx.Response(
            404 if request.url.path == "/robots.txt" else 200,
            text="<html><a href=/report.pdf>report</a>",
        )

    row = source(kind="listing_page", expect="html", urls=["https://example.org/panel"])
    result = refresh(tmp_path, handle, row)
    assert result["required_failures"] == ["synthetic"]
    assert not list(tmp_path.rglob("links.json"))


def test_cli_rejects_empty_output_root(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("WED_HSE_SOURCES_ROOT", str(tmp_path / "fallback"))
    real_client = httpx.Client
    transport = httpx.MockTransport(response_handler(archive()))
    monkeypatch.setattr(
        httpx, "Client", lambda **kwargs: real_client(transport=transport)
    )
    assert main(["--config", str(config_file(tmp_path)), "--output-root", ""]) == 2
    assert not (tmp_path / "synthetic").exists()
    assert not (tmp_path / "fallback").exists()


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_json_rejects_nonfinite_constants(tmp_path, constant):
    body = ('{"total":' + constant + ',"results":[]}').encode()
    result = refresh(tmp_path, response_handler(body), source(expect="json"))
    assert result["counts"] == {"unexpected_content": 1}
    assert not list(tmp_path.rglob("latest.json"))


@pytest.mark.parametrize("drop_dir", ["synthetic", "synthetic/"])
def test_publisher_lock_is_not_a_manual_download(tmp_path, drop_dir):
    row = source(kind="manual", manual_drop_dir=drop_dir)
    for _ in range(2):
        summary = refresh(tmp_path, _no_network, row)
        assert summary["sources"][0]["status"] == "manual_pending"
        assert summary["sources"][0]["files"] == []
        assert summary["required_failures"] == ["synthetic"]
        assert [s["source_id"] for s in summary["stale_manual_sources"]] == [
            "synthetic"
        ]
    assert (tmp_path / "output/.synthetic.refresh.lock").is_file()
    (tmp_path / "output/synthetic/manual.zip").write_bytes(archive())
    summary = refresh(tmp_path, _no_network, row)
    assert summary["sources"][0]["status"] == "manual_present"
    assert [f["name"] for f in summary["sources"][0]["files"]] == ["manual.zip"]


def test_other_source_lock_is_not_a_manual_download(tmp_path):
    old = source(
        id="phmsa",
        enabled=False,
        required=False,
        kind="manual",
        manual_drop_dir="phmsa/manual",
    )
    new = source(id="phmsa_pipeline_incidents", kind="manual", manual_drop_dir="phmsa")
    for _ in range(2):
        summary = refresh(tmp_path, _no_network, old, new)
        assert summary["sources"][1]["status"] == "manual_pending"
        assert summary["sources"][1]["files"] == []
        assert summary["required_failures"] == ["phmsa_pipeline_incidents"]
        assert [s["source_id"] for s in summary["stale_manual_sources"]] == [
            "phmsa_pipeline_incidents"
        ]
    assert (tmp_path / "output/.phmsa.refresh.lock").is_file()
    config = config_file(tmp_path, old, new)
    assert (
        main(["--config", str(config), "--output-root", str(tmp_path / "output")]) == 1
    )


def test_removed_source_lock_is_not_a_manual_download(tmp_path):
    old = source(
        id="phmsa",
        enabled=False,
        required=False,
        kind="manual",
        manual_drop_dir="phmsa/manual",
    )
    new = source(id="phmsa_pipeline_incidents", kind="manual", manual_drop_dir="phmsa")
    refresh(tmp_path, _no_network, old)
    output = tmp_path / "output"
    assert (output / ".phmsa.refresh.lock").is_file()

    summary = refresh(tmp_path, _no_network, new)
    assert summary["sources"][0]["status"] == "manual_pending"
    assert summary["sources"][0]["files"] == []
    assert summary["required_failures"] == [new["id"]]
    assert summary["stale_manual_sources"] == [
        {"source_id": new["id"], "newest_file_utc": None, "age_days": None}
    ]
    args = ["--config", str(tmp_path / "sources.yml"), "--output-root", str(output)]
    assert main(args) == 1

    (output / "phmsa/manual.zip").write_bytes(archive())
    summary = refresh(tmp_path, _no_network, new)
    assert summary["sources"][0]["status"] == "manual_present"
    assert [f["name"] for f in summary["sources"][0]["files"]] == ["manual.zip"]
    assert summary["required_failures"] == []


@pytest.mark.parametrize(
    "invalid",
    [
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        np.int32(1),
        None,
        timedelta(days=1),
        np.timedelta64(1, "D"),
        NOW,
        np.datetime64("2024-01-01"),
        1j,
        "",
        "../escape",
        "bad-id",
    ],
)
def test_publication_lock_rejects_invalid_source_ids(tmp_path, invalid):
    with pytest.raises(ValueError):
        with _publication_lock(tmp_path, invalid):
            pass
    assert not list(tmp_path.iterdir())


def test_interrupted_publication_leaves_no_lock_in_drop_folder(tmp_path):
    # Stop after creating the lock, before the first manifest is written.
    with _publication_lock(tmp_path / "output", "phmsa"):
        pass
    new = source(id="phmsa_pipeline_incidents", kind="manual", manual_drop_dir="phmsa")
    summary = refresh(tmp_path, _no_network, new)
    assert summary["sources"][0]["files"] == []
    assert summary["required_failures"] == [new["id"]]


def test_manual_drop_cannot_alias_output_root(tmp_path):
    output = tmp_path / "output"
    output.mkdir()
    (output / ".phmsa.refresh.lock").touch()
    try:
        (output / "inbox").symlink_to(output, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are unavailable")
    row = source(kind="manual", manual_drop_dir="inbox")
    summary = refresh(tmp_path, _no_network, row)
    assert summary["sources"][0]["status"] == "failed"
    assert summary["sources"][0]["files"] == []


@pytest.mark.parametrize("removed", [False, True])
def test_other_source_latest_is_not_a_manual_download(tmp_path, removed):
    other = source(id="feed")
    manual = source(id="drop", kind="manual", manual_drop_dir="feed")
    refresh(tmp_path, response_handler(archive()), other)
    assert (tmp_path / "output/feed/latest.json").is_file()
    # Older refreshes kept the lock alongside latest.json.
    (tmp_path / "output/feed/.refresh.lock").touch()
    rows = (manual,) if removed else (other, manual)
    summary = refresh(tmp_path, response_handler(archive()), *rows)
    assert summary["sources"][-1]["status"] == "manual_pending"
    assert summary["sources"][-1]["files"] == []
    assert summary["required_failures"] == ["drop"]


@pytest.mark.parametrize("folder", ["synthetic/manual", "inbox"])
def test_genuine_latest_json_in_a_separate_drop_folder_counts(tmp_path, folder):
    row = source(kind="manual", manual_drop_dir=folder)
    drop = tmp_path / "output" / folder
    drop.mkdir(parents=True)
    # This is not a publisher month.
    (drop / "2026-13").mkdir()
    (drop / "2026-13/manifest.json").write_text("{}")
    (drop / "latest.json").write_text("{}")
    (drop / ".refresh.lock").write_bytes(b"")
    summary = refresh(tmp_path, _no_network, row)
    assert summary["sources"][0]["status"] == "manual_present"
    assert [f["name"] for f in summary["sources"][0]["files"]] == [
        ".refresh.lock",
        "latest.json",
    ]


def _investigations_zip(text: str) -> bytes:
    stream = io.BytesIO()
    with ZipFile(stream, "w") as z:
        z.writestr("IncInvRawData/mv_acc_investigations.txt", text)
    return stream.getvalue()


@pytest.mark.parametrize(
    "body",
    [
        "DATE_OCCURRED,AREA_BLOCK,PANEL_DISTRICT\r1/2/2024,MC 1,PANEL\r",
        "DATE_OCCURRED,AREA_BLOCK,PANEL_DISTRICT\n"
        + '1/2/2024,MC 1,"PANEL\n'
        + "1/3/2024,MC 2,DISTRICT\n" * 20000,
        "DATE_OCCURRED,AREA_BLOCK,PANEL_DISTRICT\n"
        + '1/2/2024,MC 1,"PANEL\n'
        + "1/3/2024,MC 2,DISTRICT\n" * 3,
        'DATE_OCCURRED,AREA_BLOCK,PANEL_DISTRICT\n1/2/2024,MC 1,"PANEL',
        "DATE_OCCURRED\tAREA_BLOCK\tPANEL_DISTRICT\n"
        + '1/2/2024\tMC 1\t"PANEL\n'
        + "1/3/2024\tMC 2\tDISTRICT\n" * 3,
    ],
    ids=[
        "bare-carriage-return",
        "unterminated-quote-past-field-limit",
        "unterminated-quote-under-field-limit",
        "unterminated-quote-at-eof",
        "unterminated-quote-tab-delimited",
    ],
)
def test_malformed_investigation_csv_is_unexpected_content(tmp_path, body):
    valid = _investigations_zip(
        "DATE_OCCURRED,AREA_BLOCK,PANEL_DISTRICT\n1/2/2024,MC 1,PANEL\n"
    )
    bad = _investigations_zip(body)

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.path == "/inv.zip":
            return httpx.Response(200, content=state["inv"])
        return httpx.Response(200, content=archive())

    inv = source(
        id="bsee_incident_investigations", urls=["https://example.org/inv.zip"]
    )
    other = source(id="other", urls=["https://example.org/other.zip"])
    state = {"inv": valid}
    refresh(tmp_path, handle, inv, other)
    latest = tmp_path / "output/bsee_incident_investigations/latest.json"
    before = latest.read_bytes()
    state["inv"] = bad
    result = refresh(tmp_path, handle, inv, other, month="2026-12")
    by_id = {s["source_id"]: s for s in result["sources"]}
    assert by_id["bsee_incident_investigations"]["status"] == "unexpected_content"
    assert "malformed investigation records" in (
        by_id["bsee_incident_investigations"]["files"][0]["reason"]
    )
    assert by_id["other"]["status"] == "unchanged"
    assert result["required_failures"] == ["bsee_incident_investigations"]
    assert latest.read_bytes() == before
    assert (tmp_path / "output/other/2026-12/manifest.json").is_file()


@pytest.mark.parametrize(
    "body",
    [
        'DATE_OCCURRED,AREA_BLOCK,PANEL_DISTRICT\n1/2/2024,MC 1,"PANEL\nA"\n',
        'DATE_OCCURRED,AREA_BLOCK,PANEL_DISTRICT\n1/2/2024,MC 1,12" PANEL\n',
        'DATE_OCCURRED,AREA_BLOCK,PANEL_DISTRICT\n1/2/2024,MC 1,"A ""B"""\n',
        'DATE_OCCURRED\tAREA_BLOCK\tPANEL_DISTRICT\n1/2/2024\tMC 1\t"PANEL"\n',
    ],
    ids=["quoted-multiline", "quote-in-bare-field", "doubled-quotes", "tab-quoted"],
)
def test_well_formed_quoting_passes_investigation_check(body):
    members = check_content(
        _investigations_zip(body), "zip", require_investigations=True
    )
    assert len(members) == 1


MAIB = (
    "https://www.gov.uk/api/search.json?filter_format=maib_report&count=1500"
    "&order=-public_timestamp&fields=title,link,public_timestamp,description"
)
SHIPPED_UA = (
    "worldenergydata-hse-refresh/1 (+https://github.com/vamseeachanta/worldenergydata)"
)


def _robots_case(tmp_path, rules, url=MAIB, agent=UA, *, redirect_to=None):
    requested = []

    def handle(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=rules)
        requested.append(str(request.url))
        if redirect_to and request.url == url:
            return httpx.Response(302, headers={"Location": redirect_to})
        return httpx.Response(200, json={"results": []})

    path = config_file(
        tmp_path, source(id="uk_maib_reports", expect="json", urls=[url])
    )
    text = path.read_text(encoding="utf-8").replace(UA, agent)
    path.write_text(text, encoding="utf-8")
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        result = run_refresh(
            load_config(path),
            tmp_path / "output",
            client=client,
            now=NOW,
            sleep=lambda _: None,
        )
    published = (tmp_path / "output/uk_maib_reports/latest.json").exists()
    return requested, result, published


@pytest.mark.parametrize(
    "rule,allowed",
    [
        ("Disallow: /api/search.json?filter_format=maib_report*$", False),
        ("Disallow: " + MAIB.removeprefix("https://www.gov.uk") + "$", False),
        ("Disallow: /api/search.json?filter_format=maib_report$", True),
        ("Disallow: /api/search.json?count=1500*$", True),
    ],
)
def test_robots_end_anchor_after_query(tmp_path, rule, allowed):
    rules = f"User-agent: *\nDisallow: /api/\nAllow: /api/search.json\n{rule}\n"
    requested, result, published = _robots_case(tmp_path, rules)
    assert (len(requested), published) == ((1, True) if allowed else (0, False))
    assert result["required_failures"] == ([] if allowed else ["uk_maib_reports"])


@pytest.mark.parametrize(
    "url_text,rule_text",
    [
        ("maib%5Freport", "maib_report"),
        ("maib_report", "maib%5Freport"),
        ("maib%5freport", "maib%5Freport"),
        ("%6Daib_report", "maib_report"),
    ],
)
def test_robots_decode_unreserved_query_characters(tmp_path, url_text, rule_text):
    url = MAIB.replace("maib_report", url_text)
    rules = f"User-agent: *\nDisallow: /api/search.json?filter_format={rule_text}\n"
    requested, result, published = _robots_case(tmp_path, rules, url)
    assert (requested, published) == ([], False)
    assert result["counts"] == {"disallowed_by_robots": 1}


@pytest.mark.parametrize(
    "target,pattern,redirect",
    [
        # RFC 9309, Figure 6. A literal star is unsafe as a local filename,
        # so reach that path via a redirect from a safe filename.
        ("/path/foo-$", "/path/foo-%24", False),
        ("/path/file-with-a-*.html", "/path/file-with-a-%2A.html", True),
        ("/api/search.json?q=*", "/api/search.json?q=%2A", False),
        ("/api/reports?$select=id", "/api/reports?%24select=", False),
        ("/api/search.json?q=*$", "/api/*?q=%2a%24$", True),
    ],
)
def test_robots_encoded_literals_block_publication(tmp_path, target, pattern, redirect):
    url = "https://example.org" + ("/start.json" if redirect else target)
    rules = f"User-agent: *\nDisallow: {pattern}\n"
    requested, result, published = _robots_case(
        tmp_path, rules, url, SHIPPED_UA, redirect_to=target if redirect else None
    )
    assert requested == ([url] if redirect else [])
    assert result["counts"] == {"disallowed_by_robots": 1}
    assert result["required_failures"] == ["uk_maib_reports"]
    assert not published


@pytest.mark.parametrize("literal,suffix", [("*", "A"), ("$", "4")])
def test_robots_wildcard_cannot_split_an_encoded_literal(literal, suffix):
    from worldenergydata.hse.monthly_refresh_fetch import robots_allowed

    rules = f"User-agent: *\nDisallow: /\nAllow: /*{suffix}$\n".encode()
    for value in (literal, f"%{ord(literal):02X}"):
        assert not robots_allowed(rules, SHIPPED_UA, f"https://example.org/{value}")


def test_robots_reserved_encoding_stays_distinct(tmp_path):
    # %26 is a reserved "&", so it must not match a literal "&" rule.
    rules = "User-agent: *\nDisallow: /api/search.json?filter_format=maib_report%26\n"
    requested, _, published = _robots_case(tmp_path, rules)
    assert (len(requested), published) == (1, True)


@pytest.mark.parametrize(
    "group,allowed",
    [
        ("User-agent: GitHub\nAllow: /", False),
        ("User-agent: OtherBot\nAllow: /", False),
        ("User-agent: vamseeachanta\nAllow: /", False),
        ("User-agent: WorldEnergyData-HSE-Refresh\nAllow: /", True),
        ("User-agent: worldenergydata-hse-refresh/2.0\nAllow: /", True),
        ("User-agent: worldenergydata\nAllow: /", False),
    ],
)
def test_robots_group_matches_product_token_only(tmp_path, group, allowed):
    rules = f"User-agent: *\nDisallow: /api/\n\n{group}\n"
    requested, result, published = _robots_case(tmp_path, rules, agent=SHIPPED_UA)
    assert (len(requested), published) == ((1, True) if allowed else (0, False))
    assert result["counts"] == {("success" if allowed else "disallowed_by_robots"): 1}


def test_robots_merges_groups_for_one_token(tmp_path):
    rules = (
        "User-agent: worldenergydata-hse-refresh\nAllow: /\n\n"
        "User-agent: *\nAllow: /api/\n\n"
        "User-agent: worldenergydata-hse-refresh\nDisallow: /api/search.json\n"
    )
    requested, _, published = _robots_case(tmp_path, rules, agent=SHIPPED_UA)
    assert (requested, published) == ([], False)


@pytest.mark.parametrize(
    "agent",
    ["/1 (+https://example.org)", "bot2/1", "(bot)", "bot.name/1"],
)
def test_user_agent_needs_product_token(tmp_path, agent):
    path = config_file(tmp_path)
    path.write_text(path.read_text().replace(UA, agent), encoding="utf-8")
    with pytest.raises(ValueError, match="user_agent"):
        load_config(path)


BAD_INPUTS = [
    None,
    True,
    np.bool_(True),
    np.int32(1),
    float("nan"),
    1 + 2j,
    timedelta(1),
    np.timedelta64(1, "D"),
    datetime(2026, 1, 1),
    np.ma.masked,
    "",
    "not a url",
    "http://example.org/x",
]


@pytest.mark.parametrize("bad", BAD_INPUTS)
@pytest.mark.parametrize("position", [0, 1, 2])
def test_robots_allowed_refuses_malformed_inputs(bad, position):
    from worldenergydata.hse.monthly_refresh_fetch import robots_allowed

    args = [b"User-agent: *\nAllow: /\n", UA, "https://example.org/x"]
    if position == 0 and bad == "":
        bad = "text"  # robots rules must be bytes, so any text is refused
    if position == 1 and bad == "not a url":
        bad = "9bot/1"  # "not a url" starts with the valid token "not"
    args[position] = bad
    with pytest.raises(ValueError):
        robots_allowed(*args)


def test_robots_allowed_rules_without_a_group_and_other_records():
    from worldenergydata.hse.monthly_refresh_fetch import robots_allowed

    url = "https://example.org/a/b.zip?x=1#frag"
    assert robots_allowed(b"Disallow: /\n", UA, url)
    policy = b"User-agent: *\nCrawl-delay: 5\nUser-agent: other\nDisallow: /a/\n"
    assert not robots_allowed(policy, UA, url)
    assert robots_allowed(b"User-agent: *\nDisallow:\n", UA, url)
    assert not robots_allowed(b"User-agent: *\nDisallow: /a/b.zip?x=1$\n", UA, url)
    assert robots_allowed(b"User-agent: *\nDisallow: /a/b.zip$\n", UA, url)
    cafe = "https://example.org/caf\u00e9"
    assert not robots_allowed(b"User-agent: *\nDisallow: /caf%C3%A9\n", UA, cafe)
