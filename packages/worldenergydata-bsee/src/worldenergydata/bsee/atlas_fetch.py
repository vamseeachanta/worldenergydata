"""Sequential BSEE Atlas retrieval; raw files stay in a caller-selected directory."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import subprocess
import time
import zipfile
from datetime import datetime, timezone
from html.parser import HTMLParser
from http.client import HTTPSConnection
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urljoin, urlparse

import openpyxl

from worldenergydata.bsee.atlas import TABLES, load_atlas

SOURCE_PAGE = "https://www.data.bsee.gov/Main/GandG.aspx"
TERMS_URL = "https://www.data.bsee.gov/Main/HtmlPage.aspx?page=Disclaimer"
TERMS = (
    "Source disclaimer: working database; errors may exist; not a legal document; "
    "not for navigational use. No explicit reuse licence is stated on the download page."
)
USER_AGENT = "worldenergydata/atlas public research; sequential retrieval"
MAX_ACCESS_DATABASE_BYTES = 64 * 1024 * 1024
MAX_WORKBOOK_BYTES = 64 * 1024 * 1024
# The 2023 exports come from the Access copy and need MDB Tools. Later editions
# are read from the Excel copy in the same archive, which needs no other program.
EDITIONS = (2023, 2024)
ACCESS_EDITIONS = (2023,)
EXPORT_TABLES = TABLES + ("2023xref_oper-comp",)


def export_tables(edition: int) -> tuple[str, ...]:
    """Return the exported table names of one edition."""
    return tuple(name.replace("2023", str(edition), 1) for name in EXPORT_TABLES)


class DownloadLinks(HTMLParser):
    def __init__(self, edition: int = 2023) -> None:
        super().__init__()
        self.edition = edition
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            href = dict(attrs).get("href")
            name = unquote(href or "").rsplit("/", 1)[-1].lower()
            if href and name == f"{self.edition} atlas update.zip":
                self.links.append(urljoin(SOURCE_PAGE, href))


def _request_bytes(url: str) -> bytes:
    parsed = urlparse(url)
    connection = HTTPSConnection("www.data.bsee.gov", timeout=120)
    try:
        target = parsed.path + ("?" + parsed.query if parsed.query else "")
        connection.request("GET", target, headers={"User-Agent": USER_AGENT})
        response = connection.getresponse()
        if response.status >= 300:
            raise HTTPError(
                url, response.status, response.reason, response.headers, None
            )
        return response.read()
    finally:
        connection.close()


def _download(url: str, destination: Path) -> dict[str, object]:
    if urlparse(url).scheme != "https" or urlparse(url).hostname != "www.data.bsee.gov":
        raise ValueError("download URL must be HTTPS on the public BSEE data site")
    for attempt in range(2):
        try:
            data = _request_bytes(url)
            destination.write_bytes(data)
            return file_record(destination, url)
        except HTTPError as error:
            # A refusal is final. No alternate host, headers or access route.
            if error.code < 500 or attempt:
                raise
        except (URLError, TimeoutError):
            if attempt:
                raise
        time.sleep(2)
    raise RuntimeError("download exhausted")


def file_record(path: Path, source_url: str) -> dict[str, object]:
    return {
        "file": path.name,
        "source_url": source_url,
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "size_bytes": path.stat().st_size,
        "terms_url": TERMS_URL,
        "terms": TERMS,
    }


def fetch_atlas(
    directory: Path,
    schema_path: Path,
    mdb_export: str = "mdb-export",
    edition: int = 2023,
) -> dict[str, object]:
    """Discover the ZIP, retain originals, export only the requested tables.

    The 2023 edition needs MDB Tools; no system installation is attempted.
    Existing output files are preserved by refusing to overwrite them.
    """
    if edition not in EDITIONS:
        raise ValueError(f"unsupported Atlas edition: {edition}")
    archive_name = f"atlas-{edition}.zip"
    directory.mkdir(parents=True, exist_ok=True)
    expected = [
        "source-page.html",
        "disclaimer.html",
        archive_name,
        f"atlas-{edition}.accdb",
        f"atlas-{edition}.xlsx",
        "manifest.json",
        "refusal.json",
        "handmade-fixture.json",
    ]
    expected += [f"{table}.csv" for table in export_tables(edition)]
    if any((directory / name).exists() for name in expected):
        raise FileExistsError("use a new data directory or reuse existing exports")
    records = []
    try:
        records.append(_download(SOURCE_PAGE, directory / "source-page.html"))
        parser = DownloadLinks(edition)
        parser.feed((directory / "source-page.html").read_text(encoding="utf-8"))
        links = sorted(set(parser.links))
        if len(links) != 1:
            raise ValueError(f"expected one discovered {edition} Atlas ZIP link")
        records.append(_download(TERMS_URL, directory / "disclaimer.html"))
        records.append(_download(links[0], directory / archive_name))
    except HTTPError as error:
        _record_refusal(directory, error, records)
        raise
    if edition in ACCESS_EDITIONS:
        records.extend(_export_tables(directory, links[0], mdb_export))
    else:
        records.extend(_export_workbook(directory, links[0], edition))
    atlas = load_atlas(directory, schema_path)
    manifest = {
        "source_id": "bsee-data-center",
        "edition": edition,
        "source_page": SOURCE_PAGE,
        "files": records,
        "row_counts": {name: len(rows) for name, rows in atlas.items()},
    }
    (directory / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return manifest


def _record_refusal(
    directory: Path, error: HTTPError, records: list[dict[str, object]]
) -> None:
    status = (
        "refused"
        if error.code in (401, 403, 429)
        else (
            "server_error"
            if error.code >= 500
            else "client_error"
            if error.code >= 400
            else "redirect_rejected"
        )
    )
    refusal = {
        "status": status,
        "http_status": error.code,
        "source_url": error.url,
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "files": records,
        "attribution_readiness": "unavailable",
    }
    (directory / "refusal.json").write_text(json.dumps(refusal, indent=2) + "\n")
    (directory / "handmade-fixture.json").write_text(
        json.dumps(
            {
                "synthetic": True,
                "table_names_only": list(TABLES),
                "rows": [],
                "note": "No downloaded columns or engineering attribution asserted.",
            },
            indent=2,
        )
        + "\n"
    )


def _export_tables(
    directory: Path, source_url: str, mdb_export: str
) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    with zipfile.ZipFile(directory / "atlas-2023.zip") as archive:
        members = [n for n in archive.namelist() if n.endswith(".accdb")]
        if len(members) != 1:
            raise ValueError("expected one Access database in Atlas ZIP")
        if archive.getinfo(members[0]).file_size > MAX_ACCESS_DATABASE_BYTES:
            raise ValueError("Access database exceeds size ceiling")
        (directory / "atlas-2023.accdb").write_bytes(archive.read(members[0]))
    records.append(file_record(directory / "atlas-2023.accdb", source_url))
    for table in EXPORT_TABLES:
        path = directory / f"{table}.csv"
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            subprocess.run(
                [
                    mdb_export,
                    "-D",
                    "%Y-%m-%d %H:%M:%S",
                    "-T",
                    "%Y-%m-%d %H:%M:%S",
                    str(directory / "atlas-2023.accdb"),
                    table,
                ],
                stdout=stream,
                check=True,
            )
        records.append(file_record(path, source_url))
    return records


def _cell(value: object) -> str:
    """Write a workbook cell the way the 2023 CSV exports write it."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value)


def _export_workbook(
    directory: Path, source_url: str, edition: int
) -> list[dict[str, object]]:
    """Export the named sheets of the archive's Excel copy as CSV files."""
    workbook_path = directory / f"atlas-{edition}.xlsx"
    with zipfile.ZipFile(directory / f"atlas-{edition}.zip") as archive:
        members = [
            name
            for name in archive.namelist()
            if name.lower() == f"{edition} atlas update.xlsx"
        ]
        if len(members) != 1:
            raise ValueError("expected one Atlas workbook in Atlas ZIP")
        if archive.getinfo(members[0]).file_size > MAX_WORKBOOK_BYTES:
            raise ValueError("Atlas workbook exceeds size ceiling")
        content = archive.read(members[0])
    workbook_path.write_bytes(content)
    records = [file_record(workbook_path, source_url)]
    workbook = openpyxl.load_workbook(
        io.BytesIO(content), read_only=True, data_only=True
    )
    try:
        for table in export_tables(edition):
            if table not in workbook.sheetnames:
                raise ValueError(f"Atlas workbook lacks sheet {table}")
            path = directory / f"{table}.csv"
            with path.open("x", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream, lineterminator="\n")
                for row in workbook[table].iter_rows(values_only=True):
                    if any(value is not None for value in row):
                        writer.writerow([_cell(value) for value in row])
            records.append(file_record(path, source_url))
    finally:
        workbook.close()
    return records
