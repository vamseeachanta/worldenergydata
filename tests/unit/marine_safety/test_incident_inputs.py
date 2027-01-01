"""Agreement checks use independently specified, synthetic input records."""

import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def legacy_text_defaults(monkeypatch):
    original_open = Path.open
    original_read_text = Path.read_text

    def legacy_open(
        path, mode="r", buffering=-1, encoding=None, errors=None, newline=None
    ):
        if "b" not in mode:
            if encoding in (None, "locale"):
                encoding = "cp1252"
            if newline is None:
                newline = "\r\n"
        return original_open(
            path,
            mode=mode,
            buffering=buffering,
            encoding=encoding,
            errors=errors,
            newline=newline,
        )

    monkeypatch.setattr(Path, "open", legacy_open)

    def legacy_read_text(path, encoding=None, errors=None):
        return original_read_text(path, encoding=encoding or "cp1252", errors=errors)

    monkeypatch.setattr(Path, "read_text", legacy_read_text)


@pytest.mark.parametrize("report", ["executive", "detail"])
def test_report_text_uses_utf8_and_lf_with_legacy_defaults(
    tmp_path, monkeypatch, legacy_text_defaults, report
):
    import pandas as pd

    generator = module("generate_incident_report")
    monkeypatch.setattr(
        generator, "unverified_notice", lambda *_: "<p>Synthetic → note</p>"
    )
    monkeypatch.chdir(tmp_path)
    if report == "executive":
        analyses = {
            "hatch": {"detected": 0, "total": 0, "by_severity": {}},
            "foundering": {
                "total": 0,
                "total_fatalities": 0,
                "avg_fatalities": 0,
                "by_fatality_range": {},
            },
            "fatality": {"total": 0, "total_deaths": 0, "by_cause": {}},
        }
        generator.generate_executive_summary({}, analyses, tmp_path, False)
        output = tmp_path / "executive_summary.html"
    else:
        generator.generate_detailed_report(
            "foundering",
            pd.DataFrame({"description": ["Synthetic note"]}),
            {},
            [],
            tmp_path,
            False,
        )
        output = tmp_path / "foundering_analysis.html"
    content = output.read_bytes()
    assert "Synthetic → note" in content.decode("utf-8")
    assert b"\r\n" not in content


def module(name):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "scripts/marine_safety" / f"{name}.py"
    )
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


@pytest.fixture
def inputs(tmp_path):
    contents = {
        "canadian_tsb/occurrence.csv": (
            "OccID,OccDate,Summary,AccIncTypeDisplayEng,TotalDeaths\n"
            "A,2020-01-01,hatch failure,Sinking,1\n"
            "B,2020-01-02,,Collision,0\n"
        ),
        "dlp_historical/Accidents_1995-2012.csv": (
            "BARDID,Date,Redactednarrative,AccidentEvent1,Numberdeaths\n"
            "C,2020-01-03,engine failure,Collision,0\n"
            "D,2020-01-04,capsized,Capsizing,2\n"
            "E,2020-01-05,   ,Collision,0\n"
        ),
    }
    sources = []
    for name, text in contents.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        sources.append(
            {
                "id": name.split("/")[0],
                "path": name,
                "url": "https://example.org/input.csv",
                "status": "FETCHED",
                "download_date_utc": "2026-01-01T00:00:00Z",
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "row_count": 2 if name.startswith("canadian") else 3,
            }
        )
    manifest = {
        "schema_version": 1,
        "units": "records",
        "sources": sources,
        "counts": {
            "input_rows": 5,
            "excluded_empty_description_rows": 2,
            "analysed_rows": 3,
            "foundering_rows": 2,
            "fatal_incident_rows": 2,
        },
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8", newline="\n")
    return tmp_path, manifest_path, manifest


def test_missing_input_fails_loudly(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    generator = module("generate_incident_report")
    with pytest.raises(FileNotFoundError, match="Required incident input"):
        generator.load_incident_data(tmp_path)


def test_fixture_agrees_with_manifest(inputs, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    root, manifest_path, manifest = inputs
    generator = module("generate_incident_report")
    result = generator.load_incident_data(root, manifest_path)
    # Hand count: 2 + 3 = 5 records; B is empty and E is whitespace.
    # A, C, D remain (3); A and D founder (2) and have deaths > 0 (2).
    assert result["counts"] == manifest["counts"]
    assert len(result["all_incidents"]) == 3
    assert len(result["foundering"]) == 2
    assert len(result["fatality"]) == 2
    # The count unit is incident records: 1 + 2 = 3 deaths in 2 records.
    assert result["manifest"]["units"] == "records"
    assert result["fatality"]["fatalities"].sum() == 3


@pytest.mark.parametrize("source_index", [0, 1])
def test_each_required_input_is_mandatory(inputs, source_index):
    root, manifest_path, manifest = inputs
    missing = manifest["sources"][source_index]["path"]
    (root / missing).unlink()
    with pytest.raises(
        FileNotFoundError, match="Required incident input missing"
    ) as error:
        module("generate_incident_report").load_incident_data(root, manifest_path)
    assert missing in str(error.value)


@pytest.mark.nightly_only
def test_retained_input_count_agreement():
    """Verify real retained inputs when the external archive is available."""
    assert_retained_input_count_agreement()


def assert_retained_input_count_agreement():
    """Require source and analysis counts to agree with the retained manifest."""
    raw_dir = os.environ.get("MARINE_SAFETY_RAW_DIR")
    if not raw_dir:
        pytest.skip(
            "Retained inputs absent: set MARINE_SAFETY_RAW_DIR to the external archive"
        )
    fetcher = module("incident_inputs")
    manifest_path = Path(
        os.environ.get("MARINE_SAFETY_MANIFEST", fetcher.DEFAULT_MANIFEST)
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    root = Path(raw_dir).resolve()
    missing = [
        source["path"]
        for source in manifest["sources"]
        if not (root / source["path"]).is_file()
    ]
    if missing:
        pytest.skip(
            "Retained inputs absent from external archive: " + ", ".join(missing)
        )
    # Invalid digests, schemas, source counts and analysis counts must fail,
    # rather than being converted into a skip once the files are present.
    result = module("generate_incident_report").load_incident_data(root, manifest_path)
    counts = manifest["counts"]
    assert (
        sum(source["row_count"] for source in manifest["sources"])
        == counts["input_rows"]
    )
    assert len(result["all_incidents"]) == counts["analysed_rows"]
    assert len(result["hatch"]) == counts["analysed_rows"]
    assert len(result["foundering"]) == counts["foundering_rows"]
    assert len(result["fatality"]) == counts["fatal_incident_rows"]
    assert (
        counts["input_rows"] - counts["analysed_rows"]
        == counts["excluded_empty_description_rows"]
    )
    assert result["counts"] == counts


def test_retained_agreement_runs_against_configured_archive(inputs, monkeypatch):
    root, manifest_path, _ = inputs
    monkeypatch.setenv("MARINE_SAFETY_RAW_DIR", str(root))
    monkeypatch.setenv("MARINE_SAFETY_MANIFEST", str(manifest_path))
    assert_retained_input_count_agreement()


def test_retained_agreement_does_not_skip_count_drift(inputs, monkeypatch):
    root, manifest_path, manifest = inputs
    manifest["counts"]["foundering_rows"] += 1
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8", newline="\n")
    monkeypatch.setenv("MARINE_SAFETY_RAW_DIR", str(root))
    monkeypatch.setenv("MARINE_SAFETY_MANIFEST", str(manifest_path))
    with pytest.raises(ValueError, match="Count agreement failed"):
        assert_retained_input_count_agreement()


def test_loader_reads_utf8_manifest_with_legacy_defaults(inputs, legacy_text_defaults):
    root, manifest_path, manifest = inputs
    manifest["note"] = "Synthetic → criterion"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False), encoding="utf-8", newline="\n"
    )
    result = module("generate_incident_report").load_incident_data(root, manifest_path)
    assert result["manifest"]["note"] == manifest["note"]


def test_negative_control_changed_count(inputs, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    root, manifest_path, manifest = inputs
    changed = copy.deepcopy(manifest)
    changed["counts"]["analysed_rows"] = 4
    manifest_path.write_text(json.dumps(changed), encoding="utf-8", newline="\n")
    with pytest.raises(ValueError, match="Count agreement failed"):
        module("generate_incident_report").load_incident_data(root, manifest_path)


def test_changed_digest_rejected(inputs, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    root, manifest_path, _ = inputs
    with (root / "canadian_tsb/occurrence.csv").open(
        "a", encoding="utf-8", newline="\n"
    ) as stream:
        stream.write("F,2020-01-06,another row,Sinking,0\n")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        module("generate_incident_report").load_incident_data(root, manifest_path)


def test_required_columns_rejected(inputs, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    root, manifest_path, manifest = inputs
    path = root / manifest["sources"][0]["path"]
    path.write_text("wrong\nvalue\n", encoding="utf-8", newline="\n")
    manifest["sources"][0]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8", newline="\n")
    with pytest.raises(ValueError, match="Required columns"):
        module("generate_incident_report").load_incident_data(root, manifest_path)


def test_blocked_fetch_records_unknowns(tmp_path, monkeypatch):
    from requests import HTTPError, Response

    fetcher = module("incident_inputs")

    def blocked(*args, **kwargs):
        response = Response()
        response.status_code = 403
        response.reason = "Forbidden"
        raise HTTPError(response=response)

    monkeypatch.setattr(fetcher, "get", blocked)
    manifest = fetcher.fetch_inputs(tmp_path / "raw", tmp_path / "manifest.json")
    assert manifest["counts"] == "NOT_EVALUATED"
    for source in manifest["sources"]:
        assert source["status"] == "NOT_EVALUATED"
        assert source["sha256"] == "NOT_EVALUATED"
        assert source["row_count"] == "NOT_EVALUATED"
        assert source["download_date_utc"] == "NOT_EVALUATED"
        assert source["error"] == "HTTP 403: Forbidden"
    assert (
        json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8")) == manifest
    )


def test_manifest_has_explicit_publication_limitations():
    manifest = json.loads(
        (ROOT / "config/marine_safety_input_manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["excluded_sources"][0]["id"] == "imo_gisis"
    assert "account" in manifest["excluded_sources"][0]["reason"]
    assert len(manifest["sources"]) == 2
    for source in manifest["sources"]:
        assert source["url"].startswith("https://")
        if source["status"] == "NOT_EVALUATED":
            assert source["row_count"] == "NOT_EVALUATED"
            assert manifest["counts"] == "NOT_EVALUATED"


def test_provenance_report_marks_unavailable_counts(inputs):
    _root, _, manifest = inputs
    fetcher = module("incident_inputs")
    manifest["counts"] = "NOT_EVALUATED"
    html = fetcher.provenance_html(manifest)
    assert "NOT_EVALUATED" in html
    assert "2026-01-01T00:00:00Z" in html
    assert "https://example.org/input.csv" in html
    assert "Revision history" in html
    assert "account" in html


def test_successful_fetch_counts_and_readback(inputs, tmp_path, monkeypatch):
    import io

    from requests import Response
    from urllib3.response import HTTPResponse

    root, _, fixture_manifest = inputs
    fetcher = module("incident_inputs")
    payloads = iter(
        (root / source["path"]).read_bytes() for source in fixture_manifest["sources"]
    )

    def download(*args, **kwargs):
        response = Response()
        response.status_code = 200
        response.raw = HTTPResponse(
            body=io.BytesIO(next(payloads)), preload_content=False
        )
        return response

    monkeypatch.setattr(fetcher, "get", download)
    external = tmp_path / "archive"
    output = tmp_path / "fetched.json"
    manifest = fetcher.fetch_inputs(external, output)
    assert manifest["counts"] == fixture_manifest["counts"]
    assert fetcher.load_inputs(external, output)["counts"] == fixture_manifest["counts"]
    for source in manifest["sources"]:
        assert source["path"].startswith("sha256/")
        assert (
            source["sha256"]
            == hashlib.sha256((external / source["path"]).read_bytes()).hexdigest()
        )


def test_fetch_keeps_temporary_payloads_in_external_root(tmp_path, monkeypatch):
    from requests import RequestException

    fetcher = module("incident_inputs")
    root = tmp_path / "archive"
    locations = []

    def unavailable(source, temporary):
        locations.append(temporary.resolve())
        raise RequestException("Synthetic offline response")

    monkeypatch.setattr(fetcher, "download_input", unavailable)
    fetcher.fetch_inputs(root, tmp_path / "manifest.json")
    assert len(locations) == 2
    assert all(path.is_relative_to(root) for path in locations)
    assert not list(root.glob("marine-input-*"))


@pytest.mark.parametrize("child", ["", "raw"])
def test_fetch_rejects_repository_data_root_before_network(
    tmp_path, monkeypatch, child
):
    fetcher = module("incident_inputs")
    monkeypatch.setattr(fetcher, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(
        fetcher, "download_input", lambda *_: pytest.fail("Network reached")
    )
    with pytest.raises(ValueError, match="outside the repository"):
        fetcher.fetch_inputs(tmp_path / child, tmp_path / "manifest.json")
    assert not (tmp_path / "manifest.json").exists()


def test_fetch_manifest_uses_utf8_and_lf(inputs, monkeypatch, legacy_text_defaults):
    from requests import RequestException

    root, manifest_path, manifest = inputs
    manifest["revisions"] = [{"changes": "Synthetic → criterion"}]
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False), encoding="utf-8", newline="\n"
    )
    fetcher = module("incident_inputs")

    def unavailable(*_):
        raise RequestException("Synthetic offline response")

    monkeypatch.setattr(fetcher, "download_input", unavailable)
    result = fetcher.fetch_inputs(root, manifest_path)
    assert result["revisions"] == manifest["revisions"]
    assert json.loads(manifest_path.read_bytes().decode("utf-8")) == result
    assert b"\r\n" not in manifest_path.read_bytes()


@pytest.mark.slow
def test_cli_missing_input_nonzero(tmp_path):
    import os
    import subprocess
    import sys

    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/marine_safety/generate_incident_report.py"),
            "--input-dir",
            str(tmp_path / "missing"),
            "--output-dir",
            str(tmp_path / "reports"),
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    assert result.returncode == 1
    assert "Required incident input missing" in result.stderr
    assert not (tmp_path / "reports").exists()


@pytest.mark.parametrize(
    "field",
    [
        "input_rows",
        "excluded_empty_description_rows",
        "analysed_rows",
        "foundering_rows",
        "fatal_incident_rows",
    ],
)
def test_each_changed_analysis_count_is_rejected(inputs, field):
    root, manifest_path, manifest = inputs
    manifest["counts"][field] += 1
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8", newline="\n")
    with pytest.raises(ValueError, match="Count agreement failed"):
        module("incident_inputs").load_inputs(root, manifest_path)


def test_published_summary_agrees_with_manifest():
    from bs4 import BeautifulSoup

    manifest = json.loads(
        (ROOT / "config/marine_safety_input_manifest.json").read_text(encoding="utf-8")
    )
    soup = BeautifulSoup(
        (ROOT / "reports/marine_safety/executive_summary.html").read_text(
            encoding="utf-8"
        ),
        "html.parser",
    )
    section = soup.find(id="input-provenance")
    assert section is not None
    tables = section.find_all("table")
    records = tables[1].find_all("tr")[1:]
    assert len(records) == len(manifest["sources"])
    for row, source in zip(records, manifest["sources"]):
        assert [cell.get_text() for cell in row.find_all("td")] == [
            str(source[key])
            for key in (
                "id",
                "url",
                "download_date_utc",
                "sha256",
                "row_count",
                "status",
            )
        ]
    if manifest["counts"] == "NOT_EVALUATED":
        assert "NOT_EVALUATED" in section.find("p").get_text()


def test_source_row_count_drift_rejected(inputs):
    root, manifest_path, manifest = inputs
    manifest["sources"][0]["row_count"] += 1
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8", newline="\n")
    with pytest.raises(ValueError, match="Count agreement failed.*row_count"):
        module("incident_inputs").load_inputs(root, manifest_path)


def test_archive_escape_rejected(inputs):
    root, manifest_path, manifest = inputs
    manifest["sources"][0]["path"] = "../outside.csv"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8", newline="\n")
    with pytest.raises(ValueError, match="inside the raw input directory"):
        module("incident_inputs").load_inputs(root, manifest_path)


def test_source_identity_rights_and_count_discrepancy():
    fetcher = module("incident_inputs")
    manifest = json.loads(fetcher.DEFAULT_MANIFEST.read_text(encoding="utf-8"))
    for source in (*fetcher.SOURCES, *manifest["sources"]):
        assert source["license"]
        assert source["license_url"].startswith("https://")
        assert source["license_evidence_url"].startswith("https://")
        if source["id"] == "dlp_historical":
            assert source["upstream_name"] == "Accidents.csv"
            note = source["count_reconciliation"]
            assert note["previously_reported_rows"] == 93237
            assert note["issue"] == 1529
            assert note["cause"] == "NOT_ESTABLISHED"


@pytest.mark.parametrize("damage", [None, "bytes", "count", "escape", "missing"])
def test_transient_failure_reuses_only_verified_archive(inputs, monkeypatch, damage):
    from requests import RequestException

    root, manifest_path, manifest = inputs
    fetcher = module("incident_inputs")
    manifest["revisions"] = [
        {"revision": "7", "date": "2026-01-01", "changes": "Earlier issue."}
    ]
    for item, definition in zip(manifest["sources"], fetcher.SOURCES):
        item["url"] = definition["url"]
    source = manifest["sources"][0]
    if damage == "bytes":
        (root / source["path"]).write_text("tampered\n", encoding="utf-8", newline="\n")
    elif damage == "count":
        source["row_count"] += 1
    elif damage == "escape":
        source["path"] = "../outside.csv"
    elif damage == "missing":
        source["path"] = "missing.csv"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8", newline="\n")

    def failed(*args, **kwargs):
        raise RequestException("temporary outage")

    monkeypatch.setattr(fetcher, "get", failed)
    result = fetcher.fetch_inputs(root, manifest_path)
    assert result["revisions"] == manifest["revisions"]
    retained = result["sources"][0]
    assert retained["response_layer"] == "network"
    if damage is None:
        for key in ("status", "path", "sha256", "row_count", "download_date_utc"):
            assert retained[key] == source[key]
        assert result["counts"] == manifest["counts"]
        assert fetcher.load_inputs(root, manifest_path)["counts"] == manifest["counts"]
    else:
        assert retained["status"] == "NOT_EVALUATED"
        assert result["counts"] == "NOT_EVALUATED"
    assert result["sources"][1]["status"] == "FETCHED"
    assert json.loads(manifest_path.read_text(encoding="utf-8")) == result


@pytest.mark.parametrize("read_error", [TimeoutError, OSError])
@pytest.mark.parametrize("reuse_archive", [False, True])
def test_body_read_failure_records_attempts_and_reuses_verified_archives(
    inputs, monkeypatch, read_error, reuse_archive
):
    import io

    from requests import Response
    from urllib3.response import HTTPResponse

    root, manifest_path, manifest = inputs
    fetcher = module("incident_inputs")
    for source, definition in zip(manifest["sources"], fetcher.SOURCES):
        source["url"] = definition["url"]
    if reuse_archive:
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8", newline="\n")
    else:
        manifest_path = root / "new-manifest.json"
    calls = []
    responses = []

    class InterruptedBody(io.BytesIO):
        def read(self, *args, **kwargs):
            if self.tell():
                raise read_error("Response body interrupted")
            return super().read(*args, **kwargs)

    def interrupted_download(url, **kwargs):
        calls.append(url)
        response = Response()
        response.status_code = 200
        response.raw = HTTPResponse(
            body=InterruptedBody(b"partial response\n"), preload_content=False
        )
        responses.append(response)
        return response

    monkeypatch.setattr(fetcher, "get", interrupted_download)
    result = fetcher.fetch_inputs(root, manifest_path)

    assert calls == [definition["url"] for definition in fetcher.SOURCES]
    assert json.loads(manifest_path.read_text(encoding="utf-8")) == result
    assert all(response.raw.closed for response in responses)
    assert not (root / "sha256").exists()
    for source, previous in zip(result["sources"], manifest["sources"]):
        assert source["error"] == "Network request failed or timed out"
        assert source["response_layer"] == "network"
        assert source["attempted_at_utc"]
        assert source["attempts"] == [
            {
                "user_agent": "requests default",
                "http_status": 200,
                "response_layer": "network",
            }
        ]
        assert fetcher.sha256(root / previous["path"]) == previous["sha256"]
        for key in ("status", "path", "sha256", "row_count", "download_date_utc"):
            if reuse_archive:
                assert source[key] == previous[key]
            elif key != "path":
                assert source[key] == "NOT_EVALUATED"
    if reuse_archive:
        assert result["counts"] == manifest["counts"]
        assert fetcher.load_inputs(root, manifest_path)["counts"] == manifest["counts"]
    else:
        assert result["counts"] == "NOT_EVALUATED"
        assert result["readiness"] == "unavailable"


def test_revision_history_is_manifest_driven_and_escaped(inputs):
    _, _, manifest = inputs
    manifest["revisions"] = [
        {"revision": "9", "date": "2030-01-02", "changes": "Change <criteria>."},
        {"revision": "10", "date": "2030-02-03", "changes": "Next issue."},
    ]
    html = module("incident_inputs").provenance_html(manifest)
    assert "<td>9</td><td>2030-01-02</td>" in html
    assert "<td>10</td><td>2030-02-03</td>" in html
    assert "Change &lt;criteria&gt;." in html
    assert "2026-10-19" not in html


@pytest.mark.parametrize("retry_succeeds", [False, True])
def test_forbidden_retried_once_with_explicit_agent(
    inputs, monkeypatch, retry_succeeds
):
    import io

    from requests import HTTPError, Response
    from urllib3.response import HTTPResponse

    root, _, manifest = inputs
    fetcher = module("incident_inputs")
    calls = []

    def download(url, **kwargs):
        calls.append((url, kwargs))
        definition = next(source for source in fetcher.SOURCES if source["url"] == url)
        attempts = sum(previous == url for previous, _ in calls)
        if definition["id"] == "canadian_tsb" and (attempts == 1 or not retry_succeeds):
            response = Response()
            response.status_code = 403
            response.reason = "Forbidden"
            raise HTTPError(response=response)
        source = next(
            item for item in manifest["sources"] if item["id"] == definition["id"]
        )
        response = Response()
        response.status_code = 200
        response.raw = HTTPResponse(
            body=io.BytesIO((root / source["path"]).read_bytes()), preload_content=False
        )
        return response

    monkeypatch.setattr(fetcher, "get", download)
    result = fetcher.fetch_inputs(root / "new", root / "new.json")
    tsb_calls = [kw for url, kw in calls if url == fetcher.SOURCES[0]["url"]]
    assert len(tsb_calls) == 2
    assert tsb_calls[1]["headers"]["User-Agent"]
    tsb = result["sources"][0]
    assert tsb["attempts"][0]["response_layer"] == "http-access"
    assert tsb["attempts"][0]["http_status"] == 403
    assert tsb["response_layer"] == ("http" if retry_succeeds else "http-access")
    assert tsb["status"] == ("FETCHED" if retry_succeeds else "NOT_EVALUATED")
    if retry_succeeds:
        assert result["counts"] == manifest["counts"]


def test_unusual_values_nan_int32_and_absent_optional_columns():
    """NaN deaths/types, int32 counts and absent injury columns stay countable."""
    import numpy as np
    import pandas as pd

    tsb = pd.DataFrame(
        {
            "OccID": np.array([1, 2, 3], dtype=np.int32),
            "OccDate": ["2020-01-01", None, "bad"],
            "Summary": ["sank", np.nan, "fire"],
            "AccIncTypeDisplayEng": ["Sinking", "Fire", np.nan],
            "TotalDeaths": np.array([np.nan, 1.0, 2.0]),
        }
    )
    dlp = pd.DataFrame(
        {
            "BARDID": np.array([7], dtype=np.int64),
            "Date": [np.nan],
            "Redactednarrative": [np.nan],
            "AccidentEvent1": [np.nan],
            "Numberdeaths": np.array([3], dtype=np.int32),
        }
    )
    counts = module("incident_inputs").analyse_frames(
        {"canadian_tsb": tsb, "dlp_historical": dlp}
    )["counts"]
    assert counts == {
        "input_rows": 4,
        "excluded_empty_description_rows": 2,
        "analysed_rows": 2,
        "foundering_rows": 1,
        "fatal_incident_rows": 1,
    }
    assert all(type(value) is int for value in counts.values())


def blocked_tsb(manifest_path, manifest):
    """Mark the TSB input as blocked, as in the committed manifest."""
    source = manifest["sources"][0]
    download = manifest_path.parent / "browser" / "MARSISdb_OCCURRENCE.csv"
    download.parent.mkdir()
    download.write_bytes((manifest_path.parent / source["path"]).read_bytes())
    source.update(
        dict.fromkeys(("download_date_utc", "sha256", "row_count"), "NOT_EVALUATED"),
        status="NOT_EVALUATED",
        error="HTTP 403: Forbidden",
    )
    expected = manifest["counts"]
    manifest["counts"] = "NOT_EVALUATED"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8", newline="\n")
    return download, expected


def test_manual_download_is_recorded_and_agrees(inputs):
    root, manifest_path, manifest = inputs
    download, expected = blocked_tsb(manifest_path, manifest)
    fetcher = module("incident_inputs")
    fetcher.record_manual_input(
        root, "canadian_tsb", download, "2026-12-24T10:00:00Z", manifest_path
    )
    saved = json.loads(manifest_path.read_text(encoding="utf-8"))
    tsb = saved["sources"][0]
    digest = hashlib.sha256(download.read_bytes()).hexdigest()
    assert tsb["status"] == "FETCHED"
    assert tsb["sha256"] == digest
    assert tsb["path"] == f"sha256/{digest}/occurrence.csv"
    assert tsb["row_count"] == 2 and type(tsb["row_count"]) is int
    assert tsb["download_date_utc"] == "2026-12-24T10:00:00Z"
    assert tsb["retrieval_method"] == "manual-browser"
    assert "error" not in tsb
    assert saved["counts"] == expected
    assert saved["readiness"] == "count-agreement-only"
    assert fetcher.load_inputs(root, manifest_path)["counts"] == expected


@pytest.mark.parametrize(
    "case", ["unknown-source", "bad-date", "missing-column", "header-only", "in-repo"]
)
def test_manual_download_rejects_bad_input(inputs, case):
    root, manifest_path, manifest = inputs
    download, _ = blocked_tsb(manifest_path, manifest)
    source_id, retrieved = "canadian_tsb", "2026-12-24T10:00:00Z"
    if case == "unknown-source":
        source_id = "imo_gisis"
    elif case == "bad-date":
        retrieved = "yesterday"
    elif case == "missing-column":
        download.write_text("OccID,OccDate\n1,2020-01-01\n", encoding="utf-8")
    elif case == "header-only":
        download.write_text(
            "OccID,OccDate,Summary,AccIncTypeDisplayEng,TotalDeaths\n", encoding="utf-8"
        )
    elif case == "in-repo":
        root = ROOT / "data"
    before = manifest_path.read_bytes()
    reason = {
        "unknown-source": "Unknown incident input",
        "bad-date": "ISO 8601 UTC",
        "missing-column": "Required columns missing",
        "header-only": "no records",
        "in-repo": "outside the repository",
    }[case]
    with pytest.raises(ValueError, match=reason):
        module("incident_inputs").record_manual_input(
            root, source_id, download, retrieved, manifest_path
        )
    assert manifest_path.read_bytes() == before


NEWER_TSB = (
    "OccID,OccDate,Summary,AccIncTypeDisplayEng,TotalDeaths\n"
    "A,2020-01-01,hatch failure,Sinking,1\n"
    "B,2020-01-02,,Collision,0\n"
    "C,2020-01-06,engine room fire,Fire,3\n"
    "D,2020-01-07,took on water,Sinking,0\n"
)


def record_newer_tsb(root, manifest_path):
    """Record a 4-row TSB export over a manifest whose counts were derived."""
    download = root / "browser" / "MARSISdb_OCCURRENCE.csv"
    download.parent.mkdir(exist_ok=True)
    download.write_text(NEWER_TSB, encoding="utf-8", newline="\n")
    return download


@pytest.mark.parametrize(
    "damage",
    ["missing-dir", "row-count", "row-count-nan", "escape", "bytes", "missing-column"],
)
def test_manual_rerecord_drops_stale_counts_when_other_source_fails(inputs, damage):
    """#2662 follow-up: no stale counts, readiness or exit 0 beside a new input."""
    import shutil
    import subprocess
    import sys

    root, manifest_path, manifest = inputs
    manifest["readiness"] = "count-agreement-only"
    dlp = manifest["sources"][1]
    if damage == "missing-dir":
        shutil.rmtree(root / "dlp_historical")
    elif damage == "row-count":
        dlp["row_count"] = 99
    elif damage == "row-count-nan":
        dlp["row_count"] = float("nan")
    elif damage == "escape":
        outside = root.parent / f"{root.name}-outside.csv"
        outside.write_bytes((root / dlp["path"]).read_bytes())
        dlp["path"] = f"../{outside.name}"
    elif damage == "bytes":
        (root / dlp["path"]).write_text("tampered\n", encoding="utf-8")
    elif damage == "missing-column":
        path = root / dlp["path"]
        path.write_text("BARDID,Date\nC,2020-01-03\n", encoding="utf-8")
        dlp["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        dlp["row_count"] = 1
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8", newline="\n")
    download = record_newer_tsb(root, manifest_path)
    completed = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/marine_safety/incident_inputs.py"),
            "--raw-dir",
            str(root),
            "--manifest",
            str(manifest_path),
            "--record-manual",
            f"canadian_tsb={download}",
            "--retrieved-utc",
            "2026-12-24T10:00:00Z",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    saved = json.loads(manifest_path.read_text(encoding="utf-8"))
    tsb = saved["sources"][0]
    assert tsb["row_count"] == 4
    assert tsb["sha256"] == hashlib.sha256(download.read_bytes()).hexdigest()
    assert saved["counts"] == "NOT_EVALUATED"
    assert saved["readiness"] == "unavailable"
    assert completed.returncode == 1, completed.stdout + completed.stderr


def test_manual_rerecord_rederives_counts_from_new_bytes(inputs):
    """Both sources verify: counts come from the new TSB file, worked by hand.

    TSB A (Sinking, 1 death), B (empty), C (Fire, 3), D (Sinking, 0) plus DLP
    C (Collision, 0), D (Capsizing, 2), E (blank): 7 input rows, 2 excluded,
    5 analysed, 3 foundering (A, D, DLP D), 3 fatal (A, C, DLP D).
    """
    root, manifest_path, manifest = inputs
    manifest["readiness"] = "count-agreement-only"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8", newline="\n")
    download = record_newer_tsb(root, manifest_path)
    fetcher = module("incident_inputs")
    result = fetcher.record_manual_input(
        root, "canadian_tsb", download, "2026-12-24T10:00:00Z", manifest_path
    )
    expected = {
        "input_rows": 7,
        "excluded_empty_description_rows": 2,
        "analysed_rows": 5,
        "foundering_rows": 3,
        "fatal_incident_rows": 3,
    }
    assert result["counts"] == expected
    assert result["readiness"] == "count-agreement-only"
    assert all(type(value) is int for value in result["counts"].values())
    assert fetcher.load_inputs(root, manifest_path)["counts"] == expected


@pytest.mark.parametrize(
    ("tsb_status", "dlp_status"), [(403, 200), (403, 403), (200, 200)]
)
def test_scripted_fetch_after_manual_record_keeps_provenance(
    inputs, monkeypatch, tsb_status, dlp_status
):
    """#2662 follow-up: a 403 reuse keeps retrieval_method; a download drops it."""
    root, manifest_path, manifest = inputs
    download, expected = blocked_tsb(manifest_path, manifest)
    fetcher = module("incident_inputs")
    for item, definition in zip(manifest["sources"], fetcher.SOURCES):
        item["url"] = definition["url"]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8", newline="\n")
    fetcher.record_manual_input(
        root, "canadian_tsb", download, "2026-12-24T10:00:00Z", manifest_path
    )
    tsb_bytes = download.read_bytes()
    dlp_bytes = (root / manifest["sources"][1]["path"]).read_bytes()

    class Response:
        def __init__(self, url):
            self.tsb = "tsb.gc.ca" in url
            self.status_code = tsb_status if self.tsb else dlp_status
            self.reason = "Forbidden" if self.status_code == 403 else "OK"

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def raise_for_status(self):
            if self.status_code >= 400:
                from requests import HTTPError

                raise HTTPError(response=self)

        def iter_content(self, chunk_size):
            yield tsb_bytes if self.tsb else dlp_bytes

    monkeypatch.setattr(fetcher, "get", lambda url, **kwargs: Response(url))
    result = fetcher.fetch_inputs(root, manifest_path)
    tsb, dlp = result["sources"]
    assert tsb["status"] == "FETCHED"
    if tsb_status == 403:
        assert tsb["error"].startswith("HTTP 403")
        assert tsb["download_date_utc"] == "2026-12-24T10:00:00Z"
        assert tsb["retrieval_method"] == "manual-browser"
    else:
        assert "error" not in tsb
        assert "retrieval_method" not in tsb
    assert tsb["sha256"] == hashlib.sha256(tsb_bytes).hexdigest()
    assert result["counts"] == expected
    assert "retrieval_method" not in dlp
    assert json.loads(manifest_path.read_text(encoding="utf-8")) == result


@pytest.fixture
def sinkings():
    import pandas as pd

    return pd.DataFrame(
        {
            "OccID": ["A", "B"],
            "OccDate": ["2020-01-01", "2020-02-01"],
            "Summary": ["sank", "sank"],
            "AccIncTypeDisplayEng": ["Sinking", "Sinking"],
            "TotalDeaths": [2, None],
            "TotalMinorInjuries": [0, 1],
            "TotalSeriousInjuries": [0, None],
        }
    )


def test_unknown_casualties_excluded_from_statistics(sinkings, tmp_path):
    import pandas as pd

    data = module("incident_inputs").analyse_frames({"canadian_tsb": sinkings})
    report = module("generate_incident_report")
    foundering = report.analyze_founderings(data["foundering"])
    assert foundering["avg_fatalities"] == 2
    assert foundering["by_fatality_range"] == {"0": 0, "1-2": 1, "3-5": 0, "6+": 0}
    assert pd.isna(foundering["by_month"]["2020-02"]["fatalities"])
    charts = dict(
        report.create_foundering_visualizations(data["foundering"], foundering)
    )
    assert pd.isna(charts["trend"].data[1].y[1])
    analyses = {
        "hatch": {"detected": 0, "total": 2, "by_severity": {}},
        "foundering": foundering,
        "fatality": report.analyze_fatalities(data["fatality"]),
    }
    report.generate_executive_summary(data, analyses, tmp_path, False)
    html = (tmp_path / "executive_summary.html").read_text(encoding="utf-8")
    assert "Death counts known for 1 of 2" in html
    assert "Injury counts known for 1 of 2" in html
    # Both the overall and the foundering paragraph are rendered.
    assert html.count("Death counts known for 1 of 2") == 2
    assert "_casualty_coverage" not in html


@pytest.mark.parametrize(
    "writer",
    ["generate_incident_report", "generate_optimized_report", "export_incident_data"],
)
def test_missing_casualties_export_as_blanks(sinkings, writer, tmp_path):
    import pandas as pd

    df = module("incident_inputs").normalize(sinkings, "canadian_tsb")
    path = module(writer).export_incident_data_to_csv(df, "foundering", tmp_path)
    counts = pd.read_csv(path, dtype=str, keep_default_na=False)
    assert counts["fatalities"].tolist() == ["2", ""]
    assert counts["injuries"].tolist() == ["0", ""]


@pytest.mark.parametrize("clock", ["13:50", "1:50 p.m.", "13:50 EST"])
def test_time_only_has_no_incident_month(sinkings, clock):
    import pandas as pd

    sinkings["OccDate"] = ["2020-01-01 13:50", clock]
    frame = module("incident_inputs").normalize(sinkings, "canadian_tsb")
    assert pd.isna(frame.loc[1, "date"])
    report = module("generate_incident_report")
    assert list(report.analyze_founderings(frame)["by_month"]) == ["2020-01"]


@pytest.mark.parametrize(
    "dates, expected",
    [
        (
            ["2020-01-01", "13:50:00,123"],
            {"2020-01": {"incident_id": 1, "fatalities": 2}},
        ),
        (
            ["2020-01-01", "13:50:00 -0500 (EST)"],
            {"2020-01": {"incident_id": 1, "fatalities": 2}},
        ),
        (["13:50:00 -0500 (EST)"] * 2, {}),
        (
            ["2020-01-01 00:30:00-05", "2020-01-31 23:30:00-05"],
            {"2020-01": {"incident_id": 2, "fatalities": 3}},
        ),
    ],
    ids=["decimal-comma", "mixed-offset-clock", "only-offset-clocks", "whole-hours"],
)
def test_csv_incident_months(sinkings, tmp_path, dates, expected):
    sinkings["OccDate"] = dates
    sinkings["TotalDeaths"] = [2, 1]
    path = tmp_path / "occurrence.csv"
    sinkings.to_csv(path, index=False)
    inputs = module("incident_inputs")
    source = inputs.read_source(path, "canadian_tsb")
    data = inputs.analyse_frames({"canadian_tsb": source})
    report = module("generate_incident_report")
    foundering = report.analyze_founderings(data["foundering"])
    fatality = report.analyze_fatalities(data["fatality"])

    assert foundering["total"] == fatality["total"] == 2
    assert foundering["total_fatalities"] == fatality["total_deaths"] == 3
    assert foundering["by_month"] == fatality["by_month"] == expected


@pytest.mark.parametrize(
    "dates, expected",
    [
        (
            ["2020-01-01T12:00:00Z", "13:50:00 -0500 (EST)"],
            {"2020-01": {"incident_id": 2, "fatalities": 4}},
        ),
        (
            ["20200101", None],
            {"2020-01": {"incident_id": 2, "fatalities": 4}},
        ),
        (
            ["2020-01-01", "2020-01-31 23:30:00-05"],
            {"2020-01": {"incident_id": 3, "fatalities": 5}},
        ),
        (
            ["2020-01-31T23:30:00-05", "2020-02-01T00:30:00+05"],
            {
                "2020-01": {"incident_id": 2, "fatalities": 4},
                "2020-02": {"incident_id": 1, "fatalities": 1},
            },
        ),
        (
            ["2020-01-31T23:30:00-05:00", "2020-02-01T00:30:00+05:00"],
            {
                "2020-01": {"incident_id": 2, "fatalities": 4},
                "2020-02": {"incident_id": 1, "fatalities": 1},
            },
        ),
        (
            ["2020-01-01", "1/31/2020 1:50 PM"],
            {"2020-01": {"incident_id": 3, "fatalities": 5}},
        ),
        (
            ["2020-01-01", "1/31/2020 12:00 AM"],
            {"2020-01": {"incident_id": 3, "fatalities": 5}},
        ),
        (
            ["2020-01-01", "32/1/20"],
            {"2020-01": {"incident_id": 2, "fatalities": 4}},
        ),
        (
            ["2020-01-01", "13/01/2020"],
            {"2020-01": {"incident_id": 2, "fatalities": 4}},
        ),
        (
            ["2020-01-01", "2020-01-31 23:59:60"],
            {"2020-01": {"incident_id": 2, "fatalities": 4}},
        ),
        (
            ["2020-01-01", "2020-01-31 23:59:61"],
            {"2020-01": {"incident_id": 2, "fatalities": 4}},
        ),
        (
            ["2020-01-01", "1/31/2020  1:50:00 PM"],
            {"2020-01": {"incident_id": 3, "fatalities": 5}},
        ),
        (
            ["2020-01-01", "2020-01-31  1:50:00"],
            {"2020-01": {"incident_id": 3, "fatalities": 5}},
        ),
        (
            ["2020-01-01", "2020-01-31\t1:50:00"],
            {"2020-01": {"incident_id": 3, "fatalities": 5}},
        ),
        (
            ["2020-01-01", "20200131T235959"],
            {"2020-01": {"incident_id": 3, "fatalities": 5}},
        ),
        (
            ["2020-01-01", "20200131T2359"],
            {"2020-01": {"incident_id": 3, "fatalities": 5}},
        ),
    ],
    ids=[
        "utc-and-clock",
        "compact-and-blank",
        "whole-hour-and-date",
        "whole-hour-month-boundary",
        "local-month-boundary",
        "dated-pm",
        "dated-midnight-am",
        "day-32-as-month",
        "month-13",
        "second-60",
        "second-61",
        "padded-hour-pm",
        "padded-hour-24h",
        "tab-before-hour",
        "compact-clock-seconds",
        "compact-clock-minutes",
    ],
)
def test_verified_incident_months(inputs, sinkings, dates, expected):
    root, manifest_path, manifest = inputs
    fetcher = module("incident_inputs")
    tsb = manifest["sources"][0]
    path = root / tsb["path"]
    sinkings["OccDate"] = dates
    sinkings["TotalDeaths"] = [2, 1]
    sinkings.to_csv(path, index=False)
    tsb["sha256"] = fetcher.sha256(path)
    # Only E is blank. A, B and D are fatal founderings with 2 + 1 + 2 deaths.
    manifest["counts"].update(
        excluded_empty_description_rows=1,
        analysed_rows=4,
        foundering_rows=3,
        fatal_incident_rows=3,
    )
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    data = fetcher.load_inputs(root, manifest_path)
    report = module("generate_incident_report")
    foundering = report.analyze_founderings(data["foundering"])
    fatality = report.analyze_fatalities(data["fatality"])
    assert foundering["total"] == fatality["total"] == 3
    assert foundering["total_fatalities"] == fatality["total_deaths"] == 5
    assert foundering["by_month"] == fatality["by_month"] == expected


def test_dlp_compact_date_survives_blank(inputs):
    root, _, manifest = inputs
    path = root / manifest["sources"][1]["path"]
    fetcher = module("incident_inputs")
    dlp = fetcher.read_source(path, "dlp_historical")
    dlp["Date"] = [None, "20200104", None]
    dlp.to_csv(path, index=False)
    source = fetcher.read_source(path, "dlp_historical")
    dates = fetcher.normalize(source, "dlp_historical")["date"]
    assert dates.isna().tolist() == [True, False, True]
    assert dates.iloc[1].isoformat() == "2020-01-04T00:00:00"


def test_normalize_keeps_local_time_without_zone(sinkings):
    sinkings["OccDate"] = ["2020-01-31T23:30:00-05:00", "02/01/20 00:30:00"]
    dates = module("incident_inputs").normalize(sinkings, "canadian_tsb")["date"]
    assert dates.dt.tz is None
    assert dates.dt.strftime("%Y-%m-%d %H:%M").tolist() == [
        "2020-01-31 23:30",
        "2020-02-01 00:30",
    ]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("1/31/2020 1:50 PM", "2020-01-31 13:50"),
        ("1/31/2020 12:00 AM", "2020-01-31 00:00"),
        ("1/31/2020 12:30 p.m.", "2020-01-31 12:30"),
        ("1/31/2020 1:50PM -0500", "2020-01-31 13:50"),
        ("2/29/2020", "2020-02-29 00:00"),
        ("1/1/69", "1969-01-01 00:00"),
        ("1/1/68", "2068-01-01 00:00"),
        ("32/1/20", None),
        ("13/01/2020", None),
        ("1/32/2020", None),
        ("2/29/2021", None),
        ("1/31/2020 13:50 PM", None),
        ("1/31/2020 0:50 AM", None),
        ("2020-01-01 24:00", None),
        ("2020-01-01 23:60", None),
        ("2020-01-01 23:59:60", None),
        ("2020-01-01 23:59:61", None),
        ("2020-01-31  1:50:00", "2020-01-31 01:50"),
        ("1/31/2020  1:50:00 PM", "2020-01-31 13:50"),
        ("  1:50:00 PM", None),
        ("0000-01-01", None),
        ("1:50 PM", None),
        ("20200131T235959", "2020-01-31 23:59"),
        ("20200131T2359", "2020-01-31 23:59"),
        ("2020-01-31T235959.5", "2020-01-31 23:59"),
        ("20200131 0000", "2020-01-31 00:00"),
        ("20200131T235959-0500", "2020-01-31 23:59"),
        ("1/31/2020 2359", "2020-01-31 23:59"),
        ("20200131T2400", None),
        ("20200131T2360", None),
        ("20200131T235960", None),
        ("20200131T235", None),
        ("20200131T23595", None),
        ("20200131T2359 PM", None),
        ("T235959", None),
        ("235959", None),
    ],
)
def test_month_first_dates_are_validated(sinkings, text, expected):
    sinkings["OccDate"] = ["2020-01-01", text]
    date = module("incident_inputs").normalize(sinkings, "canadian_tsb")["date"][1]
    found = None if date != date else date.strftime("%Y-%m-%d %H:%M")
    assert found == expected


def test_only_complete_date_text_supplies_a_month(sinkings):
    from datetime import datetime, timedelta

    import numpy as np
    import pandas as pd

    invalid = [
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        None,
        np.timedelta64(1, "s"),
        timedelta(days=1),
        np.datetime64("2020-01-01"),
        datetime(2020, 1, 1),
        np.int32(20200101),
        1j,
        "2020",
        "2020-02",
        "2020-02-30",
        "2020-01-01 garbage",
        "2020-01-01T",
        "2020-01-01T00:00:00+00:90",
    ]
    normalize = module("incident_inputs").normalize
    frame = sinkings.reindex(range(len(invalid)))
    frame["OccDate"] = pd.Series(invalid, dtype=object)
    assert normalize(frame, "canadian_tsb")["date"].isna().all()
    frame["OccDate"] = np.nan
    assert normalize(frame, "canadian_tsb")["date"].isna().all()


def test_incident_input_arguments(sinkings, inputs):
    from datetime import datetime, timedelta

    import numpy as np

    fetcher = module("incident_inputs")
    root, _, manifest = inputs
    path = root / manifest["sources"][0]["path"]
    for invalid in (
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        None,
        np.timedelta64(1, "s"),
        timedelta(days=1),
        np.datetime64("2020-01-01"),
        datetime(2020, 1, 1),
        np.int32(1),
        1j,
        "unknown",
    ):
        with pytest.raises(ValueError, match="source"):
            fetcher.normalize(sinkings, invalid)
        with pytest.raises(ValueError, match="DataFrame"):
            fetcher.normalize(invalid, "canadian_tsb")
        with pytest.raises(ValueError, match="source"):
            fetcher.read_source(path, invalid)
        with pytest.raises(ValueError, match="path"):
            fetcher.read_source(invalid, "canadian_tsb")


@pytest.mark.parametrize("action", ["fetch", "verify"])
def test_header_only_source_cannot_establish_agreement(inputs, action, monkeypatch):
    root, manifest_path, manifest = inputs
    fetcher = module("incident_inputs")
    tsb = manifest["sources"][0]
    path = root / tsb["path"]
    path.write_bytes(path.read_bytes().splitlines(keepends=True)[0])
    tsb.update(row_count=0, sha256=fetcher.sha256(path))
    manifest["counts"].update(
        input_rows=3,
        excluded_empty_description_rows=1,
        analysed_rows=2,
        foundering_rows=1,
        fatal_incident_rows=1,
    )
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8", newline="\n")

    def download(source, temporary):
        temporary.write_bytes((root / source["path"]).read_bytes())

    monkeypatch.setattr(fetcher, "download_input", download)
    with pytest.raises(ValueError, match="no records"):
        if action == "fetch":
            fetcher.fetch_inputs(root, manifest_path)
        else:
            fetcher.load_inputs(root, manifest_path)
