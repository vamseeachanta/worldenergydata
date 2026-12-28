"""HTTP-only opening for direct-source downloads, including redirected requests."""

import hashlib
from collections.abc import Mapping
from email.message import Message
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener


def _require_http(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise ValueError("An HTTP(S) source URL is required")


class _HTTPRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _require_http(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def urlopen(url: str, timeout: int = 120):
    """Reject non-HTTP schemes before opening the source or any redirect."""
    _require_http(url)
    return build_opener(_HTTPRedirects()).open(url, timeout=timeout)


def check_length(size: int, headers: Mapping[str, str] | Message, status: int) -> None:
    """Require HTTP 200, positive byte count and complete, unambiguous framing.

    Accept integer status and size from urllib and text header fields. Each
    repeated or comma-separated decimal length must equal the bytes read.
    """
    if not isinstance(status, int) or status != 200:
        raise ValueError("Cannot use a non-200 response")
    if type(size) is not int or size <= 0:
        raise ValueError("Cannot use an empty payload")
    if not isinstance(headers, (Mapping, Message)):
        raise ValueError("Expected HTTP headers")
    for name, value in headers.items():
        if not isinstance(name, str) or not isinstance(value, str):
            raise ValueError("Expected text HTTP headers")
        if name.lower() == "content-range":
            raise ValueError("Cannot use a ranged response")
        if name.lower() == "content-length":
            for item in value.split(","):
                length = item.strip(" \t")
                if (
                    not length.isascii()
                    or not length.isdecimal()
                    or int(length) != size
                ):
                    raise ValueError("Response size does not match Content-Length")


def save_download(response, path: Path) -> tuple[int, str]:
    """Save a complete binary urllib response to a destination file Path."""
    digest = hashlib.sha256()
    size = 0
    with TemporaryDirectory(dir=path.parent) as directory:
        pending = Path(directory) / path.name
        with pending.open("wb") as handle:
            while chunk := response.read(1 << 20):
                handle.write(chunk)
                digest.update(chunk)
                size += len(chunk)
        check_length(size, response.headers, response.getcode())
        pending.replace(path)
    return size, digest.hexdigest()
