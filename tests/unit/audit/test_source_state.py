"""source_state.py classes each source by what is on disk, not by a run's report."""

import importlib.util
import json
import os
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "audit" / "source_state.py"


def _module():
    spec = importlib.util.spec_from_file_location("source_state", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    return repo


def _specs():
    return [
        {
            "id": "a",
            "name": "A",
            "loaded": "modules/a/loaded",
            "raw": ["modules/a/raw"],
            "run_18dec": 100,
        },
        {
            "id": "b",
            "name": "B",
            "loaded": "modules/b/loaded",
            "raw": ["modules/b/raw"],
        },
        {"id": "c", "name": "C", "repo": ["data/c.csv"]},
        {"id": "d", "name": "D", "repo": ["data/missing.csv"]},
        {"id": "e", "name": "E", "repo": ["data/c.csv"], "repo_full": True},
    ]


def _fixture(tmp_path):
    data = tmp_path / "data"
    loaded = data / "modules/a/loaded"
    loaded.mkdir(parents=True)
    pd.DataFrame({"x": range(98)}).to_parquet(loaded / "t.parquet")
    _publish(
        loaded,
        {
            "job_name": "a_refresh",
            "status": "success",
            "last_success_ts": "2026-12-29T22:00:00-06:00",
            "records_updated": 98,
            "error_msg": None,
        },
    )
    # A retained run copy must not be counted twice.
    (loaded / "runs" / "r1").mkdir(parents=True)
    pd.DataFrame({"x": range(98)}).to_parquet(loaded / "runs" / "r1" / "t.parquet")
    # The job's own download copy below loaded/raw is not a second table.
    (loaded / "raw").mkdir()
    pd.DataFrame({"x": range(98)}).to_parquet(loaded / "raw" / "download.parquet")
    (loaded / "raw" / "download.csv").write_text("h\n1\n")
    (data / "modules/a/raw").mkdir(parents=True)
    (data / "modules/a/raw/f.zip").write_bytes(b"zip")
    (data / "modules/b/raw").mkdir(parents=True)
    (data / "modules/b/raw/f.zip").write_bytes(b"zip")
    repo = _repo(tmp_path)
    (repo / "data").mkdir()
    (repo / "data/c.csv").write_text("h\n1\n2\n3\n")
    return data, repo


def test_states_counts_and_change(tmp_path, monkeypatch):
    module = _module()
    monkeypatch.setattr(module, "SOURCES", _specs())
    data, repo = _fixture(tmp_path)
    state = module.build(data, repo, "2026-12-30")
    rows = {r["id"]: r for r in state["sources"]}
    assert rows["a"]["state"] == "loaded"
    assert rows["a"]["records"] == 98
    assert rows["a"]["date"] == "2026-12-30"
    assert rows["a"]["folder"].startswith(
        "$WORLDENERGYDATA_DATA_DIR/modules/a/loaded/runs/"
    )
    assert rows["a"]["change_vs_18dec_pct"] == -2.0
    assert rows["b"]["state"] == "raw only"
    assert rows["c"]["state"] == "sample" and rows["c"]["records"] == 3
    assert rows["d"]["state"] == "planned"
    assert rows["e"]["state"] == "loaded" and rows["e"]["records"] == 3
    assert state["counts"] == {"loaded": 2, "raw only": 1, "sample": 1, "planned": 1}


def test_failed_refresh_is_not_loaded(tmp_path, monkeypatch):
    module = _module()
    monkeypatch.setattr(module, "SOURCES", _specs()[:1])
    data, repo = _fixture(tmp_path)
    (data / "modules/a/loaded/manifest.json").write_text(
        json.dumps({"status": "failure"})
    )
    row = module.build(data, repo, "2026-12-30")["sources"][0]
    assert row["state"] == "raw only"


def test_main_writes_json_and_page_without_local_paths(tmp_path, monkeypatch):
    module = _module()
    monkeypatch.setattr(module, "SOURCES", _specs())
    data, repo = _fixture(tmp_path)
    out_json, out_md = tmp_path / "s.json", tmp_path / "s.md"
    assert (
        module.main(
            [
                "--data-dir",
                str(data),
                "--repo-root",
                str(repo),
                "--date",
                "2026-12-30",
                "--json-output",
                str(out_json),
                "--md-output",
                str(out_md),
            ]
        )
        == 0
    )
    text = out_json.read_text() + out_md.read_text()
    assert str(tmp_path) not in text
    assert json.loads(out_json.read_text())["counts"]["loaded"] == 2
    assert "| A | loaded | 98 | 2026-12-30 |" in out_md.read_text()


def test_refresh_with_only_empty_tables_is_not_loaded(tmp_path, monkeypatch):
    """Review round 3, point 4: a 0-row table is not the full table."""
    module = _module()
    monkeypatch.setattr(module, "SOURCES", _specs()[:1])
    data, repo = _fixture(tmp_path)
    pd.DataFrame({"x": pd.Series([], dtype="int64")}).to_parquet(
        next((data / "modules/a/loaded/runs").glob("*Z/t.parquet"))
    )
    row = module.build(data, repo, "2026-12-30")["sources"][0]
    assert row["state"] == "raw only"
    assert "change_vs_18dec_pct" not in row


def test_git_date_is_the_utc_date(tmp_path):
    """Review round 3, point 5: 23:52 at -06:00 on 30 Dec is 31 Dec in UTC."""
    module = _module()
    repo = _repo(tmp_path)
    (repo / "f.csv").write_text("h\n1\n")
    env = {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_AUTHOR_DATE": "2026-12-30T23:52:34-06:00",
        "GIT_COMMITTER_DATE": "2026-12-30T23:52:34-06:00",
        "PATH": __import__("os").environ["PATH"],
    }
    subprocess.run(["git", "-C", str(repo), "add", "f.csv"], check=True, env=env)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "commit.gpgsign=false", "commit", "-qm", "x"],
        check=True,
        env=env,
    )
    assert module.git_date(repo, ["f.csv"]) == "2026-12-31"
    assert module.git_date(repo, ["nosuch.csv"]) is None


@pytest.mark.parametrize(
    ("updated", "error"),
    [(24, "Partial metocean refresh failures: NCS"), (24, None), (48, "NCS failed")],
)
def test_retained_location_does_not_complete_a_refresh(tmp_path, updated, error):
    module = _module()
    spec = next(s for s in module.SOURCES if s["id"] == "metocean")
    folder = tmp_path / spec["loaded"]
    folder.mkdir(parents=True)
    for location in ("gom", "ncs"):
        pd.DataFrame({"wave": range(24)}).to_parquet(
            folder / f"open_meteo_{location}.parquet"
        )
    manifest = {
        "status": "success",
        "job_name": "metocean_refresh",
        "records_updated": updated,
        "last_success_ts": "2026-12-31T00:00:00Z",
        "error_msg": error,
    }
    _publish(folder, manifest)
    row = module.classify(spec, tmp_path, tmp_path)
    assert row["state"] != "loaded"
    assert "change_vs_18dec_pct" not in row


@pytest.mark.parametrize(
    "bad",
    [
        {"status": None},
        {"records_updated": True},
        {"records_updated": None},
        {"records_updated": float("nan")},
        {"records_updated": "1"},
        {"last_success_ts": None},
        {"last_success_ts": "not a timestamp"},
        {"last_success_ts": 1},
    ],
)
def test_incomplete_manifest_is_not_proof_of_a_load(tmp_path, bad):
    module = _module()
    folder = tmp_path / "modules/eia/loaded"
    folder.mkdir(parents=True)
    tables = {}
    for feed in ("petroleum", "gas_storage"):
        table = folder / f"eia_{feed}_weekly.parquet"
        pd.DataFrame({"v": [1]}).to_parquet(table)
        table.with_suffix(".jsonl").write_text('{"v": 1}\n')
        tables[table.name] = 1
    manifest = {
        "job_name": "eia_us_refresh",
        "status": "success",
        "records_updated": 0,
        "table_rows": tables,
        "error_msg": None,
        "last_success_ts": "2026-12-30T23:52:34-06:00",
    }
    _publish(folder, manifest)
    assert module.measure_loaded(folder)["date"] == "2026-12-31"
    for key, value in bad.items():
        manifest.pop(key)
        _publish(folder, manifest)
        assert module.measure_loaded(folder) is None
        manifest[key] = value
        _publish(folder, manifest)
        assert module.measure_loaded(folder) is None


def test_empty_table_alongside_a_valid_table_is_incomplete(tmp_path):
    module = _module()
    folder = tmp_path / "modules/bsee/loaded"
    folder.mkdir(parents=True)
    (folder / "one.csv").write_text("h\n1\n")
    (folder / "empty.csv").write_text("h\n")
    _publish(
        folder,
        {
            "job_name": "bsee_refresh",
            "status": "success",
            "records_updated": 1,
            "last_success_ts": "2026-12-31T00:00:00Z",
            "error_msg": None,
        },
    )
    assert module.measure_loaded(folder) is None


@pytest.mark.parametrize("value", ["", "   "])
@pytest.mark.parametrize("explicit", [True, False])
def test_blank_data_dir_never_publishes_cwd(tmp_path, monkeypatch, value, explicit):
    module = _module()
    monkeypatch.chdir(tmp_path)
    if value:
        (tmp_path / value).mkdir()
    monkeypatch.setenv("WORLDENERGYDATA_DATA_DIR", str(tmp_path) if explicit else value)
    args = ["--data-dir", value] if explicit else []
    with pytest.raises(SystemExit) as err:
        module.main([*args, "--json-output", "state.json", "--md-output", "state.md"])
    assert err.value.code == 2
    assert not (tmp_path / "state.json").exists()
    assert not (tmp_path / "state.md").exists()


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(True),
        np.ma.masked,
        np.nan,
        None,
        np.int32(1),
        np.timedelta64(1, "D"),
        np.datetime64("2026-12-30"),
        datetime(2026, 1, 1),
        timedelta(days=1),
        1j,
        "a\0b",
    ],
    ids=repr,
)
def test_audit_rejects_non_path_inputs(bad):
    module = _module()
    with pytest.raises(ValueError):
        module.measure_loaded(bad)
    with pytest.raises(ValueError):
        module.table_rows(bad)
    for args in (
        (bad, SCRIPT, SCRIPT),
        (module.SOURCES[0], bad, SCRIPT),
        (module.SOURCES[0], SCRIPT, bad),
    ):
        with pytest.raises(ValueError):
            module.classify(*args)
    with pytest.raises(SystemExit) as err:
        module.main(["--data-dir", bad])
    assert err.value.code == 2


@pytest.mark.parametrize("text", ["", "null", "[]", '{"status":"success"}'])
def test_invalid_manifest_is_not_loaded(tmp_path, text):
    folder = tmp_path / "modules/bsee/loaded"
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text(text)
    (folder / "sample.csv").write_text("h\n1\n")
    assert _module().measure_loaded(folder) is None


def test_raw_download_alone_cannot_replace_normalized_table(tmp_path):
    folder = tmp_path / "modules/bsee/loaded"
    (folder / "raw").mkdir(parents=True)
    pd.DataFrame({"x": [1]}).to_parquet(folder / "raw" / "download.parquet")
    _publish(
        folder,
        {
            "job_name": "bsee_refresh",
            "status": "success",
            "records_updated": 1,
            "last_success_ts": "2026-12-31T00:00:00Z",
            "error_msg": None,
        },
    )
    assert _module().measure_loaded(folder) is None


def test_source_names_match_inventory_scope():
    names = {spec["id"]: spec["name"] for spec in _module().SOURCES}
    assert (
        names["bsee"]
        == "BSEE platform and deepwater structures, pipeline permits and locations, qualified fields"
    )
    assert names["oil_price"] == "Oil prices (monthly and annual)"
    assert names["marine_safety"] == "Ship accidents (marine incident snapshot)"
    assert names["metocean"] == "Open-Meteo forecasts (NDBC percentile sample)"
    assert names["cost"] == "Cost component series"


def test_both_pages_disclose_unverified_snapshot(tmp_path, monkeypatch):
    from scripts.audit import render_freshness_register as register

    module = _module()
    monkeypatch.setattr(module, "SOURCES", _specs())
    state = module.build(*_fixture(tmp_path), "2026-12-30")
    state["measurement_note"] = "External measurements remain unverified."
    assert state["measurement_note"] in module.render(state)
    assert state["measurement_note"] in register.render_state(state)


def test_only_hse_counts_both_current_bsee_groups(tmp_path):
    module = _module()
    spec = next(s for s in module.SOURCES if s["id"] == "hse")
    folder = tmp_path / spec["loaded"]
    raw = folder / "raw/bsee"
    raw.mkdir(parents=True)
    manifest = {
        "status": "success",
        "records_updated": 2,
        "start_time": "2026-12-30T23:59:00Z",
        "last_success_ts": "2026-12-31T00:00:00Z",
        "error_msg": None,
    }
    import zipfile

    for group in ("IncInvRawData", "INCSRawData"):
        table = raw / group / "data.txt"
        table.parent.mkdir()
        table.write_text("h\n1\n")
        stamp = datetime.fromisoformat("2026-12-30T23:59:30+00:00").timestamp()
        os.utime(table, (stamp, stamp))
        archive = raw / f"{group}.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("data.txt", table.read_bytes())
        os.utime(archive, (stamp, stamp))
    _publish(folder, dict(manifest, job_name="ukcs_refresh"))
    assert module.measure_loaded(folder) is None
    snapshot = _publish(folder, dict(manifest, job_name="hse_refresh"))
    assert module.measure_loaded(folder)["records"] == 2
    # A failed download may leave yesterday's files and a matching total.
    os.utime(snapshot / table.relative_to(folder), (0, 0))
    assert module.classify(spec, tmp_path, tmp_path)["state"] != "loaded"


@pytest.mark.parametrize("group", ["IncInvRawData", "INCSRawData", "incidents"])
def test_partial_hse_with_matching_manifest_is_not_loaded(tmp_path, group):
    module = _module()
    spec = next(s for s in module.SOURCES if s["id"] == "hse")
    folder = tmp_path / spec["loaded"]
    raw = folder / "raw/bsee" / group
    raw.mkdir(parents=True)
    table = raw / "data.txt"
    table.write_text("h\n1\n2\n")
    stamp = datetime.fromisoformat("2026-12-30T23:59:30+00:00").timestamp()
    os.utime(table, (stamp, stamp))
    manifest = {
        "job_name": "hse_refresh",
        "status": "success",
        "records_updated": 2,
        "start_time": "2026-12-30T23:59:00Z",
        "last_success_ts": "2026-12-31T00:00:00Z",
    }
    _publish(folder, manifest)
    assert module.classify(spec, tmp_path, tmp_path)["state"] != "loaded"


@pytest.mark.parametrize("source", ["oil_price", "marine_safety", "uswtdb"])
@pytest.mark.parametrize(
    ("content", "count"), [("\n", 0), ("  , \n", 0), ('"a\nb",\n', 1)]
)
def test_repository_counts_logical_nonblank_records(tmp_path, source, content, count):
    import zipfile

    module = _module()
    spec = next(s for s in module.SOURCES if s["id"] == source)
    path = tmp_path / spec["repo"][0]
    path.parent.mkdir(parents=True)
    # The second column may be missing in every row.
    text = "value,optional\n" + content
    if path.suffix == ".zip":
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("wind.csv", text)
    else:
        path.write_text(text)
    row = module.classify(spec, tmp_path, tmp_path)
    assert row["records"] == count
    assert row["state"] == ("loaded" if count else "planned")


def test_header_only_repository_tables_are_not_loaded(tmp_path):
    """r4-1: a full repository table must hold at least one row to be loaded."""
    import zipfile

    module = _module()
    repo = tmp_path / "repo"
    (repo / "t").mkdir(parents=True)
    (repo / "t" / "oil.csv").write_text("month,price\n")
    with zipfile.ZipFile(repo / "t" / "wind.zip", "w") as archive:
        archive.writestr("wind.csv", "id,lat\n")
    data = tmp_path / "data"
    data.mkdir()
    for name in ("oil.csv", "wind.zip"):
        spec = {"id": name, "name": name, "repo": [f"t/{name}"], "repo_full": True}
        row = module.classify(spec, data, repo)
        assert row["state"] == "planned" and row["records"] == 0
    (repo / "t" / "oil.csv").write_text("month,price\n2026-01,70\n")
    spec = {"id": "oil", "name": "oil", "repo": ["t/oil.csv"], "repo_full": True}
    row = module.classify(spec, data, repo)
    assert row["state"] == "loaded" and row["records"] == 1


def test_marine_label_does_not_name_one_publisher():
    """r4-4: the snapshot builder accepts MAIB and TSB records, so no single source is named."""
    spec = {s["id"]: s for s in _module().SOURCES}["marine_safety"]
    assert "MAIB" not in spec["name"] and "TSB" not in spec["name"]


def _publish(folder, manifest):
    from worldenergydata.scheduler.output import snapshot_outputs

    snapshot = snapshot_outputs(folder)
    for directory in (snapshot, folder):
        (directory / "manifest.json").write_text(json.dumps(manifest))
    return snapshot


@pytest.mark.parametrize("job", [None, "sodir_refresh"])
def test_hse_refuses_a_missing_or_foreign_job(tmp_path, job):
    module = _module()
    spec = next(s for s in module.SOURCES if s["id"] == "hse")
    folder = tmp_path / spec["loaded"]
    folder.mkdir(parents=True)
    for name in ("blocks", "wellbores", "fields"):
        pd.DataFrame({"value": range(4)}).to_parquet(folder / f"sodir_{name}.parquet")
    manifest = {
        "status": "success",
        "records_updated": 12,
        "last_success_ts": "2026-12-31T00:00:00Z",
        "row_limit_applied": False,
    }
    if job:
        manifest["job_name"] = job
    _publish(folder, manifest)
    assert module.classify(spec, tmp_path, tmp_path)["state"] != "loaded"


@pytest.mark.parametrize(
    "defect", ["crc", "missing_member", "changed_member", "intact"]
)
def test_hse_audit_requires_complete_archives(tmp_path, defect):
    import io
    import zipfile
    from unittest.mock import patch

    import httpx

    from worldenergydata.scheduler.jobs.base import write_success_manifest
    from worldenergydata.scheduler.jobs.hse_refresh import HseRefreshJob
    from worldenergydata.scheduler.output import snapshot_outputs

    module = _module()
    spec = next(s for s in module.SOURCES if s["id"] == "hse")
    folder = tmp_path / spec["loaded"]
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("group/one.txt", "h\n1\n")
        archive.writestr("group/two.txt", "h\n2\n")
    good = stream.getvalue()
    second = good.replace(b"h\n2\n", b"h\n3\n") if defect == "crc" else good
    replies = [
        httpx.Response(
            200, content=data, request=httpx.Request("GET", "https://example.invalid")
        )
        for data in (good, second)
    ]
    with patch.object(httpx.Client, "get", side_effect=replies):
        result = HseRefreshJob().run({"output_dir": folder})
    assert result.status == "success"
    member = folder / "raw/bsee/INCSRawData/two.txt"
    if defect == "missing_member":
        member.rename(folder / "omitted.bin")
        result.records_updated -= 1
    elif defect == "changed_member":
        stamp = member.stat().st_mtime_ns
        member.write_bytes(b"h\n3\n")
        os.utime(member, ns=(stamp, stamp))
    for directory in (folder, snapshot_outputs(folder)):
        write_success_manifest("hse_refresh", directory, result, "weekly")
    row = module.classify(spec, tmp_path, tmp_path)
    if defect == "intact":
        assert row["state"] == "loaded" and row["tables"] == row["records"] == 4
    else:
        assert row["state"] != "loaded"


def test_sodir_trial_is_not_a_full_reload(tmp_path):
    from unittest.mock import patch

    from worldenergydata.scheduler.jobs.base import write_success_manifest
    from worldenergydata.scheduler.jobs.sodir_refresh import SodirRefreshJob
    from worldenergydata.scheduler.output import snapshot_outputs

    module = _module()
    spec = next(s for s in module.SOURCES if s["id"] == "sodir")
    folder = tmp_path / spec["loaded"]
    with patch("worldenergydata.scheduler.jobs.sodir_refresh.SodirAPIClient") as client:
        client.return_value.get.return_value = {"data": [{"v": i} for i in range(4)]}
        for options, expected in [({"max_records": np.int32(1)}, 3), ({}, 12)]:
            result = SodirRefreshJob().run({"output_dir": folder, **options})
            assert result.status == "success" and result.records_updated == expected
            for directory in (folder, snapshot_outputs(folder)):
                write_success_manifest("sodir_refresh", directory, result, "daily")
            row = module.classify(spec, tmp_path, tmp_path)
            assert (row["state"] == "loaded") == (expected == 12)
            assert json.loads((folder / "manifest.json").read_text())[
                "row_limit_applied"
            ] is bool(options)


def test_same_count_rerun_uses_only_matching_completed_snapshot(tmp_path):
    module = _module()
    spec = next(s for s in module.SOURCES if s["id"] == "sodir")
    folder = tmp_path / spec["loaded"]
    folder.mkdir(parents=True)
    paths = [
        folder / f"sodir_{name}.parquet" for name in ("blocks", "wellbores", "fields")
    ]
    for path in paths:
        pd.DataFrame({"v": range(4), "optional": [None] * 4}).to_parquet(path)
    manifest = {
        "job_name": "sodir_refresh",
        "status": "success",
        "records_updated": 12,
        "last_success_ts": "2026-12-31T00:00:00Z",
        "row_limit_applied": False,
    }
    snapshot = _publish(folder, manifest)
    expected_bytes = sum(p.stat().st_size for p in paths)
    for path in paths[:2]:
        pd.DataFrame({"v": ["changed"] * 4}).to_parquet(path)
    row = module.classify(spec, tmp_path, tmp_path)
    assert row["bytes"] == expected_bytes
    assert row["folder"].endswith("/runs/" + snapshot.name)
    (snapshot / "manifest.json").write_text("{}")
    assert module.classify(spec, tmp_path, tmp_path)["state"] != "loaded"


def test_sodir_rejects_invalid_trial_inputs(tmp_path):
    from unittest.mock import patch

    from worldenergydata.scheduler.jobs.sodir_refresh import SodirRefreshJob

    job = SodirRefreshJob()
    with patch("worldenergydata.scheduler.jobs.sodir_refresh.SodirAPIClient") as client:
        for bad in [
            True,
            np.bool_(True),
            np.ma.masked,
            np.nan,
            None,
            1j,
            np.timedelta64(1, "s"),
            np.datetime64("2026-12-31"),
            datetime(2026, 1, 1),
            timedelta(days=1),
            "1.5",
            "a\0b",
        ]:
            result = job.run({"output_dir": tmp_path, "max_records": bad})
            assert result.status == "failure" and not result.retryable
        client.assert_not_called()


def test_sodir_legacy_success_lacks_evidence_of_unrestricted_run(tmp_path):
    module = _module()
    folder = tmp_path / "modules/sodir/loaded"
    folder.mkdir(parents=True)
    (folder / "table.csv").write_text("h\n1\n")
    manifest = {
        "job_name": "sodir_refresh",
        "status": "success",
        "records_updated": 1,
        "last_success_ts": "2026-12-31T00:00:00Z",
    }
    _publish(folder, manifest)
    assert module.measure_loaded(folder) is None
    for invalid in (None, 0, "false", True):
        _publish(folder, dict(manifest, row_limit_applied=invalid))
        assert module.measure_loaded(folder) is None


def test_manifest_inputs_refuse_odd_values(tmp_path):
    from worldenergydata.scheduler.jobs.base import JobResult, write_success_manifest

    now = datetime.now()
    job = "sodir_refresh"
    result = JobResult(job, now, now, "success", 1, None)
    for bad in [
        True,
        np.bool_(True),
        np.ma.masked,
        np.nan,
        None,
        np.int32(1),
        np.timedelta64(1, "s"),
        np.datetime64("2026-12-31"),
        now,
        timedelta(days=1),
        1j,
        "bad\0input",
        "  ",
    ]:
        for index in range(4):
            args = [job, tmp_path, result, "daily"]
            args[index] = bad
            with pytest.raises(ValueError):
                write_success_manifest(*args)
    with pytest.raises(ValueError):
        write_success_manifest("hse_refresh", tmp_path, result, "daily")
    assert not (tmp_path / "manifest.json").exists()


def _run_refresh(job, folder, **options):
    from worldenergydata.scheduler.jobs.base import write_success_manifest
    from worldenergydata.scheduler.output import snapshot_outputs

    result = job.run({"output_dir": folder, **options})
    if result.status == "success":
        for directory in (snapshot_outputs(folder), folder):
            write_success_manifest(job.name, directory, result, "monthly")
    return result


@pytest.mark.parametrize("case", ["trial", "cached", "two-years", "prior-trial"])
def test_ukcs_only_counts_complete_years(tmp_path, monkeypatch, case):
    from unittest.mock import Mock

    from worldenergydata.scheduler.jobs.ukcs_refresh import UkcsRefreshJob
    from worldenergydata.ukcs.production import nsta_client

    folder = tmp_path / "modules/ukcs/loaded"
    job = UkcsRefreshJob()
    module = _module()

    def get(url, params, timeout):
        year = params["where"].split("'")[1]
        start = params["resultOffset"]
        stop = min(4, start + min(2, params["resultRecordCount"]))
        rows = [
            {
                "attributes": {
                    "FIELDNAME": "A",
                    "PERIODYR": year,
                    "PERIODMNTH": m + 1,
                    "OILPRODMAS": None,
                }
            }
            for m in range(start, stop)
        ]
        response = Mock()
        response.json.return_value = {
            "features": rows,
            "exceededTransferLimit": stop < 4,
        }
        return response

    monkeypatch.setattr(nsta_client.requests, "get", get)
    options = {} if case == "two-years" else {"max_records": np.int32(1)}
    first = _run_refresh(job, folder, year=np.int32(2025), **options)
    assert first.status == "success" and first.records_updated == (1 if options else 4)
    if case == "trial":
        assert module.measure_loaded(folder) is None
        return
    if case == "cached":
        # Simulate an unmarked one-row cache from an older scheduler.
        old = folder / "raw/nsta_production_2025_monthly.csv"
        old.write_text("FIELDNAME,PERIODYR,PERIODMNTH\nA,2025,1\n")
    year = 2025 if case == "cached" else 2026
    second = _run_refresh(job, folder, year=year)
    assert second.status == "success" and second.records_updated == 4
    loaded = module.measure_loaded(folder)
    assert loaded["records"] == (8 if case == "two-years" else 4)
    assert loaded["tables"] == (2 if case == "two-years" else 1)
    manifest = json.loads((folder / "manifest.json").read_text())
    assert manifest["row_limit_applied"] is False
    assert manifest["table_rows"][f"ukcs_production_{year}_monthly.parquet"] == 4
    if case == "two-years":
        previous = (
            folder
            / "runs"
            / loaded["snapshot"]
            / "ukcs_production_2025_monthly.parquet"
        )
        pd.read_parquet(previous).head(1).to_parquet(previous)
        assert module.measure_loaded(folder) is None


def test_ukcs_refuses_invalid_config_before_download(tmp_path):
    from unittest.mock import patch

    from worldenergydata.scheduler.jobs.ukcs_refresh import UkcsRefreshJob

    with patch("worldenergydata.scheduler.jobs.ukcs_refresh.NSTAClient") as client:
        for bad in [
            True,
            np.bool_(True),
            np.ma.masked,
            np.nan,
            None,
            1j,
            np.timedelta64(1, "s"),
            np.datetime64("2026-12-31"),
            datetime(2026, 1, 1),
            timedelta(days=1),
            "bad\0input",
            "  ",
        ]:
            for field in (
                "year",
                "max_records",
                "dataset",
                "download_url",
                "base_url",
                "output_dir",
            ):
                result = UkcsRefreshJob().run({"output_dir": tmp_path, field: bad})
                assert result.status == "failure" and not result.retryable
        client.assert_not_called()


def test_bsee_requires_the_five_catalog_datasets(tmp_path, monkeypatch):
    import yaml

    from worldenergydata.scheduler.jobs.bsee_refresh import (
        BSEE_DATASETS,
        BseeRefreshJob,
    )

    folder = tmp_path / "modules/bsee/loaded"
    job = BseeRefreshJob()
    module = _module()

    def write(scraper, name, info, output_dir):
        pd.DataFrame({"v": range(4)}).to_parquet(output_dir / info["output_file"])
        return 4

    monkeypatch.setattr(job, "_process_dataset", write)
    catalog = tmp_path / "catalog.yml"
    catalog.write_text(
        yaml.safe_dump({"scheduler_datasets": {"platform": BSEE_DATASETS["platform"]}})
    )
    assert _run_refresh(job, folder, catalog_path=catalog).records_updated == 4
    assert module.measure_loaded(folder) is None
    assert _run_refresh(job, folder).records_updated == 20
    assert module.measure_loaded(folder)["records"] == 20
    # The right filenames with the wrong dataset must not qualify either.
    wrong = dict(BSEE_DATASETS)
    wrong["deepqual"] = dict(wrong["deepqual"], url_key="platform")
    catalog.write_text(yaml.safe_dump({"scheduler_datasets": wrong}))
    _run_refresh(job, folder, catalog_path=catalog)
    assert module.measure_loaded(folder) is None


@pytest.mark.parametrize(
    "case", ["missing-gas", "cumulative", "unchanged", "conversion"]
)
def test_eia_current_conversions_and_retained_rows(tmp_path, monkeypatch, case):
    from unittest.mock import Mock

    from worldenergydata.eia import ingestion
    from worldenergydata.scheduler.jobs import eia_us_refresh as eia

    folder = tmp_path / "modules/eia/loaded"
    job = eia.EiaUsRefreshJob()
    module = _module()
    client = Mock()
    monkeypatch.setattr(ingestion, "EIAFeedClient", lambda **kw: client)
    rows = [{"period": "2026-01-02", "value": 1, "optional": None}]
    client.fetch_petroleum_weekly.return_value = rows
    client.fetch_gas_storage_weekly.return_value = [] if case == "missing-gas" else rows
    first = _run_refresh(job, folder, api_key="fixture")
    assert first.status == "success"
    if case == "missing-gas":
        assert module.measure_loaded(folder) is None
        return
    assert module.measure_loaded(folder)["records"] == 2
    rows.append({"period": "2026-01-09", "value": 2, "optional": None})
    if case == "conversion":
        monkeypatch.setattr(
            eia, "write_parquet", Mock(side_effect=OSError("disk full"))
        )
        assert _run_refresh(job, folder, api_key="fixture").status == "failure"
        assert module.measure_loaded(folder)["records"] == 2
        return
    assert _run_refresh(job, folder, api_key="fixture").records_updated == 2
    if case == "unchanged":
        assert _run_refresh(job, folder, api_key="fixture").records_updated == 0
    loaded = module.measure_loaded(folder)
    assert loaded["records"] == 4 and loaded["tables"] == 2
    manifest = json.loads((folder / "manifest.json").read_text())
    assert manifest["table_rows"] == {
        "eia_petroleum_weekly.parquet": 2,
        "eia_gas_storage_weekly.parquet": 2,
    }
    # Preserve the sum, but change both individual counts.
    manifest["table_rows"].update(
        {"eia_petroleum_weekly.parquet": 3, "eia_gas_storage_weekly.parquet": 1}
    )
    _publish(folder, manifest)
    assert module.measure_loaded(folder) is None


@pytest.mark.parametrize("source", ["sodir", "metocean"])
def test_one_named_table_is_not_full_coverage(tmp_path, source):
    folder = tmp_path / "modules" / source / "loaded"
    folder.mkdir(parents=True)
    name = "sodir_blocks" if source == "sodir" else "open_meteo_gom"
    pd.DataFrame({"v": [1]}).to_parquet(folder / f"{name}.parquet")
    _publish(
        folder,
        {
            "job_name": f"{source}_refresh",
            "status": "success",
            "records_updated": 1,
            "last_success_ts": "2026-12-31T00:00:00Z",
            "row_limit_applied": False,
        },
    )
    assert _module().measure_loaded(folder) is None


def test_table_receipt_counts_are_validated_before_publication(tmp_path):
    from worldenergydata.scheduler.jobs.base import JobResult, write_success_manifest

    now = datetime.now()
    job = "eia_us_refresh"
    result = JobResult(job, now, now, "success", 0, None)
    for bad in [
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        None,
        1j,
        np.timedelta64(1, "s"),
        np.datetime64("2026-12-31"),
        now,
        timedelta(days=1),
        "one",
        0,
        -1,
    ]:
        result.table_rows = {"weekly.parquet": bad}
        with pytest.raises(ValueError):
            write_success_manifest(job, tmp_path, result, "weekly")
    result.table_rows = {"weekly.parquet": np.int32(1)}
    write_success_manifest(job, tmp_path, result, "weekly")
    assert json.loads((tmp_path / "manifest.json").read_text())["table_rows"] == {
        "weekly.parquet": 1
    }


def test_adapter_inputs_refuse_non_path_scalars(tmp_path):
    from worldenergydata.scheduler.jobs.bsee_refresh import BseeRefreshJob
    from worldenergydata.scheduler.jobs.eia_us_refresh import EiaUsRefreshJob
    from worldenergydata.scheduler.jobs.ukcs_refresh import UkcsRefreshJob

    eia = EiaUsRefreshJob()
    for bad in [
        True,
        np.bool_(True),
        np.ma.masked,
        np.nan,
        None,
        1j,
        np.timedelta64(1, "s"),
        np.datetime64("2026-12-31"),
        datetime.now(),
        timedelta(days=1),
        np.int32(1),
        "bad\0path",
    ]:
        for job in (BseeRefreshJob(), eia, UkcsRefreshJob()):
            with pytest.raises(ValueError):
                job.run(bad)
        with pytest.raises(ValueError):
            BseeRefreshJob().run({"output_dir": tmp_path, "catalog_path": bad})
        with pytest.raises(ValueError):
            eia._write_parquet_snapshots(bad)
        with pytest.raises(ValueError):
            eia.run({"output_dir": bad})
        if bad is not None:
            with pytest.raises(ValueError):
                eia.run({"api_key": bad, "output_dir": tmp_path})


@pytest.mark.parametrize("case", ["mixed", "empty"])
def test_ukcs_rejects_wrong_year_without_replacing_snapshot(
    tmp_path, monkeypatch, case
):
    from unittest.mock import Mock

    from worldenergydata.scheduler.jobs.ukcs_refresh import UkcsRefreshJob
    from worldenergydata.ukcs.production import nsta_client

    job = UkcsRefreshJob()
    folder = tmp_path / "modules/ukcs/loaded"
    header = b"FieldName,Year,Month\n"
    old = b"A,2025,1\nA,2025,2\n"
    new = b"A,2026,1\nA,2026,2\n"
    response = Mock(content=header + old)
    monkeypatch.setattr(nsta_client.requests, "get", Mock(return_value=response))
    options = {"download_url": "https://example.test/data.csv"}
    first = _run_refresh(job, folder, year=np.int32(2025), **options)
    assert first.status == "success"
    audit = _module()
    previous = audit.measure_loaded(folder)
    assert previous["records"] == 2
    response.content = header + (old + new if case == "mixed" else b"")
    result = _run_refresh(job, folder, year=2026, **options)
    assert result.status == "failure"
    assert "2026" in result.error_msg
    assert audit.measure_loaded(folder) == previous
    assert not (folder / "ukcs_production_2026_monthly.parquet").exists()


@pytest.mark.parametrize("damage", ["lost", "short", "replaced"])
def test_eia_history_loss_blocks_publication(tmp_path, monkeypatch, damage):
    from unittest.mock import Mock

    from worldenergydata.eia import ingestion
    from worldenergydata.scheduler.jobs.eia_us_refresh import EiaUsRefreshJob

    job = EiaUsRefreshJob()
    folder = tmp_path / "modules/eia/loaded"
    rows = []
    client = Mock()
    monkeypatch.setattr(ingestion, "EIAFeedClient", lambda **kw: client)
    client.fetch_petroleum_weekly.return_value = rows
    client.fetch_gas_storage_weekly.return_value = rows
    audit = _module()
    for day in ("02", "09"):
        rows.append({"period": f"2026-01-{day}", "value": 1})
        assert _run_refresh(job, folder, api_key="fixture").status == "success"
        assert audit.measure_loaded(folder)["records"] == 2 * len(rows)
    previous = audit.measure_loaded(folder)
    gas = folder / "eia_gas_storage_weekly.jsonl"
    original = gas.read_bytes()
    if damage == "lost":
        gas.rename(folder / "displaced")
    elif damage == "short":
        gas.write_bytes(original.splitlines(keepends=True)[1])
    else:
        gas.write_bytes(original.replace(b"01-02", b"01-01"))
    rows.append({"period": "2026-01-16", "value": 1})
    result = _run_refresh(job, folder, api_key="fixture")
    assert result.status == "failure"
    assert gas.name in result.error_msg
    assert audit.measure_loaded(folder) == previous
    gas.write_bytes(original)
    assert _run_refresh(job, folder, api_key="fixture").status == "success"
    assert audit.measure_loaded(folder)["records"] == 6


@pytest.mark.parametrize("case", ["duplicate", "stale"])
def test_metocean_requires_current_locations(tmp_path, monkeypatch, case):
    from unittest.mock import Mock

    from worldenergydata.scheduler.jobs.metocean_refresh import MetoceanRefreshJob

    folder = tmp_path / "modules/metocean/loaded"
    job = MetoceanRefreshJob()
    fetch = Mock(return_value=[{"wave": None}] * 24)
    monkeypatch.setattr(job, "_fetch_location", fetch)
    locations = [
        {"name": "GOM", "lat": np.int32(28), "lon": -88.5},
        {"name": "NCS", "lat": 60.0, "lon": 2.0},
    ]
    result = _run_refresh(job, folder, locations=locations, forecast_days=np.int32(1))
    assert result.status == "success"
    audit = _module()
    previous = audit.measure_loaded(folder)
    assert previous["records"] == 48
    if case == "duplicate":
        locations[1]["name"] = "gom"
        result = _run_refresh(job, folder, locations=locations)
        assert result.status == "failure"
        assert fetch.call_count == 2
        assert audit.measure_loaded(folder) == previous
    else:
        manifest = json.loads((folder / "manifest.json").read_text())
        manifest["table_rows"] = {"open_meteo_gom.parquet": 48}
        _publish(folder, manifest)
        assert audit.measure_loaded(folder) is None


@pytest.mark.parametrize(
    "field", ["name", "lat", "lon", "forecast_days", "output_dir", "locations"]
)
def test_metocean_invalid_inputs(tmp_path, monkeypatch, field):
    from unittest.mock import Mock

    from worldenergydata.scheduler.jobs.metocean_refresh import MetoceanRefreshJob

    job = MetoceanRefreshJob()
    fetch = Mock(return_value=[])
    monkeypatch.setattr(job, "_fetch_location", fetch)
    for bad in (
        True,
        np.bool_(True),
        np.ma.masked,
        np.nan,
        None,
        1j,
        np.timedelta64(1, "s"),
        np.datetime64("2026-12-31"),
        datetime.now(),
        timedelta(days=1),
        "bad\0input",
        "  ",
    ):
        location = {"name": "GOM", "lat": 28.5, "lon": -88.5}
        config = {"output_dir": tmp_path, "locations": [location]}
        (location if field in location else config)[field] = bad
        with pytest.raises(ValueError):
            job.run(config)
    fetch.assert_not_called()


@pytest.mark.parametrize("broken", ["zip", "parquet", "csv"])
def test_damaged_table_does_not_stop_inventory(tmp_path, monkeypatch, broken):
    module = _module()
    specs = _specs()
    data, repo = _fixture(tmp_path)
    if broken == "parquet":
        folder = data / specs[0]["loaded"]
        snapshot = folder / "runs" / module.measure_loaded(folder)["snapshot"]
        (snapshot / "t.parquet").write_bytes(b"")
        assert module.measure_loaded(folder) is None
        source = "a"
    else:
        path = f"data/bad.{broken}"
        (repo / path).write_bytes(
            b"PK" if broken == "zip" else b'header\n"unterminated'
        )
        specs.insert(0, {"id": "bad", "name": "Bad", "repo": [path], "repo_full": True})
        source = "bad"
    monkeypatch.setattr(module, "SOURCES", specs)
    report = module.build(data, repo, "2027-01-01")
    states = {row["id"]: row["state"] for row in report["sources"]}
    assert states[source] != "loaded"
    assert states["e"] == "loaded"


def test_ukcs_old_mixed_table_is_not_a_complete_year(tmp_path):
    folder = tmp_path / "modules/ukcs/loaded"
    folder.mkdir(parents=True)
    name = "ukcs_production_2025_monthly.parquet"
    frame = pd.DataFrame({"year": [2025, 2026]})
    frame.attrs["unrestricted_table"] = {name: 2}
    frame.to_parquet(folder / name)
    _publish(
        folder,
        {
            "job_name": "ukcs_refresh",
            "status": "success",
            "records_updated": 2,
            "table_rows": {name: 2},
            "last_success_ts": "2026-12-31T00:00:00Z",
            "row_limit_applied": False,
        },
    )
    assert _module().measure_loaded(folder) is None
