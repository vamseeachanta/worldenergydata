"""Offline refresh tests. All incident rows in the fixture are synthetic."""

import csv
import hashlib
import importlib.util
import json
import shutil
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
MODULE = (
    ROOT / "packages/worldenergydata-bsee/src/worldenergydata/hse/public_refresh.py"
)
spec = importlib.util.spec_from_file_location("hse_public_refresh", MODULE)
refresh = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = refresh
spec.loader.exec_module(refresh)
FIXTURE = Path(__file__).parent / "fixtures/incinv_synthetic.csv"
URL = "https://www.data.bsee.gov/Other/Files/IncInvRawData.zip"


@pytest.fixture
def case(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    raw = data / "incidents.csv"
    raw.write_bytes(FIXTURE.read_bytes())
    manifest = {
        "source_kind": "synthetic",
        "files": [
            {
                "file": raw.name,
                "url": URL,
                "downloaded_at": "2026-10-01T00:00:00Z",
                "size_bytes": raw.stat().st_size,
                "sha256": hashlib.sha256(raw.read_bytes()).hexdigest(),
            }
        ],
    }
    cfg = {
        "taxonomy_dir": str(
            ROOT
            / "packages/worldenergydata-safety_analysis/src"
            / "worldenergydata/safety_analysis/taxonomy"
        ),
        "data_dir": str(data),
        "output_dir": str(tmp_path / "outputs"),
        "source_file": raw.name,
        "source_kind": "synthetic",
        "encoding": "utf-8",
        "quantity": "investigation records",
        "unit": "count",
        "earliest_date": "1900-01-01",
        "latest_date": "2026-10-01",
    }
    (data / "manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8", newline="\n"
    )
    return cfg, raw, manifest


@pytest.fixture
def public_case(case):
    cfg, source, _ = case
    data = Path(cfg["data_dir"])
    raw = data / "mv_acc_investigations.txt"
    raw.write_bytes(source.read_bytes())
    archive = data / "IncInvRawData.zip"
    member = "IncInvRawData/mv_acc_investigations.txt"
    with zipfile.ZipFile(archive, "w") as zipped:
        zipped.writestr(member, raw.read_bytes())
    manifest = {"source_kind": "public", "files": []}
    for path in (archive, raw):
        manifest["files"].append(
            {
                "file": path.name,
                "url": URL,
                "downloaded_at": "2026-10-01T00:00:00Z",
                "http_status": 200,
                "etag": None,
                "last_modified": None,
                "size_bytes": path.stat().st_size,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        )
    manifest["files"][1]["archive_member"] = member
    cfg.update(source_kind="public", source_file=raw.name, url=URL)
    (data / "manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8", newline="\n"
    )
    return cfg, raw, manifest


def test_public_refresh_from_installed_layout(public_case, tmp_path, monkeypatch):
    package = tmp_path / "site-packages/worldenergydata"
    for name in (
        "public_refresh.py",
        "annual_statistics.py",
        "importers/input_quality.py",
    ):
        target = package / "hse" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(MODULE.parent / name, target)
    (package / "reporting").mkdir()
    shutil.copy(
        ROOT
        / "packages/worldenergydata-reporting/src/worldenergydata/reporting/chart_bundle.py",
        package / "reporting",
    )
    monkeypatch.setattr(refresh, "__file__", str(package / "hse/public_refresh.py"))
    cfg, _, _ = public_case
    assert refresh.analyze(cfg)["drill_by_year"] == {"2020": 1, "2021": 0, "2022": 1}


def reseal(cfg, raw, manifest):
    entry = manifest["files"][0]
    entry["sha256"] = hashlib.sha256(raw.read_bytes()).hexdigest()
    entry["size_bytes"] = raw.stat().st_size
    (Path(cfg["data_dir"]) / "manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8", newline="\n"
    )


def edit_rows(cfg, raw, manifest, edit):
    with raw.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames
        rows = list(reader)
    edit(rows)
    with raw.open("w", encoding="utf-8", newline="\n") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    reseal(cfg, raw, manifest)


def test_synthetic_headlines_and_chart_exports(case):
    cfg, _, _ = case
    before = {k: v for k, v in sys.modules.items() if k.startswith("worldenergydata")}
    result = refresh.analyze(cfg)
    # Hand count: four rows, two DRILL rows; 100 * 2 / 4 = 50.0%.
    assert result["incinv_total_records"] == 4
    assert result["drill_total"] == 2
    assert result["drill_pct_of_incinv"] == 50.0
    assert result["drill_by_year"] == {"2020": 1, "2021": 0, "2022": 1}
    assert result["drill_year_range"] == [2020, 2022]
    assert result["drill_confidence_buckets"] == {
        "direct_code(>=0.90)": 1,
        "keyword_low(<0.50)": 1,
    }
    assert result["drill_subactivity_distribution"] == {"well_control": 1, "logging": 1}
    assert result["drill_top_areas"] == {"AA": 1, "CC": 1}
    assert result["drill_distinct_leases"] == 1
    assert result["drill_severity_proxy"] == {"major": 1, "other": 1}
    assert result["source"]["source_kind"] == "synthetic"
    assert result["source"]["files"][0]["downloaded_at"] == "2026-10-01T00:00:00Z"
    out = Path(cfg["output_dir"])
    qa = json.loads((out / "incinv-qa.json").read_text(encoding="utf-8"))
    assert qa["status"] == "pass"
    assert qa["date_range"] == ["2020-01-02", "2022-04-05"]
    assert qa["missing_optional_leases"] == 1
    inventory = json.loads((out / refresh.INVENTORY).read_text(encoding="utf-8"))
    assert inventory["total_rows"] == 4
    assert inventory["intervention_keyword_hits"]["workover"] == 1
    assert inventory["intervention_keyword_hits"]["wireline"] == 1
    assert inventory["war_join"]["status"] == "not_evaluated"
    for name in refresh.CHARTS:
        with (out / f"{name}.csv").open(encoding="utf-8", newline="") as stream:
            rows = list(csv.reader(stream))
        assert rows[0] == ["category", "investigation records [count]"]
        assert (
            dict((row[0], int(row[1])) for row in rows[1:])
            == result[refresh.CHARTS[name]]
        )
        assert sum(int(row[1]) for row in rows[1:]) == result["drill_total"]
    assert {
        k: v for k, v in sys.modules.items() if k.startswith("worldenergydata")
    } == before


@pytest.mark.parametrize(
    "mode,reason",
    [
        ("empty", "row_count"),
        ("duplicate", "duplicate_keys"),
        ("missing_key", "missing_keys"),
        ("bad_date", "date_range"),
        ("future_date", "date_range"),
        ("unit", "unit"),
        ("digest", "integrity"),
        ("size", "integrity"),
        ("missing_manifest", "provenance"),
        ("missing_timestamp", "provenance"),
        ("bad_url", "provenance"),
        ("missing_column", "schema"),
        ("duplicate_column", "schema"),
        ("encoding", "schema"),
        ("non_utc", "provenance"),
        ("source_kind", "provenance"),
        ("old_date", "date_range"),
        ("malformed_row", "schema"),
    ],
)
def test_fail_closed(case, mode, reason):
    cfg, raw, manifest = case
    refresh.analyze(cfg)  # A failed refresh must also invalidate earlier numbers.
    if mode == "empty":
        edit_rows(cfg, raw, manifest, lambda rows: rows.clear())
    elif mode == "duplicate":
        edit_rows(cfg, raw, manifest, lambda rows: rows.append(rows[0].copy()))
    elif mode == "missing_key":
        edit_rows(cfg, raw, manifest, lambda rows: rows[0].update(AREA_BLOCK=""))
    elif mode in {"bad_date", "future_date"}:
        value = "bad" if mode == "bad_date" else "1/1/2099"
        edit_rows(cfg, raw, manifest, lambda rows: rows[0].update(DATE_OCCURRED=value))
    elif mode == "old_date":
        edit_rows(
            cfg, raw, manifest, lambda rows: rows[0].update(DATE_OCCURRED="1/1/1899")
        )
    elif mode == "non_utc":
        manifest["files"][0]["downloaded_at"] = "2026-10-01T00:00:00+01:00"
    elif mode == "source_kind":
        cfg["source_kind"] = "unsupported"
    elif mode == "duplicate_column":
        text = raw.read_text(encoding="utf-8").replace(
            "DATE_OCCURRED,", "DATE_OCCURRED,DATE_OCCURRED,", 1
        )
        raw.write_text(text, encoding="utf-8", newline="\n")
        reseal(cfg, raw, manifest)
    elif mode == "encoding":
        raw.write_bytes(raw.read_bytes() + b"\xff")
        reseal(cfg, raw, manifest)
    elif mode == "unit":
        cfg["unit"] = "barrels"
    elif mode == "digest":
        raw.write_bytes(raw.read_bytes() + b"\n")
    elif mode == "size":
        manifest["files"][0]["size_bytes"] += 1
    elif mode == "missing_manifest":
        manifest["files"] = []
    elif mode == "missing_timestamp":
        manifest["files"][0].pop("downloaded_at")
    elif mode == "bad_url":
        manifest["files"][0]["url"] = "https://example.org/unknown.zip"
    elif mode == "missing_column":
        raw.write_text("DATE_OCCURRED\n1/1/2020\n", encoding="utf-8", newline="\n")
        reseal(cfg, raw, manifest)
    elif mode == "malformed_row":
        raw.write_bytes(raw.read_bytes() + b"1/1/2020\n")
        reseal(cfg, raw, manifest)
    if mode in {"size", "missing_manifest", "missing_timestamp", "bad_url", "non_utc"}:
        (Path(cfg["data_dir"]) / "manifest.json").write_text(
            json.dumps(manifest), encoding="utf-8", newline="\n"
        )
    with pytest.raises(refresh.QAError, match=reason):
        refresh.analyze(cfg)
    out = Path(cfg["output_dir"])
    qa = json.loads((out / "incinv-qa.json").read_text(encoding="utf-8"))
    assert qa["status"] == "not_evaluated"
    assert reason in qa["reason"]
    for name in (refresh.HEADLINES, refresh.INVENTORY, "incinv-manifest.json"):
        failed = json.loads((out / name).read_text(encoding="utf-8"))
        assert failed["status"] == "not_evaluated"
        assert set(failed) == {"status", "reason"}
    for name in refresh.CHARTS:
        assert len((out / f"{name}.csv").read_text(encoding="utf-8").splitlines()) == 1


def test_public_manifest_qualifies_offline_and_resumes(public_case, monkeypatch):
    cfg, _, manifest = public_case

    def no_network(*args):
        pytest.fail("Verified public inputs must resume offline")

    monkeypatch.setattr(refresh, "_download", no_network)
    result = refresh.analyze(cfg)
    # Hand count: four fixture rows, two DRILL rows; 100 * 2 / 4 = 50.0%.
    assert result["incinv_total_records"] == 4
    assert result["drill_total"] == 2
    assert result["drill_pct_of_incinv"] == 50.0
    assert result["source"] == manifest
    assert refresh.fetch(cfg) == manifest


def test_configured_source_encoding_is_preserved(case):
    cfg, raw, manifest = case
    cfg["encoding"] = "latin-1"
    raw.write_bytes(raw.read_bytes().replace(b"Fire", "Fire \u00e9".encode("latin-1")))
    reseal(cfg, raw, manifest)
    result = refresh.analyze(cfg)
    assert result["incinv_total_records"] == 4
    assert result["drill_total"] == 2


def corrupt_public_evidence(cfg, raw, manifest, mode):
    entries = manifest["files"]
    if mode == "missing_archive":
        entries.pop(0)
    elif mode == "missing_member":
        entries.pop(1)
    elif mode == "duplicate_entry":
        entries.append(entries[0].copy())
    elif mode in {"bad_archive_status", "bad_member_status"}:
        entries[mode == "bad_member_status"]["http_status"] = 503
    elif mode == "missing_http_status":
        for entry in entries:
            entry.pop("http_status")
    elif mode == "noninteger_http_status":
        entries[0]["http_status"] = 200.0
    elif mode == "wrong_member":
        entries[1]["archive_member"] = "IncInvRawData/other.txt"
    elif mode == "missing_member_evidence":
        entries[1].pop("archive_member")
    elif mode == "extracted_mismatch":
        raw.write_bytes(raw.read_bytes().replace(b"Blowout", b"Explosion"))
    elif mode == "archive_member_absent":
        with zipfile.ZipFile(Path(cfg["data_dir"]) / entries[0]["file"], "w") as zipped:
            zipped.writestr("IncInvRawData/other.txt", raw.read_bytes())
    elif mode == "corrupt_archive":
        (Path(cfg["data_dir"]) / entries[0]["file"]).write_bytes(b"invalid archive")
    elif mode == "invalid_entries":
        entries.append(None)
    elif mode == "source_kind":
        manifest["source_kind"] = "synthetic"
    for entry in entries:
        if isinstance(entry, dict):
            payload = (Path(cfg["data_dir"]) / entry["file"]).read_bytes()
            entry.update(
                size_bytes=len(payload), sha256=hashlib.sha256(payload).hexdigest()
            )
    (Path(cfg["data_dir"]) / "manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8", newline="\n"
    )


@pytest.mark.parametrize("operation", ["analyze", "fetch"])
@pytest.mark.parametrize(
    "mode",
    [
        "missing_archive",
        "missing_member",
        "duplicate_entry",
        "bad_archive_status",
        "bad_member_status",
        "missing_http_status",
        "noninteger_http_status",
        "wrong_member",
        "missing_member_evidence",
        "extracted_mismatch",
        "archive_member_absent",
        "corrupt_archive",
        "invalid_entries",
        "source_kind",
    ],
)
def test_public_manifest_rejects_incomplete_evidence(public_case, operation, mode):
    cfg, raw, manifest = public_case
    refresh.analyze(cfg)
    corrupt_public_evidence(cfg, raw, manifest, mode)
    with pytest.raises(refresh.QAError, match="provenance"):
        getattr(refresh, operation)(cfg)
    if operation == "analyze":
        out = Path(cfg["output_dir"])
        for name in (
            refresh.HEADLINES,
            refresh.INVENTORY,
            "incinv-manifest.json",
            "incinv-qa.json",
        ):
            assert (
                json.loads((out / name).read_text(encoding="utf-8"))["status"]
                == "not_evaluated"
            )
        assert "Not evaluated" in (out / refresh.HTML).read_text(encoding="utf-8")
        for name in refresh.CHARTS:
            assert (
                len((out / f"{name}.csv").read_text(encoding="utf-8").splitlines()) == 1
            )


def test_download_manifest_and_resume(tmp_path, monkeypatch):
    archive = tmp_path / "source.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("IncInvRawData/mv_acc_investigations.txt", FIXTURE.read_bytes())
    calls = []

    def fake_download(url, destination):
        calls.append(url)
        destination.write_bytes(archive.read_bytes())
        return {
            "http_status": 200,
            "effective_url": URL,
            "etag": '"synthetic-tag"',
            "last_modified": "Thu, 01 Oct 2026 00:00:00 GMT",
        }

    monkeypatch.setattr(refresh, "_download", fake_download)
    cfg = {"data_dir": str(tmp_path / "data"), "url": URL, "source_kind": "public"}
    manifest = refresh.fetch(cfg)
    assert calls == [URL]
    assert manifest["files"][0]["http_status"] == 200
    assert all(entry["effective_url"] == URL for entry in manifest["files"])
    assert manifest["files"][0]["etag"] == '"synthetic-tag"'
    assert manifest["files"][0]["last_modified"] == "Thu, 01 Oct 2026 00:00:00 GMT"
    for entry in manifest["files"]:
        payload = (Path(cfg["data_dir"]) / entry["file"]).read_bytes()
        assert entry["size_bytes"] == len(payload)
        assert entry["sha256"] == hashlib.sha256(payload).hexdigest()
        assert entry["downloaded_at"].endswith("Z")
    assert refresh.fetch(cfg) == manifest
    assert calls == [URL]


def test_network_failure_has_no_manifest(tmp_path, monkeypatch):
    def unavailable(url, destination):
        raise refresh.NetworkError("BLOCKED-NETWORK")

    monkeypatch.setattr(refresh, "_download", unavailable)
    cfg = {"data_dir": str(tmp_path), "url": URL, "source_kind": "public"}
    with pytest.raises(refresh.NetworkError, match="BLOCKED-NETWORK"):
        refresh.fetch(cfg)
    assert not (tmp_path / "manifest.json").exists()


@pytest.mark.parametrize("source_date", ["2026-10-01", "2026-11-01"])
def test_renderer_and_failed_qa_replace_public_page(case, source_date):
    cfg, raw, manifest = case
    spec = importlib.util.spec_from_file_location(
        "hse_renderer", ROOT / "scripts/exploration/drilling_hse_render_html.py"
    )
    renderer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(renderer)
    manifest["files"][0]["downloaded_at"] = f"{source_date}T00:00:00Z"
    reseal(cfg, raw, manifest)
    result = refresh.analyze(cfg)
    result["generated_at"] = "2099-12-31T00:00:00Z"
    out = Path(cfg["output_dir"])
    (out / refresh.HEADLINES).write_text(
        json.dumps(result), encoding="utf-8", newline="\n"
    )
    page = out / "report.html"
    renderer.render(out / refresh.HEADLINES, page)
    text = page.read_text(encoding="utf-8")
    assert "<td>1</td><td>2026-07-05</td>" in text
    for revision in (2, 3):
        assert f"<td>{revision}</td><td>2026-10-22</td>" in text
    assert f"Current source download: {source_date}T00:00:00Z" in text
    assert "2099-12-31" not in text
    assert "exact archived input" in text
    assert "Correct earlier reproducibility wording" in text
    for value, label in [
        ("2", "DRILL.* investigation records"),
        ("4", "INCINV records screened"),
        ("50.0%", "of investigation records"),
        ("1", "well-control investigation records"),
    ]:
        assert f'<div class="v">{value}</div>\n  <div class="l">{label}</div>' in text
    assert URL in text
    assert "2020-01-02 to 2022-04-05" in text
    assert "incinv-qa.json" in text
    assert "drilling-year-values.csv" in text
    edit_rows(cfg, raw, manifest, lambda rows: rows.clear())
    with pytest.raises(refresh.QAError):
        refresh.analyze(cfg)
    renderer.render(out / refresh.HEADLINES, page)
    text = page.read_text(encoding="utf-8")
    assert "Not evaluated" in text
    assert "Plotly.newPlot" not in text
    assert "kpi" not in text


@pytest.mark.parametrize(
    "script",
    ["drilling_hse_patterns_analysis.py", "intervention_hse_phase1a_explore.py"],
)
def test_cli_offline_config_from_another_directory(case, tmp_path, script):
    import subprocess

    cfg, _, _ = case
    path = tmp_path / "config.json"
    path.write_text(json.dumps(cfg), encoding="utf-8", newline="\n")
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            str(ROOT / "scripts/exploration" / script),
            "--config",
            str(path),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "screened 4" in result.stdout
    assert (Path(cfg["output_dir"]) / refresh.INVENTORY).exists()


def test_failed_network_invalidates_existing_public_outputs(case, monkeypatch):
    cfg, _, _ = case
    spec = importlib.util.spec_from_file_location(
        "hse_cli", ROOT / "scripts/exploration/drilling_hse_patterns_analysis.py"
    )
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    refresh.analyze(cfg)
    config_file = Path(cfg["data_dir"]).parent / "config.json"
    config_file.write_text(json.dumps(cfg), encoding="utf-8", newline="\n")
    monkeypatch.setattr(cli, "workflow", lambda: refresh)

    def blocked(config):
        raise refresh.NetworkError("BLOCKED-NETWORK")

    monkeypatch.setattr(refresh, "fetch", blocked)
    with pytest.raises(refresh.NetworkError):
        cli.main(["--config", str(config_file), "--fetch"])
    out = Path(cfg["output_dir"])
    assert (
        json.loads((out / refresh.HEADLINES).read_text(encoding="utf-8"))["status"]
        == "not_evaluated"
    )
    assert "Not evaluated" in (out / "drilling-hse-patterns-2026-07-05.html").read_text(
        encoding="utf-8"
    )


def test_download_records_response_headers(tmp_path, monkeypatch):
    import subprocess

    def response(command, **kwargs):
        headers = Path(command[command.index("--dump-header") + 1])
        headers.write_text(
            'HTTP/1.1 302 Found\r\nETag: "redirect"\r\n\r\n'
            'HTTP/2 200\r\neTaG: "synthetic-tag"\r\n'
            "Last-Modified: Thu, 01 Oct 2026 00:00:00 GMT\r\n\r\n",
            encoding="utf-8",
            newline="\n",
        )
        return subprocess.CompletedProcess(command, 0, stdout=f"200\n{URL}", stderr="")

    monkeypatch.setattr(refresh.subprocess, "run", response)
    destination = tmp_path / "archive.zip"
    evidence = refresh._download(URL, destination)
    assert evidence == {
        "http_status": 200,
        "effective_url": URL,
        "etag": '"synthetic-tag"',
        "last_modified": "Thu, 01 Oct 2026 00:00:00 GMT",
    }
    request = json.loads(
        destination.with_suffix(".request.json").read_text(encoding="utf-8")
    )
    assert request["etag"] == evidence["etag"]
    assert request["last_modified"] == evidence["last_modified"]
    assert request["effective_url"] == URL


@pytest.mark.parametrize(
    "effective_url",
    [
        "",
        "https://redirect.invalid/archive.zip",
        "http://www.data.bsee.gov/archive.zip",
        "https://www.data.bsee.gov.redirect.invalid/archive.zip",
        URL.replace("://", "://invalid" + chr(64)),
        "https://www.data.bsee.gov:8443/archive.zip",
        "https://www.data.bsee.gov:invalid/archive.zip",
    ],
)
def test_download_rejects_unqualified_effective_url(
    tmp_path, monkeypatch, effective_url
):
    import subprocess

    def response(command, **kwargs):
        destination = Path(command[command.index("--output") + 1])
        with zipfile.ZipFile(destination, "w") as zipped:
            zipped.writestr(
                "IncInvRawData/mv_acc_investigations.txt", FIXTURE.read_bytes()
            )
        # Model both the old status-only curl output and the new origin evidence.
        template = command[command.index("--write-out") + 1]
        output = "200" if template == "%{http_code}" else f"200\n{effective_url}"
        return subprocess.CompletedProcess(command, 0, stdout=output, stderr="")

    monkeypatch.setattr(refresh.subprocess, "run", response)
    cfg = {"data_dir": str(tmp_path / "data"), "url": URL, "source_kind": "public"}
    with pytest.raises(refresh.NetworkError, match="BLOCKED-NETWORK"):
        refresh.fetch(cfg)
    assert not (Path(cfg["data_dir"]) / "manifest.json").exists()


@pytest.mark.parametrize(
    "effective_url",
    [URL, "https://www.data.bsee.gov/redirected.zip"],
)
def test_download_constrains_protocols_and_records_origin(
    tmp_path, monkeypatch, effective_url
):
    import subprocess

    def response(command, **kwargs):
        assert command[command.index("--proto") + 1] == "=https"
        assert command[command.index("--proto-redir") + 1] == "=https"
        assert (
            command[command.index("--write-out") + 1]
            == "%{http_code}\n%{url_effective}"
        )
        return subprocess.CompletedProcess(
            command, 0, stdout=f"200\n{effective_url}", stderr=""
        )

    monkeypatch.setattr(refresh.subprocess, "run", response)
    assert (
        refresh._download(URL, tmp_path / "archive.zip")["effective_url"]
        == effective_url
    )


@pytest.mark.parametrize("operation", ["fetch", "analyze"])
def test_public_manifest_rejects_recorded_cross_host_redirect(public_case, operation):
    cfg, _, manifest = public_case
    manifest["files"][0]["effective_url"] = "https://redirect.invalid/archive.zip"
    (Path(cfg["data_dir"]) / "manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8", newline="\n"
    )
    with pytest.raises(refresh.QAError, match="provenance"):
        getattr(refresh, operation)(cfg)


def test_years_cover_source_window_when_drill_is_sparse(case):
    cfg, raw, manifest = case
    edit_rows(cfg, raw, manifest, lambda rows: rows[1].update(DATE_OCCURRED="1/1/2018"))
    result = refresh.analyze(cfg)
    assert result["drill_by_year"] == {
        "2018": 0,
        "2019": 0,
        "2020": 1,
        "2021": 0,
        "2022": 1,
    }
    edit_rows(
        cfg,
        raw,
        manifest,
        lambda rows: [row.update(ACCIDENT_TYPE="Fire") for row in rows],
    )
    result = refresh.analyze(cfg)
    assert result["drill_total"] == 0
    assert result["drill_by_year"] == {str(year): 0 for year in range(2018, 2023)}
    assert result["drill_year_range"] is None
    assert result["drill_confidence_buckets"] == {}


@pytest.mark.parametrize(
    "text,label",
    [
        ("Fatality, Blowout", "fatality"),
        ("Explosion, LTA", "major"),
        ("LTA, Fire", "injury_lost_time"),
        ("RW/JT", "injury_lost_time"),
        ("Damage >$25K, Muster", "serious"),
        ("Evacuation", "evacuation_muster"),
        ("unclassified", "other"),
    ],
)
def test_analyst_severity_precedence(text, label):
    assert refresh._severity(text) == label


def read_table(cfg, name):
    out = Path(cfg["output_dir"])
    with (out / f"{name}.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.reader(stream))
    return rows, json.loads((out / f"{name}.json").read_text(encoding="utf-8"))


def test_annual_counts_by_severity_proxy_flag_the_download_year(case):
    """Hand count: one record in 2020, two in 2021 and one in 2022 (#1682)."""
    cfg, raw, manifest = case
    edit_rows(cfg, raw, manifest, lambda r: r[3].update(DATE_OCCURRED="4/5/2026"))
    refresh.analyze(cfg)
    rows, payload = read_table(cfg, refresh.ANNUAL)
    assert rows == [
        list(refresh.ANNUAL_COLUMNS),
        ["2020", "major", "1", "false"],
        ["2021", "injury_lost_time", "1", "false"],
        ["2021", "serious", "1", "false"],
        # Downloaded on 1 October 2026, so 2026 is not a full year.
        ["2026", "other", "1", "true"],
    ]
    assert payload["unit"] == "count"
    assert payload["coverage"] == ["1900-01-01", "2026-10-01"]
    assert payload["downloaded_at"] == "2026-10-01T00:00:00Z"
    assert payload["source_sha256"] == manifest["files"][0]["sha256"]
    assert [list(map(str, row.values())) for row in payload["values"]] == rows[1:]


def test_quality_table_lists_kept_records_after_a_good_refresh(case):
    """The fourth row, "Wireline", matches no severity term and stays counted."""
    cfg, _, _ = case
    assert refresh.analyze(cfg)["incinv_total_records"] == 4
    rows, payload = read_table(cfg, refresh.QUALITY)
    assert rows == [list(refresh.QUALITY_COLUMNS), ["unknown_code", "1", "4", "kept"]]
    assert payload["status"] == "evaluated"
    assert payload["row_count"] == 4


@pytest.mark.parametrize(
    "edit,expected",
    [
        (lambda r: r.append(r[0].copy()), ["duplicate_key", "2", "1", "flagged"]),
        (lambda r: r[1].update(AREA_BLOCK=""), ["missing_key", "1", "2", "flagged"]),
        (
            lambda r: r[2].update(DATE_OCCURRED="bad"),
            ["invalid_date", "1", "3", "flagged"],
        ),
        (
            lambda r: r[2].update(DATE_OCCURRED="1/1/2099"),
            ["out_of_window_date", "1", "3", "flagged"],
        ),
    ],
    ids=["duplicate", "missing", "invalid", "future"],
)
def test_quality_table_explains_a_stopped_refresh(case, edit, expected):
    """A stopped refresh keeps the defect table and no yearly values (#1680)."""
    cfg, raw, manifest = case
    refresh.analyze(cfg)
    edit_rows(cfg, raw, manifest, edit)
    with pytest.raises(refresh.QAError):
        refresh.analyze(cfg)
    rows, payload = read_table(cfg, refresh.QUALITY)
    assert expected in rows
    assert payload["rule_meaning"]["flagged"].startswith("the refresh stops")
    rows, payload = read_table(cfg, refresh.ANNUAL)
    assert rows == [list(refresh.ANNUAL_COLUMNS)]
    assert payload["status"] == "not_evaluated"


def test_unverified_source_clears_the_earlier_quality_table(case):
    cfg, raw, _ = case
    refresh.analyze(cfg)
    raw.write_bytes(raw.read_bytes() + b"\n")
    with pytest.raises(refresh.QAError, match="integrity"):
        refresh.analyze(cfg)
    rows, payload = read_table(cfg, refresh.QUALITY)
    assert rows == [list(refresh.QUALITY_COLUMNS)]
    assert payload["status"] == "not_evaluated"


def test_chart_pairs_use_verified_member_and_fail_closed(public_case):
    from worldenergydata.reporting.chart_bundle import validate_chart_bundle

    cfg, raw, manifest = public_case
    result = refresh.analyze(cfg)
    out = Path(cfg["output_dir"])
    entry = manifest["files"][1]
    for name, field in refresh.CHARTS.items():
        bundle = validate_chart_bundle(out / f"{name}.json")
        assert bundle.chart_id == name
        assert bundle.quantity == "investigation records" and bundle.unit == "count"
        assert bundle.input_sha256 == entry["sha256"]
        assert bundle.source.url == URL and bundle.source.date == "2026-10-01"
        assert bundle.retrieved_at == entry["downloaded_at"]
        assert dict(zip(bundle.x_values, bundle.series[0].values)) == result[field]

    raw.write_bytes(b"changed")
    with pytest.raises(refresh.QAError):
        refresh.analyze(cfg)
    for name in refresh.CHARTS:
        assert (
            json.loads((out / f"{name}.json").read_text())["status"] == "not_evaluated"
        )
        assert len((out / f"{name}.csv").read_text().splitlines()) == 1


def test_empty_drilling_categories_do_not_fabricate_chart_points(case):
    from worldenergydata.reporting.chart_bundle import validate_chart_bundle

    cfg, raw, manifest = case
    refresh.analyze(cfg)
    edit_rows(cfg, raw, manifest, lambda rows: rows.__setitem__(slice(None), rows[1:2]))
    result = refresh.analyze(cfg)
    assert result["drill_total"] == 0
    out = Path(cfg["output_dir"])
    yearly = validate_chart_bundle(out / "drilling-year-values.json")
    assert yearly.x_values == ("2021",) and yearly.series[0].values == (0,)
    for category in ("area", "severity", "phase"):
        path = out / f"drilling-{category}-values.json"
        assert json.loads(path.read_text())["status"] == "no_data"
        assert len(path.with_suffix(".csv").read_text().splitlines()) == 1


def test_mismatched_chart_blocks_publication(case, monkeypatch):
    cfg, _, _ = case
    load = refresh._load_file

    def corrupt_chart(path):
        module = load(path)
        if path.stem == "chart_bundle":
            write = module.write_chart_bundle

            def corrupt(bundle, target):
                _, csv_path = write(bundle, target)
                csv_path.write_text("wrong header\n")

            module.write_chart_bundle = corrupt
        return module

    monkeypatch.setattr(refresh, "_load_file", corrupt_chart)
    with pytest.raises(refresh.QAError, match="chart validation"):
        refresh.analyze(cfg)
    out = Path(cfg["output_dir"])
    for path in ("incinv-qa.json", refresh.HEADLINES, "drilling-phase-values.json"):
        assert json.loads((out / path).read_text())["status"] == "not_evaluated"
