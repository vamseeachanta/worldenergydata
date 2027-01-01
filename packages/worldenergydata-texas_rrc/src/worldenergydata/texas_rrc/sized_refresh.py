"""Size-limited refresh of one Texas RRC GoDrive file source.

The Commission's GoDrive pages list each file with its size. This module reads
that size first and refuses a download above the limit (2 GiB at most; GoDrive
labels such as ``3.43 GB`` are binary units: 3,679,665,630 bytes is shown as
3.43 GB). It also stops a download whose bytes pass the limit, in case a label
is wrong.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from worldenergydata.texas_rrc.godrive import (
    GoDriveDirectoryParser,
    _extract_row_count,
)
from worldenergydata.texas_rrc.raw_transport import DownloadedArtifact, UrlLibTransport

HARD_LIMIT_BYTES = 2 * 1024**3
_UNITS = {"B": 1, "KB": 1024, "MB": 1024**2, "GB": 1024**3, "TB": 1024**4}


class DownloadTooLarge(ValueError):
    """A file is larger than the allowed download size."""


@dataclass(frozen=True)
class ListedFile:
    """One row of a GoDrive listing, any file type."""

    filename: str
    modified_label: str
    size_label: str
    size_bytes: int | None


@dataclass(frozen=True)
class SizedPlan:
    """What a size-limited refresh would fetch, decided before any download."""

    source_id: str
    filename: str | None
    modified_label: str | None
    size_label: str | None
    size_bytes: int | None
    max_bytes: int
    allowed: bool
    reason: str


def parse_size_label(label: str) -> int | None:
    """Turn a GoDrive size label (``473.55 MB``) into bytes; ``None`` if unreadable."""
    match = re.fullmatch(r"\s*([\d.,]+)\s*([KMGT]?B)\s*", label or "", re.IGNORECASE)
    if not match:
        return None
    number = float(match.group(1).replace(",", ""))
    return int(number * _UNITS[match.group(2).upper()])


class _AnyFileParser(GoDriveDirectoryParser):
    """The directory parser keeps only zip rows; a file source may be CSV or DAT."""

    def _capture_link(self) -> None:
        self._row["filename"] = "".join(self._active_link_text).strip()
        self._row["command_id"] = self._active_link_id
        self._active_link_id = None
        self._active_link_text = []


def list_godrive_files(html_text: str) -> tuple[tuple[ListedFile, ...], int]:
    """Return every listed file and the page's total row count."""
    parser = _AnyFileParser(page_first=0)
    parser.feed(html_text)
    files = tuple(
        ListedFile(
            filename=entry.filename,
            modified_label=entry.modified_label,
            size_label=entry.size_label,
            size_bytes=parse_size_label(entry.size_label),
        )
        for entry in parser.entries
    )
    return files, _extract_row_count(html_text)


def _target_file(
    entry: dict[str, Any], files: tuple[ListedFile, ...]
) -> ListedFile | None:
    pattern = entry.get("remote_filename_pattern")
    if pattern:
        dated = [
            (re.fullmatch(pattern, item.filename).group(1), item)
            for item in files
            if re.fullmatch(pattern, item.filename)
        ]
        return max(dated, key=lambda pair: pair[0])[1] if dated else None
    wanted = entry.get("snapshot_filename")
    return next((item for item in files if item.filename == wanted), None)


def plan_sized_refresh(
    source_id: str,
    entry: dict[str, Any],
    listing_html: str,
    max_bytes: int = HARD_LIMIT_BYTES,
) -> SizedPlan:
    """Decide from the listing alone whether the file may be fetched."""
    if not 0 < max_bytes <= HARD_LIMIT_BYTES:
        raise ValueError(f"max_bytes must be between 1 and {HARD_LIMIT_BYTES}")
    if entry.get("download_strategy") != "official_godrive_file":
        return SizedPlan(
            source_id,
            None,
            None,
            None,
            None,
            max_bytes,
            False,
            "only single-file GoDrive sources are supported",
        )
    files, row_count = list_godrive_files(listing_html)
    if entry.get("remote_filename_pattern") and len(files) < row_count:
        return SizedPlan(
            source_id,
            None,
            None,
            None,
            None,
            max_bytes,
            False,
            f"listing shows {len(files)} of {row_count} files; newest may be missing",
        )
    target = _target_file(entry, files)
    if target is None:
        return SizedPlan(
            source_id,
            None,
            None,
            None,
            None,
            max_bytes,
            False,
            "expected file is not on the listing",
        )
    if target.size_bytes is None:
        return SizedPlan(
            source_id,
            target.filename,
            target.modified_label,
            target.size_label,
            None,
            max_bytes,
            False,
            "listed size is unreadable",
        )
    if target.size_bytes > max_bytes:
        return SizedPlan(
            source_id,
            target.filename,
            target.modified_label,
            target.size_label,
            target.size_bytes,
            max_bytes,
            False,
            f"listed size {target.size_label} is above the {max_bytes:,}-byte limit",
        )
    return SizedPlan(
        source_id,
        target.filename,
        target.modified_label,
        target.size_label,
        target.size_bytes,
        max_bytes,
        True,
        "within limit",
    )


class CappedTransport(UrlLibTransport):
    """GoDrive transport that stops writing once ``max_bytes`` is passed."""

    def __init__(self, max_bytes: int = HARD_LIMIT_BYTES, opener_factory=None):
        if not 0 < max_bytes <= HARD_LIMIT_BYTES:
            raise ValueError(f"max_bytes must be between 1 and {HARD_LIMIT_BYTES}")
        super().__init__(opener_factory=opener_factory)
        self.max_bytes = max_bytes

    def _stream_response_to_artifact(
        self,
        response,
        output_path: Path,
        expected_filename: str | None = None,
    ) -> DownloadedArtifact:
        headers = {key.lower(): value for key, value in response.headers.items()}
        UrlLibTransport._validate_artifact_response(
            response.status, headers, expected_filename=expected_filename
        )
        declared = headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > self.max_bytes:
            raise DownloadTooLarge(
                f"server declares {int(declared):,} bytes, limit {self.max_bytes:,}"
            )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        sha256 = hashlib.sha256()
        byte_size = 0
        try:
            with output_path.open("wb") as stream:
                while chunk := response.read(1024 * 1024):
                    byte_size += len(chunk)
                    if byte_size > self.max_bytes:
                        raise DownloadTooLarge(
                            f"download passed the {self.max_bytes:,}-byte limit"
                        )
                    sha256.update(chunk)
                    stream.write(chunk)
        except DownloadTooLarge:
            output_path.unlink(missing_ok=True)
            raise
        UrlLibTransport._validate_content_length(headers, byte_size)
        return DownloadedArtifact(
            headers=headers,
            effective_url=response.geturl(),
            checksum_sha256=sha256.hexdigest(),
            byte_size=byte_size,
            remote_filename=expected_filename,
        )


__all__ = [
    "CappedTransport",
    "DownloadTooLarge",
    "HARD_LIMIT_BYTES",
    "ListedFile",
    "SizedPlan",
    "list_godrive_files",
    "parse_size_label",
    "plan_sized_refresh",
]
