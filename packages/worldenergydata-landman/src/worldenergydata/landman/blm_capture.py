"""Capture federal oil and gas lease records published by the BLM.

One small page is read from the public national lease layer, stored exactly as
received with its source record, and mapped to underwriting fields. A state is
read page by page across runs: each run starts after the highest OBJECTID of the
previous full page (``next_cursor``). The layer describes the administrative
status of federal leases. It is not a county title record. See
docs/data-sources/onshore/blm-capture.md.
"""

import argparse
import hashlib
import json
import re
import tempfile
from datetime import date, datetime, timedelta, timezone
from numbers import Integral
from pathlib import Path
from typing import Any, Optional

import httpx
import numpy as np

from worldenergydata.landman.exceptions import ProviderError

LAYER_URL = (
    "https://nlsdbpubgis.blm.gov/arcgishub/rest/services/HUB/"
    "BLM_Natl_MLRS_Oil_and_Gas_Leases/FeatureServer/0"
)
SOURCE = {
    "publisher": "U.S. Department of Interior, Bureau of Land Management (BLM)",
    "title": "BLM Natl MLRS Oil and Gas Leases",
    "layer_url": LAYER_URL,
    "terms_url": (
        "https://www.arcgis.com/sharing/rest/content/items/"
        "ce26353f9cf74439b3619b5b410505e2?f=json"
    ),
    "terms_read_on": "2026-12-19",
    "terms": (
        "Provided as is. Cite the BLM as the data source, describe any "
        "modification and do not imply BLM endorsement. Not a legal document "
        "or a land survey."
    ),
}
DISPOSITIONS = ("Authorized", "Closed", "Interim", "Pending")
MAX_RECORDS = 10
MAX_BYTES = 1_000_000
SCHEMA_VERSION = "blm-lease-capture-v2"
RAW_DIR = Path("landman/blm/raw")
CURSOR = re.compile(r" AND OBJECTID > (0|[1-9][0-9]*)$")


def _error(message: str, cause: Optional[Exception] = None) -> ProviderError:
    return ProviderError(f"BLM lease capture: {message}", cause=cause)


def _payload(body: bytes) -> dict[str, Any]:
    """Parse a lease response; an error reply must never look like no leases."""
    if len(body) > MAX_BYTES:
        raise _error(f"response is larger than {MAX_BYTES} bytes")
    try:
        data = json.loads(body)
    except ValueError as exc:
        raise _error("response is not JSON", exc) from exc
    if not isinstance(data, dict) or "error" in data:
        raise _error(f"service returned an error: {str(data)[:200]}")
    features = data.get("features")
    if not isinstance(features, list) or not all(
        isinstance(item, dict) and isinstance(item.get("attributes"), dict)
        for item in features
    ):
        raise _error("response has no list of lease records")
    return data


def _check_request(request_url: str, limit: int) -> Optional[int]:
    """Verify the layer and page size in the captured URL; return its cursor."""
    url = httpx.URL(request_url)
    if str(url.copy_with(query=None)) != f"{LAYER_URL}/query" or url.userinfo:
        raise ValueError("request_url must be the public BLM lease layer")
    if {name.lower() for name in url.params} & {"token", "key", "apikey"}:
        raise ValueError("request_url must not hold a credential")
    sizes = url.params.get_list("resultRecordCount")
    if sizes and sizes != [str(limit)]:
        raise ValueError("request_url does not match the record limit")
    where = url.params.get("where", "")
    if "OBJECTID" not in where:
        return None
    match = CURSOR.search(where)
    if not match or where.count("OBJECTID") != 1:
        raise ValueError("request_url has an unreadable OBJECTID cursor")
    return int(match.group(1))


def _derive_page(
    data: dict, digest: str, limit: int, after: Optional[int] = None
) -> tuple[dict, bytes]:
    """Derive the v2 coverage and lease file from the source page alone."""
    if type(limit) is not int or not 1 <= limit <= MAX_RECORDS:
        raise ValueError("invalid coverage record limit")
    count = len(data["features"])
    if count > limit:
        raise ValueError("response exceeds the record limit")
    if after is not None and not all(
        type(item["attributes"].get("OBJECTID")) is int
        and item["attributes"]["OBJECTID"] > after
        for item in data["features"]
    ):
        raise ValueError(f"a record is not after the cursor OBJECTID > {after}")
    export = {
        "response_sha256": digest,
        "partial": bool(data.get("exceededTransferLimit")) or count >= limit,
        "leases": normalize_leases(data),
    }
    normalized = (
        json.dumps(export, indent=2, default=date.isoformat, allow_nan=False) + "\n"
    ).encode()
    return {
        "records": count,
        "record_limit": limit,
        "partial": export["partial"],
    }, normalized


def write_capture(
    output_root: Path, body: bytes, request_url: str, limit: int, retrieved_at: datetime
) -> Path:
    """Store the response bytes and their source record in a new folder."""
    if retrieved_at.utcoffset() is None:
        raise ValueError("retrieved_at must have a time zone")
    data = _payload(body)
    after = _check_request(request_url, limit)
    stamp = retrieved_at.astimezone(timezone.utc)
    digest = hashlib.sha256(body).hexdigest()
    coverage, normalized = _derive_page(data, digest, limit, after)
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "source": SOURCE,
        "request_url": request_url,
        "retrieved_at": stamp.isoformat(),
        "response": {
            "file": "response.json",
            "size_bytes": len(body),
            "sha256": digest,
        },
        "coverage": coverage,
        "normalized": {
            "file": "leases.json",
            "size_bytes": len(normalized),
            "sha256": hashlib.sha256(normalized).hexdigest(),
        },
    }
    parent = Path(output_root) / RAW_DIR
    target = parent / f"{stamp:%Y%m%dT%H%M%SZ}-{digest[:12]}"
    if target.exists():
        raise FileExistsError(f"capture already exists: {target.name}")
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent, prefix=".partial-") as scratch:
        staged = Path(scratch) / "capture"
        staged.mkdir()
        (staged / "response.json").write_bytes(body)
        (staged / "leases.json").write_bytes(normalized)
        (staged / "manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )
        read_capture(staged)
        staged.rename(target)
    return target


def read_capture(folder: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return the source record and the response after checking size and hash."""
    folder = Path(folder)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("schema_version") not in ("blm-lease-capture-v1", SCHEMA_VERSION):
        raise ValueError(f"unknown capture version: {manifest.get('schema_version')}")
    body = (folder / "response.json").read_bytes()
    expected = manifest["response"]
    actual = (len(body), hashlib.sha256(body).hexdigest())
    if actual != (expected["size_bytes"], expected["sha256"]):
        raise ValueError("stored response does not match its recorded size and hash")
    payload = _payload(body)
    if manifest["schema_version"] == SCHEMA_VERSION:
        limit = manifest["coverage"]["record_limit"]
        after = _check_request(manifest["request_url"], limit)
        coverage, derived = _derive_page(payload, actual[1], limit, after)
        stored = manifest["coverage"]
        # Python equality treats true, 1 and 1.0 alike. JSON types must match.
        if (
            type(stored.get("records")) is not int
            or type(stored.get("partial")) is not bool
            or stored != coverage
        ):
            raise ValueError("recorded coverage does not match the response")
        normalized = (folder / "leases.json").read_bytes()
        expected = manifest["normalized"]
        if (
            len(normalized) != expected["size_bytes"]
            or hashlib.sha256(normalized).hexdigest() != expected["sha256"]
            or normalized != derived
        ):
            raise ValueError("normalized leases do not match the capture")
    return manifest, payload


def fetch_leases(
    output_root: Path,
    state: str,
    disposition: str = "Authorized",
    limit: int = MAX_RECORDS,
    client: Optional[httpx.Client] = None,
    after: Optional[int] = None,
) -> Path:
    """Read one page of leases for a state and store it. Makes one request.

    ``limit`` is a whole number from 1 to 10. ``after`` is None (first page) or
    a whole number of at least 0: only records with a higher OBJECTID are read.
    Python and NumPy integers are accepted; booleans, floats, text, complex,
    dates and durations are refused before any request.
    """
    if not isinstance(state, str) or not re.fullmatch(r"[A-Z]{2}", state):
        raise ValueError("state must be a two-letter code such as NM")
    if not isinstance(disposition, str) or disposition not in DISPOSITIONS:
        raise ValueError(f"disposition must be one of {DISPOSITIONS}")
    # np.timedelta64 subclasses np.signedinteger, so it passes Integral.
    if (
        isinstance(limit, (bool, np.timedelta64))
        or not isinstance(limit, Integral)
        or not 1 <= limit <= MAX_RECORDS
    ):
        raise ValueError(f"limit must be a whole number from 1 to {MAX_RECORDS}")
    limit = int(limit)
    where = f"GEO_STATE='{state}' AND CSE_DISP='{disposition}'"
    if after is not None:
        if (
            isinstance(after, (bool, np.timedelta64))
            or not isinstance(after, Integral)
            or after < 0
        ):
            raise ValueError("after must be None or a whole number of at least 0")
        where += f" AND OBJECTID > {int(after)}"
    params = {
        "where": where,
        "outFields": "*",
        "returnGeometry": "false",
        "orderByFields": "OBJECTID",
        "resultRecordCount": str(limit),
        "f": "json",
    }
    session = client or httpx.Client(timeout=30)
    try:
        with session.stream("GET", f"{LAYER_URL}/query", params=params) as reply:
            if reply.status_code != 200:
                raise _error(f"service answered with status {reply.status_code}")
            body = bytearray()
            for chunk in reply.iter_bytes():
                body += chunk
                if len(body) > MAX_BYTES:
                    raise _error(f"response is larger than {MAX_BYTES} bytes")
            request_url = str(reply.request.url)
    except httpx.HTTPError as exc:
        raise _error(f"request failed: {type(exc).__name__}", exc) from exc
    finally:
        if client is None:
            session.close()
    return write_capture(
        output_root, bytes(body), request_url, limit, datetime.now(timezone.utc)
    )


def next_cursor(folder: Path) -> Optional[int]:
    """Return the OBJECTID to read after, or None when the reading is complete.

    A page that is not partial (fewer records than its limit and no transfer
    flag) ends the reading. Otherwise the cursor is its highest OBJECTID.
    """
    manifest, payload = read_capture(folder)
    if "coverage" not in manifest:
        raise ValueError("a version 1 capture records no coverage")
    if not manifest["coverage"]["partial"]:
        return None
    ids = [item["attributes"].get("OBJECTID") for item in payload["features"]]
    if not ids or not all(type(value) is int for value in ids):
        raise ValueError("every record of a partial page needs a whole-number OBJECTID")
    return max(ids)


def _day(value: Optional[int]) -> Optional[date]:
    """Convert the service's milliseconds since 1970 (UTC) to a date."""
    if value is None:
        return None
    return (datetime(1970, 1, 1) + timedelta(milliseconds=value)).date()


def normalize_leases(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Map lease records to underwriting fields; an absent value stays None.

    The layer publishes no lessee, operator, rental or royalty. Those four are
    always None and are named in ``not_in_source``.
    """
    missing = ("lessee", "operator", "rental_rate", "royalty_rate")
    rows = []
    for feature in payload["features"]:
        item = feature["attributes"]
        if not isinstance(item.get("CSE_NR"), str) or not item["CSE_NR"].strip():
            raise ValueError(f"record {item.get('OBJECTID')} has no lease number")
        legal = item["CSE_META"].split("|") if item.get("CSE_META") else []
        rows.append(
            {
                "lease_number": item["CSE_NR"],
                "legacy_lease_number": item.get("LEG_CSE_NR") or None,
                "status": item.get("CSE_DISP") or None,
                "lease_type": item.get("BLM_PROD") or None,
                "production_status": item.get("PRDCNG") or None,
                "effective_date": _day(item.get("EFF_DT")),
                "expiration_date": _day(item.get("EXP_DT")),
                "acreage": item.get("RCRD_ACRS"),
                "state": item.get("GEO_STATE") or None,
                "legal_description": [part.strip() for part in legal] or None,
                "mapping_quality": item.get("QLTY") or None,
                "source_record_id": item.get("GlobalID") or None,
                **dict.fromkeys(missing),
                "not_in_source": list(missing),
            }
        )
    return rows


def main(argv: Optional[list[str]] = None) -> None:
    parser = argparse.ArgumentParser(description="Store one page of BLM leases")
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--state", required=True, help="two-letter code, e.g. NM")
    parser.add_argument("--disposition", choices=DISPOSITIONS, default="Authorized")
    parser.add_argument("--limit", type=int, default=MAX_RECORDS)
    parser.add_argument("--after", type=int, help="read records after this OBJECTID")
    args = parser.parse_args(argv)
    folder = fetch_leases(
        args.output_root, args.state, args.disposition, args.limit, after=args.after
    )
    manifest, payload = read_capture(folder)
    summary = {"capture": folder.name, **manifest["coverage"]}
    print(json.dumps({**summary, "next_after": next_cursor(folder)}))
    for row in normalize_leases(payload):
        print(json.dumps(row, default=str))


if __name__ == "__main__":
    main()
