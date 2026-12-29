# ABOUTME: Refuse a web page that a regulator serves in place of a data file.
# ABOUTME: Shared by the Alberta (AER/Petrinex) and British Columbia (BCER) clients.

"""Detect an HTML page sent with status 200 where a data file was expected.

A regulator that moves or retires a file often answers the old address with its
own web page and status 200. Saved as ``.csv`` or parsed as JSON, that page
either fails later with an unclear message or passes as data. The check follows
the Texas RRC client (worldenergydata PR #2339): it reads the start of the reply.
"""

_LEADING = b"\xef\xbb\xbf \t\r\n"
_WEB_PAGE_STARTS = (b"<!doctype html", b"<html", b"<?xml")


def is_web_page(first_bytes: bytes) -> bool:
    """Return True if a reply starts like an HTML (or XHTML) page."""
    if not isinstance(first_bytes, (bytes, bytearray)):
        return False
    start = first_bytes.lstrip(_LEADING)[:64].lower()
    return start.startswith(_WEB_PAGE_STARTS)


def refuse_web_page(first_bytes: bytes, url: str) -> None:
    """Raise ValueError naming ``url`` if the reply is a web page."""
    if is_web_page(first_bytes):
        raise ValueError(
            f"{url} returned an HTML page, not a data file; "
            "the address has probably moved"
        )


__all__ = ["is_web_page", "refuse_web_page"]
