"""HTTP-only opening for direct-source downloads, including redirected requests."""

import hashlib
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


def check_length(size: int, length: str | None) -> None:
    if length is not None and int(length) != size:
        raise ValueError("Response size does not match Content-Length")


def save_download(response, path: Path) -> tuple[int, str]:
    """Stream beside the destination and publish only after a complete read."""
    digest = hashlib.sha256()
    size = 0
    with TemporaryDirectory(dir=path.parent) as directory:
        pending = Path(directory) / path.name
        with pending.open("wb") as handle:
            while chunk := response.read(1 << 20):
                handle.write(chunk)
                digest.update(chunk)
                size += len(chunk)
        check_length(size, response.headers.get("Content-Length"))
        pending.replace(path)
    return size, digest.hexdigest()
