"""Raw -> normalized -> curated pipeline for Oklahoma OCC data (#740)."""

from __future__ import annotations

import argparse
import hashlib
import json
import zlib
from datetime import datetime, timezone
from os import PathLike
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

import yaml
from openpyxl.reader.excel import ExcelReader
from openpyxl.xml.constants import REL_NS

from worldenergydata.modules.state_regulators.fetch.http import urlopen
from worldenergydata.modules.state_regulators.fetch.policy import (
    FetchConfig,
    origin_of,
)
from worldenergydata.modules.state_regulators.fetch.storage import validate_response
from worldenergydata.modules.state_regulators.oklahoma_occ.parsers import (
    CORE_COLUMNS,
    READ_COLUMNS,
    _validate_columns,
    build_pressure_observations,
    build_quality_stats,
    read_completion_workbook,
)


def load_config(config_path: str | Path) -> dict:
    with Path(config_path).open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def download_source(
    url: str,
    destination: str | Path,
    timeout: float = 120,
    *,
    source_name: str = "auto",
) -> dict:
    """Download one OCC workbook and replace ``destination`` only when complete.

    Accepted inputs: ``url`` is HTTP(S) text without credentials or fragment
    (``origin_of``); ``destination`` is a ``str`` or path ending ``.xlsx``,
    because OCC publishes both configured sources as workbooks; ``timeout``
    is a finite positive int or float, NumPy ``float64`` included as a float
    subclass (the fetch package's rule in ``FetchConfig``, which refuses
    booleans, NumPy integers, ``np.timedelta64``, NaN, infinity and other
    types). Pass the configured source key, ``completion_workbook`` or
    ``completion_dictionary``. Standalone calls default to ``auto``, which
    requires a completion unless the URL names a known dictionary file.
    Invalid arguments are refused before any request or file write.

    The staged file replaces the previous workbook only if the response is a
    200 (RFC 9110, section 15.3.7: the length of a 206 response counts only
    the part sent, so it cannot show the file is complete), carries no
    ``Content-Range``, matches any ``Content-Length``, passes
    ``validate_response`` and opens as a workbook whose every member passes
    its ZIP CRC check. The declared active tab must resolve to an internal
    worksheet that no other tab targets. All rows must be readable. A completion
    needs every core header exactly once, no other column the reader uses
    (``READ_COLUMNS``, depths included) more than once, and a populated core
    cell below them.
    A dictionary needs one populated cell anywhere. Zero counts as data,
    blank text does not. Otherwise ``OSError`` leaves the previous file unchanged.
    """
    if not isinstance(url, str):
        raise TypeError("url must be text")
    origin_of(url)
    if not isinstance(source_name, str) or source_name not in (
        "auto",
        "completion_workbook",
        "completion_dictionary",
    ):
        raise ValueError("Unknown OCC workbook source")
    if source_name == "auto":
        completion = Path(urlsplit(url).path).name.lower() not in {
            "dictionary.xlsx",
            "completions-wells-formations-data-dictionary.xlsx",
        }
    else:
        completion = source_name == "completion_workbook"
    if not isinstance(destination, (str, PathLike)):
        raise TypeError("destination must be a str or path")
    path = Path(destination)
    if path.suffix.lower() != ".xlsx":
        raise ValueError("destination must be an .xlsx workbook path")
    FetchConfig(cache_root=path.parent, user_agent="worldenergydata", timeout=timeout)
    path.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    size = 0
    with TemporaryDirectory(dir=path.parent) as staging:
        pending = Path(staging) / path.name
        with urlopen(url, timeout=timeout) as response, pending.open("wb") as handle:
            headers = response.headers
            status = response.status
            while chunk := response.read(1 << 20):
                handle.write(chunk)
                digest.update(chunk)
                size += len(chunk)
        expected = headers.get("Content-Length")
        if status != 200 or headers.get("Content-Range") is not None:
            raise OSError(f"Partial or non-200 OCC download (HTTP {status})")
        if not size or (
            expected is not None
            and (not expected.strip().isdecimal() or size != int(expected))
        ):
            raise OSError(
                f"Incomplete OCC download ({size} bytes, expected {expected})"
            )
        try:
            validate_response(url, pending.read_bytes(), dict(headers), status)
            reader = ExcelReader(pending, read_only=True, data_only=True)
            with reader.archive as archive:
                damaged = archive.testzip()
                if damaged is not None:
                    raise BadZipFile(f"CRC check failed for {damaged}")
                reader.read()
                book = reader.wb
                # openpyxl skips missing ZIP members. Resolve the active tab
                # against the original declarations before trusting book.active.
                active = next(
                    (v.activeTab for v in book.views if v.activeTab is not None), 0
                )
                if not 0 <= active < len(reader.parser.sheets):
                    raise ValueError("Missing active worksheet")
                declared = reader.parser.sheets[active]
                relation = reader.parser.rels[declared.id]
                if (
                    relation.Type != f"{REL_NS}/worksheet"
                    or relation.TargetMode not in (None, "Internal")
                    or relation.Target not in archive.namelist()
                ):
                    raise ValueError("Invalid active worksheet relationship")
                # openpyxl resolves relative targets against the workbook.
                if any(
                    reader.parser.rels[other.id].Target == relation.Target
                    for other in reader.parser.sheets
                    if other is not declared
                ):
                    raise ValueError("Shared active worksheet target")
                sheet = book.active
                if sheet not in book.worksheets or sheet.title != declared.name:
                    raise ValueError("Missing active worksheet")
                # Read-only mode defers worksheet parsing until row iteration.
                sheet.reset_dimensions()
                rows = sheet.iter_rows(values_only=True)
                if completion:
                    header = next(rows, ())
                    # A repeated optional column (a second depth header, say)
                    # would let the reader keep the wrong copy.
                    _validate_columns(
                        header, CORE_COLUMNS, path.name, set(READ_COLUMNS)
                    )
                has_data = False
                for row in rows:
                    # Keep reading through the end to detect truncated XML.
                    if has_data:
                        continue
                    if completion:
                        row = (
                            v for name, v in zip(header, row) if name in CORE_COLUMNS
                        )
                    has_data = any(
                        value is not None
                        and (not isinstance(value, str) or value.strip())
                        for value in row
                    )
                if not has_data:
                    if completion:
                        raise ValueError("Missing completion record")
                    raise ValueError("Empty active worksheet")
        except (
            ValueError,
            BadZipFile,
            ParseError,
            IndexError,
            KeyError,
            OSError,
            EOFError,
            zlib.error,
        ) as error:
            raise OSError(
                f"OCC download is not a complete workbook: {error}"
            ) from error
        pending.replace(path)
        return {
            "url": url,
            "path": str(path),
            "size_bytes": size,
            "sha256": digest.hexdigest(),
            "last_modified": headers.get("Last-Modified"),
            "etag": headers.get("ETag"),
            "downloaded_at": datetime.now(timezone.utc).isoformat(),
        }


def write_manifest(config: dict, base_dir: str | Path, downloads: list[dict]) -> dict:
    """Write raw/source provenance for configured OCC files."""
    base = Path(base_dir)
    raw_dir = base / config["storage"]["raw_dir"]
    raw_dir.mkdir(parents=True, exist_ok=True)
    by_url = {item["url"]: item for item in downloads}
    entries = {}
    for name, source in config["sources"].items():
        raw_path = raw_dir / source["raw_path"]
        downloaded = by_url.get(source["url"], {})
        entries[name] = {
            "source_url": source["url"],
            "raw_path": str(raw_path),
            "sha256": downloaded.get("sha256") or _sha256(raw_path),
            "size_bytes": downloaded.get("size_bytes") or raw_path.stat().st_size,
            "refresh": source["refresh"],
            "last_modified": downloaded.get("last_modified"),
            "etag": downloaded.get("etag"),
            "downloaded_at": downloaded.get("downloaded_at"),
            "manifest_written_at": datetime.now(timezone.utc).isoformat(),
        }
    (raw_dir / "manifest.json").write_text(
        json.dumps(entries, indent=2), encoding="utf-8"
    )
    return entries


def run_pipeline(config_path: str | Path) -> dict:
    """Run the OCC sources named by a YAML configuration file path."""
    config = load_config(config_path)
    base_dir = Path(config["storage"]["base_dir"])
    raw_dir = base_dir / config["storage"]["raw_dir"]
    normalized_dir = base_dir / config["storage"]["normalized_dir"]
    curated_dir = base_dir / config["storage"]["curated_dir"]
    downloads = []
    for name, source in config["sources"].items():
        downloads.append(
            download_source(
                source["url"], raw_dir / source["raw_path"], source_name=name
            )
        )
    manifest = write_manifest(config, base_dir, downloads)

    completions = read_completion_workbook(
        raw_dir / config["sources"]["completion_workbook"]["raw_path"]
    )
    observations = build_pressure_observations(
        completions, config["pressure_observations"]
    )
    quality = build_quality_stats(
        completions, observations, config["pressure_observations"]
    )
    quality["manifest_sources"] = sorted(manifest)

    completions_dir = normalized_dir / "completions"
    completions_dir.mkdir(parents=True, exist_ok=True)
    completions.to_parquet(completions_dir / "completion_pressure_rows.parquet")

    pressure_dir = curated_dir / "pressure"
    pressure_dir.mkdir(parents=True, exist_ok=True)
    observations.to_parquet(pressure_dir / "well_pressure_observations.parquet")
    (pressure_dir / "oklahoma_occ_pressure_observation_quality.json").write_text(
        json.dumps(quality, indent=2), encoding="utf-8"
    )
    return {"manifest": manifest, "quality": quality}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description="Oklahoma OCC ingest (#740)")
    parser.add_argument("--config", default="config/oklahoma_occ.yml")
    args = parser.parse_args()
    result = run_pipeline(args.config)
    print(json.dumps(result["manifest"], indent=2))


if __name__ == "__main__":
    main()
