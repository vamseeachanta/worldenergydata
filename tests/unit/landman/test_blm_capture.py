"""BLM lease capture: exact bytes, source record and field mapping (#913)."""

import hashlib
import json
from datetime import date, datetime, timezone

import httpx
import pytest

from worldenergydata.landman import blm_capture as blm
from worldenergydata.landman.exceptions import ProviderError

WHEN = datetime(2026, 12, 19, 16, 30, tzinfo=timezone.utc)
URL = f"{blm.LAYER_URL}/query?where=GEO_STATE%3D%27NM%27&f=json"

# Source: U.S. Bureau of Land Management, BLM Natl MLRS Oil and Gas Leases,
# lease NMNM105504584, read 19 December 2026 (a closed lease; fields trimmed).
LEASE = {
    "OBJECTID": 7473,
    "CSE_NR": "NMNM105504584",
    "LEG_CSE_NR": "NMNM   084683",
    "CSE_NAME": "",
    "BLM_PROD": "O&G COMPETITIVE ACQUIRED LEASE POST 1987",
    "CSE_DISP": "Closed",
    "PRDCNG": "Non-Producing",
    "CSE_META": "NM 23 0210N 0030W 033 1 ALL",
    "RCRD_ACRS": 26.67,
    "EFF_DT": 644198400000,
    "EXP_DT": None,
    "GEO_STATE": "NM",
}


def body(*leases, **extra):
    data = {"features": [{"attributes": lease} for lease in leases], **extra}
    return json.dumps(data, indent=1).encode()


def client(reply):
    return httpx.Client(transport=httpx.MockTransport(reply))


def test_capture_keeps_exact_bytes_and_source(tmp_path):
    raw = body(LEASE)
    folder = blm.write_capture(tmp_path, raw, URL, 10, WHEN)

    assert folder.parent == tmp_path / "landman/blm/raw"
    assert (folder / "response.json").read_bytes() == raw
    manifest = json.loads((folder / "manifest.json").read_text())
    assert manifest["response"] == {
        "file": "response.json",
        "size_bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
    assert manifest["request_url"] == URL
    assert manifest["retrieved_at"] == "2026-12-19T16:30:00+00:00"
    assert "Bureau of Land Management" in manifest["source"]["publisher"]
    assert "Cite the BLM" in manifest["source"]["terms"]
    assert [path.name for path in folder.parent.iterdir()] == [folder.name]


@pytest.mark.parametrize(
    ("limit", "flag", "partial"), [(2, False, False), (2, True, True), (1, False, True)]
)
def test_partial_coverage_is_recorded(tmp_path, limit, flag, partial):
    raw = body(LEASE, exceededTransferLimit=flag)
    folder = blm.write_capture(tmp_path, raw, URL, limit, WHEN)
    manifest, _ = blm.read_capture(folder)
    assert manifest["coverage"] == {
        "records": 1,
        "record_limit": limit,
        "partial": partial,
    }


@pytest.mark.parametrize(
    "raw",
    [
        b"<html>maintenance</html>",
        b'{"error": {"code": 400, "message": "Invalid query"}}',
        b'{"features": null}',
        b'{"features": [{"geometry": {}}]}',
        b"[]",
        b" " * (blm.MAX_BYTES + 1),
    ],
)
def test_a_bad_response_is_never_stored(tmp_path, raw):
    with pytest.raises(ProviderError):
        blm.write_capture(tmp_path, raw, URL, 10, WHEN)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "field,value", [("records", True), ("records", 1.0), ("partial", 1)]
)
def test_readback_requires_json_types_for_coverage(tmp_path, field, value):
    # One lease with the transfer flag: records 1 and partial true. Each
    # substitute compares equal in Python but is a different JSON type.
    folder = blm.write_capture(
        tmp_path, body(LEASE, exceededTransferLimit=True), URL, 2, WHEN
    )
    path = folder / "manifest.json"
    manifest = json.loads(path.read_bytes())
    assert manifest["coverage"] == {"records": 1, "record_limit": 2, "partial": True}
    assert manifest["coverage"][field] == value
    manifest["coverage"][field] = value
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="coverage"):
        blm.read_capture(folder)


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/query?f=json",
        URL + "&token=abc",
        URL.replace("https://", "https://user:pw@"),
    ],
)
def test_other_hosts_and_credentials_are_refused(tmp_path, url):
    with pytest.raises(ValueError, match="request_url"):
        blm.write_capture(tmp_path, body(LEASE), url, 10, WHEN)


def test_an_existing_capture_is_not_replaced(tmp_path):
    folder = blm.write_capture(tmp_path, body(LEASE), URL, 10, WHEN)
    before = (folder / "manifest.json").read_bytes()
    with pytest.raises(FileExistsError):
        blm.write_capture(tmp_path, body(LEASE), URL, 5, WHEN)
    assert (folder / "manifest.json").read_bytes() == before


def test_changed_bytes_are_detected(tmp_path):
    folder = blm.write_capture(tmp_path, body(LEASE), URL, 10, WHEN)
    (folder / "response.json").write_bytes(body(LEASE, extra=1))
    with pytest.raises(ValueError, match="size and hash"):
        blm.read_capture(folder)


def test_fetch_makes_one_bounded_request(tmp_path):
    seen = []

    def reply(request):
        seen.append(request)
        return httpx.Response(200, content=body(LEASE))

    folder = blm.fetch_leases(tmp_path, "NM", "Closed", 3, client(reply))
    assert len(seen) == 1
    assert seen[0].url.params["resultRecordCount"] == "3"
    assert seen[0].url.params["where"] == "GEO_STATE='NM' AND CSE_DISP='Closed'"
    manifest, payload = blm.read_capture(folder)
    assert manifest["request_url"] == str(seen[0].url)
    assert payload["features"][0]["attributes"] == LEASE


def refuse(request):
    raise httpx.ConnectError("refused", request=request)


@pytest.mark.parametrize(
    "reply",
    [
        lambda request: httpx.Response(503),
        lambda request: httpx.Response(200, content=b" " * (blm.MAX_BYTES + 1)),
        refuse,
    ],
)
def test_a_failed_fetch_raises_and_stores_nothing(tmp_path, reply):
    with pytest.raises(ProviderError):
        blm.fetch_leases(tmp_path, "NM", client=client(reply))
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "arguments",
    [
        ("nm",),
        ("NM' OR 1=1 --",),
        ("NM", "Open"),
        ("NM", "Closed", 11),
        ("NM", "Closed", 0),
    ],
)
def test_bad_query_values_are_refused_before_any_request(tmp_path, arguments):
    with pytest.raises(ValueError):
        blm.fetch_leases(tmp_path, *arguments, client=client(refuse))


def test_fields_map_to_underwriting_names():
    """644198400000 ms / 86400000 = 7456 days after 1 January 1970.

    1 January 1990 is day 7305 (20 x 365 + 5 leap days) and 151 days later is
    1 June (31 + 28 + 31 + 30 + 31 = 151).
    """
    [row] = blm.normalize_leases({"features": [{"attributes": LEASE}]})
    assert row["lease_number"] == "NMNM105504584"
    assert row["effective_date"] == date(1990, 6, 1)
    assert row["acreage"] == 26.67
    assert row["status"] == "Closed"
    assert row["legal_description"] == ["NM 23 0210N 0030W 033 1 ALL"]


def test_absent_values_stay_empty():
    bare = {"CSE_NR": "X1", "CSE_META": "A | B", "EFF_DT": -86400000}
    [row] = blm.normalize_leases({"features": [{"attributes": bare}]})
    assert row["effective_date"] == date(1969, 12, 31)
    assert row["legal_description"] == ["A", "B"]
    for name in ("expiration_date", "acreage", "status", *row["not_in_source"]):
        assert row[name] is None
    assert row["not_in_source"] == ["lessee", "operator", "rental_rate", "royalty_rate"]


def test_a_record_without_a_lease_number_is_refused():
    with pytest.raises(ValueError, match="no lease number"):
        blm.normalize_leases({"features": [{"attributes": {"OBJECTID": 7}}]})


def test_capture_persists_normalized_rows_bound_to_response(tmp_path):
    raw = body(LEASE, {"CSE_NR": "X1"})
    folder = blm.write_capture(tmp_path, raw, URL, 2, WHEN)
    manifest, _ = blm.read_capture(folder)
    normalized = (folder / "leases.json").read_bytes()
    assert manifest["normalized"] == {
        "file": "leases.json",
        "size_bytes": len(normalized),
        "sha256": hashlib.sha256(normalized).hexdigest(),
    }
    export = json.loads(normalized)
    assert export["response_sha256"] == hashlib.sha256(raw).hexdigest()
    assert export["partial"] is True
    first, second = export["leases"]
    assert first["effective_date"] == "1990-06-01"
    assert first["acreage"] == 26.67
    assert second["lease_number"] == "X1"
    assert second["acreage"] is None
    assert second["lessee"] is None
    (folder / "leases.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="normalized"):
        blm.read_capture(folder)


@pytest.mark.parametrize("number", [None, "  "])
def test_unusable_lease_never_publishes_a_capture(tmp_path, number):
    with pytest.raises(ValueError, match="lease number"):
        blm.write_capture(tmp_path, body({"CSE_NR": number}), URL, 1, WHEN)
    assert not (tmp_path / blm.RAW_DIR).exists()


def test_previous_raw_only_capture_still_reads(tmp_path):
    raw = body(LEASE)
    manifest = {
        "schema_version": "blm-lease-capture-v1",
        "response": {"size_bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()},
    }
    (tmp_path / "response.json").write_bytes(raw)
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    assert blm.read_capture(tmp_path) == (manifest, json.loads(raw))


def test_readback_checks_lease_values_against_the_raw_page(tmp_path):
    folder = blm.write_capture(tmp_path, body(LEASE), URL, 2, WHEN)
    path = folder / "leases.json"
    # A faulty export can carry its own correct digest and the right raw digest.
    changed = path.read_bytes().replace(b"26.67", b"62.67")
    path.write_bytes(changed)
    manifest = json.loads((folder / "manifest.json").read_bytes())
    manifest["normalized"]["sha256"] = hashlib.sha256(changed).hexdigest()
    (folder / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="normalized"):
        blm.read_capture(folder)


@pytest.mark.parametrize("field,value", [("partial", False), ("records", 2)])
def test_readback_checks_coverage_against_the_raw_page(tmp_path, field, value):
    raw = body(LEASE, exceededTransferLimit=True)
    folder = blm.write_capture(tmp_path, raw, URL, 2, WHEN)
    path = folder / "manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest["coverage"][field] = value
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="coverage"):
        blm.read_capture(folder)


@pytest.mark.parametrize(
    "url",
    [
        URL.replace("/0/query", "/01/query"),
        URL + "&resultRecordCount=1",
        URL + "#unrelated",
    ],
)
def test_capture_refuses_misidentified_page(tmp_path, url):
    with pytest.raises(ValueError, match="request_url"):
        blm.write_capture(tmp_path, body(LEASE), url, 2, WHEN)
    assert not (tmp_path / blm.RAW_DIR).exists()


def test_page_cannot_exceed_its_record_limit(tmp_path):
    with pytest.raises(ValueError, match="record limit"):
        blm.write_capture(tmp_path, body(LEASE, {"CSE_NR": "X1"}), URL, 1, WHEN)
    assert not (tmp_path / blm.RAW_DIR).exists()
