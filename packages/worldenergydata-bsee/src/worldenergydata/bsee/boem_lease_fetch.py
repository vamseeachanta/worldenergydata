"""Fetch the four BOEM raw lease archives, validate them, then write (#1927).

Nothing is written until all four archives have downloaded and passed
validation: each is a readable ZIP, holds every member
:mod:`worldenergydata.bsee.boem_lease_history` reads, each member decodes as
strict cp1252 with the expected header and a consistent field count. The run
then writes into a new timestamped folder (an existing folder is never
overwritten) with ``manifest.json``: retrieval time, URL, archive size and
SHA-256, and per member the size, SHA-256 and data-row count.

Raw archives belong on external storage, not in git (about 12 MB per run).
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import time
import zipfile
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from worldenergydata.bsee.boem_lease_history import MEMBER_COLUMNS, read_member
from worldenergydata.bsee.lease_fetch import USER_AGENT

BOEM_HOST = "www.data.boem.gov"
ARCHIVES: dict[str, str] = {
    "LeaseOwnerRawData": f"https://{BOEM_HOST}/Leasing/Files/LeaseOwnerRawData.zip",
    "SerialRegRawData": f"https://{BOEM_HOST}/Leasing/Files/SerialRegRawData.zip",
    "LABRawData": f"https://{BOEM_HOST}/Leasing/Files/LABRawData.zip",
    "DeepQualRawData": f"https://{BOEM_HOST}/Other/Files/DeepQualRawData.zip",
}
TERMS_URLS = [
    "https://www.boem.gov/about-boem/disclaimer-liability-and-endorsement",
    "https://www.data.boem.gov/Main/HtmlPage.aspx?page=Disclaimer",
]
MAX_ARCHIVE_BYTES = 100 * 1024 * 1024
REQUEST_INTERVAL = 2.0
_CHALLENGE_MARKERS = (b"verify you are human", b"cf-chl-", b"captcha", b"access denied")

Reader = Callable[[str], bytes]


def _validate_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.netloc != BOEM_HOST:
        raise ValueError(f"Rejected BOEM source URL: {url!r}")


def http_read(url: str, *, sleep: Callable[[float], None] = time.sleep) -> bytes:
    """Download one archive sequentially, with one retry on server errors."""
    _validate_url(url)
    for attempt in range(2):
        sleep(REQUEST_INTERVAL)
        try:
            with httpx.stream(
                "GET",
                url,
                headers={"User-Agent": USER_AGENT},
                timeout=120,
                follow_redirects=False,
            ) as response:
                response.raise_for_status()
                body = bytearray()
                for chunk in response.iter_bytes(chunk_size=65536):
                    body.extend(chunk)
                    if len(body) > MAX_ARCHIVE_BYTES:
                        raise ValueError(f"{url} exceeds the download size limit")
                return bytes(body)
        except httpx.HTTPStatusError as error:
            code = error.response.status_code
            if code in {401, 403, 429}:
                raise PermissionError(f"BOEM refused automated access: HTTP {code}")
            if code < 500 or attempt:
                raise
        except (httpx.RequestError, TimeoutError):
            if attempt:
                raise
    raise RuntimeError("Download attempts exhausted")


def validate_archive(archive: str, body: bytes) -> dict[str, Any]:
    """Check one downloaded archive and return its manifest entry."""
    if body[:2] != b"PK":
        head = body[:65536].lower()
        if any(marker in head for marker in _CHALLENGE_MARKERS):
            raise PermissionError(f"{archive}: BOEM served an access challenge")
        raise ValueError(f"{archive}: download is not a ZIP archive")
    try:
        bundle = zipfile.ZipFile(io.BytesIO(body))
    except zipfile.BadZipFile as error:
        raise ValueError(f"{archive}: unreadable ZIP archive") from error
    with bundle:
        broken = bundle.testzip()
        if broken:
            raise ValueError(f"{archive}: CRC failure in {broken}")
        names = [n for n in bundle.namelist() if not n.endswith("/")]
        members = {}
        for member in (m for m in MEMBER_COLUMNS if m.startswith(archive + "/")):
            file_name = member.split("/", 1)[1].lower()
            matches = [n for n in names if n.rsplit("/", 1)[-1].lower() == file_name]
            if len(matches) != 1:
                raise ValueError(
                    f"{archive}: expected one {file_name}, found {matches}"
                )
            raw = bundle.read(matches[0])
            try:
                rows = sum(1 for _ in read_member(member, raw))
            except UnicodeDecodeError as error:
                raise ValueError(f"{member}: not cp1252 ({error})") from error
            if rows == 0:
                raise ValueError(f"{member}: no data rows")
            members[member] = {
                "zip_entry": matches[0],
                "size_bytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "data_rows": rows,
            }
    return {
        "source_url": ARCHIVES[archive],
        "file": f"{archive}.zip",
        "size_bytes": len(body),
        "sha256": hashlib.sha256(body).hexdigest(),
        "zip_entries": sorted(names),
        "members": members,
    }


def fetch_boem_lease_archives(
    destination: str | Path,
    *,
    read: Reader | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Download, validate, then write the four archives and ``manifest.json``.

    Returns the manifest. The run folder is ``destination/<UTC timestamp>``;
    ``destination/latest.json`` names the newest complete run.
    """
    reader = read or http_read
    retrieved = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    stamp = retrieved.strftime("%Y-%m-%dT%H%M%SZ")
    root = Path(destination)
    target = root / stamp
    if target.exists():
        raise FileExistsError(f"Retrieval folder already exists: {target}")

    bodies: dict[str, bytes] = {}
    entries: dict[str, Any] = {}
    for archive, url in ARCHIVES.items():
        _validate_url(url)
        bodies[archive] = reader(url)
        entries[archive] = validate_archive(archive, bodies[archive])

    manifest = {
        "source_id": "boem_lease_raw",
        "issue": 1927,
        "retrieved_utc": retrieved.isoformat().replace("+00:00", "Z"),
        "terms_urls": TERMS_URLS,
        "credit": "Source: Bureau of Ocean Energy Management (BOEM).",
        "encoding": "cp1252",
        "archives": entries,
    }
    partial = root / f".partial-{stamp}"
    if partial.exists():
        shutil.rmtree(partial)
    partial.mkdir(parents=True)
    try:
        for archive, body in bodies.items():
            path = partial / f"{archive}.zip"
            path.write_bytes(body)
            if (
                hashlib.sha256(path.read_bytes()).hexdigest()
                != entries[archive]["sha256"]
            ):
                raise OSError(f"Readback mismatch for {path.name}")
        (partial / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        os.replace(partial, target)
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    (root / "latest.json").write_text(
        json.dumps({"run": stamp, "manifest": f"{stamp}/manifest.json"}, indent=2)
        + "\n"
    )
    return manifest


def latest_run(destination: str | Path) -> Path:
    """Folder of the newest complete run under ``destination``."""
    root = Path(destination)
    pointer = root / "latest.json"
    if not pointer.is_file():
        raise FileNotFoundError(f"No BOEM lease retrieval under {root}")
    return root / json.loads(pointer.read_text())["run"]
