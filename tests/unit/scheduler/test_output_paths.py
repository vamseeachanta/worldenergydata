"""Output routing examples for issue #271; all payloads are synthetic.

Expected paths are hand concatenations of the configured root and source name.
No engineering coefficients or acceptance limits are used in these tests.
"""

import json
import os
import socket
import stat
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest
import yaml

from worldenergydata.scheduler.jobs.base import AbstractJob, JobResult
from worldenergydata.scheduler.scheduler import DataScheduler


class WritingJob(AbstractJob):
    name = "example_refresh"
    default_output_dir = Path("data/modules/example")

    def run(self, config):
        output_dir = Path(config["output_dir"])
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "observations.csv").write_text(
            "value\nfirst\n", encoding="utf-8", newline="\n"
        )
        now = datetime.now()
        return JobResult(self.name, now, now, "success", 1, None)


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.delenv("WORLDENERGYDATA_DATA_DIR", raising=False)
    monkeypatch.delenv("WED_DATA_ROOT", raising=False)
    return tmp_path


def make_scheduler(root, job, **settings):
    config_path = root / "config" / "scheduler" / "scheduler_config.yml"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        yaml.safe_dump(
            {
                "jobs": [{"name": job.name, **settings}],
                "monitoring": {
                    "log_dir": str(root / "logs"),
                    "status_file": str(root / "status.json"),
                    "retry_max": 1,
                },
            }
        ),
        encoding="utf-8",
        newline="\n",
    )
    scheduler = DataScheduler(str(config_path))
    scheduler.register_job(job)
    return scheduler


@pytest.mark.parametrize(
    "name,source",
    [
        ("bsee_refresh", "bsee"),
        ("hse_refresh", "hse"),
        ("sodir_refresh", "sodir"),
        ("eia_us_refresh", "eia"),
        ("metocean_refresh", "metocean"),
        ("brazil_anp_refresh", "brazil_anp"),
        ("ukcs_refresh", "ukcs"),
        ("lng_terminals_refresh", "lng_terminals"),
        ("spain_cores_refresh", "spain_cores"),
    ],
)
def test_default_convention_for_every_registered_adapter(root, name, source):
    """Hand calculation: repository root / data / modules / source."""
    from worldenergydata.scheduler.cli import ALL_JOBS

    job = next(job for job in ALL_JOBS if job.name == name)
    assert job.resolve_output_dir({"_scheduler_repo_root": root}) == (
        root / "data" / "modules" / source
    )


@pytest.mark.parametrize("setting", [None, "data/modules/example", "custom/results"])
def test_payload_and_manifest_share_root_from_another_working_directory(
    root, monkeypatch, setting
):
    """Default and relative paths are joined to the config's repository root."""
    job = WritingJob()
    settings = {} if setting is None else {"output_dir": setting}
    scheduler = make_scheduler(root, job, **settings)
    elsewhere = root / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    assert scheduler.run_once(job.name).status == "success"
    expected = root / (setting or "data/modules/example")
    assert (expected / "observations.csv").read_text(
        encoding="utf-8"
    ) == "value\nfirst\n"
    assert (
        json.loads((expected / "manifest.json").read_text(encoding="utf-8"))["status"]
        == "success"
    )
    assert not (elsewhere / "data").exists()
    assert "_scheduler_repo_root" not in scheduler._config.jobs[0]


@pytest.mark.parametrize("variable", ["WORLDENERGYDATA_DATA_DIR", "WED_DATA_ROOT"])
@pytest.mark.parametrize("setting", [None, "data/modules/example"])
def test_data_root_override_applies_to_defaults_and_checked_in_paths(
    root, monkeypatch, variable, setting
):
    """Hand calculation: external data root / modules / example."""
    external = root / "external-volume" / "data"
    monkeypatch.setenv(variable, str(external))
    settings = {} if setting is None else {"output_dir": setting}
    scheduler = make_scheduler(root, WritingJob(), **settings)
    assert scheduler.run_once("example_refresh").status == "success"
    assert (external / "modules" / "example" / "observations.csv").exists()
    assert not (root / "data").exists()


def test_absolute_override_wins_over_data_root(root, monkeypatch):
    external = root / "external-volume" / "chosen"
    monkeypatch.setenv("WORLDENERGYDATA_DATA_DIR", str(root / "unused"))
    scheduler = make_scheduler(root, WritingJob(), output_dir=str(external))
    scheduler.run_once("example_refresh")
    assert (external / "observations.csv").exists()
    assert not (root / "unused").exists()


@pytest.mark.parametrize("linked", [".", "runs"])
def test_registered_ukcs_preserves_cache_on_linked_destination(root, linked):
    from tests.unit.scheduler.test_ukcs_adapter import (
        _raw_ukcs_df,
        _two_row_raw_ukcs_df,
    )
    from worldenergydata.scheduler.cli import ALL_JOBS, DEFAULT_CONFIG
    from worldenergydata.scheduler.config import load_config

    job = next(job for job in ALL_JOBS if job.name == "ukcs_refresh")
    config = load_config(str(Path(__file__).resolve().parents[3] / DEFAULT_CONFIG))
    relative = config.get_job_config(job.name)["output_dir"]
    assert relative == "data/modules/ukcs"
    scheduler = make_scheduler(root, job, enabled=True, year=2026, output_dir=relative)
    output = root / relative
    with patch("worldenergydata.scheduler.jobs.ukcs_refresh.NSTAClient") as client:
        download = client.return_value.download
        download.return_value = _raw_ukcs_df()
        first = scheduler.run_once(job.name)
        assert first.status == "success", first.error_msg
        raw = output / "raw/nsta_production_2026_monthly.parquet"
        normalized = output / "ukcs_production_2026_monthly.parquet"
        metadata = output / "_metadata.json"
        previous = json.loads(metadata.read_bytes())
        assert previous["record_count"] == 1
        assert previous["file_count"] == 2  # raw + normalized
        size = raw.stat().st_size + normalized.stat().st_size
        assert previous["total_size_bytes"] == size
        files = (raw, normalized, metadata, output / "manifest.json")
        before = {path: path.read_bytes() for path in files}

        destination = output / linked
        cache = destination.rename(root / "existing")
        try:
            destination.symlink_to(cache, target_is_directory=True)
        except OSError as exc:
            pytest.skip(f"Cannot create test symlink: {exc}")

        download.reset_mock()
        download.return_value = _two_row_raw_ukcs_df()
        result = scheduler.run_once(job.name)
        assert result.status == "failure" and not result.retryable
        for path, payload in before.items():
            assert path.read_bytes() == payload, path.name
        assert result.records_updated == 0
        download.assert_not_called()


@pytest.mark.parametrize("value", [None, "", "   ", False, 12, []])
def test_invalid_output_dir_rejected_before_execution(root, value):
    with pytest.raises(ValueError, match="output_dir"):
        make_scheduler(root, WritingJob(), output_dir=value)


def test_success_preserves_timestamped_payloads_without_recursive_archives(root):
    """Two runs retain independent copies; the first payload cannot change."""
    scheduler = make_scheduler(root, WritingJob())
    scheduler.run_once("example_refresh")
    output_dir = root / "data" / "modules" / "example"
    first = next((output_dir / "runs").iterdir())
    assert first.name.endswith("Z")
    assert (first / "observations.csv").read_text(encoding="utf-8") == "value\nfirst\n"
    (output_dir / "observations.csv").write_text(
        "changed\n", encoding="utf-8", newline="\n"
    )
    assert (first / "observations.csv").read_text(encoding="utf-8") == "value\nfirst\n"
    scheduler.run_once("example_refresh")
    snapshots = list((output_dir / "runs").iterdir())
    assert len(snapshots) == 2  # Hand count: one snapshot per successful run.
    assert all(not (snapshot / "runs").exists() for snapshot in snapshots)
    assert all((snapshot / "manifest.json").exists() for snapshot in snapshots)


@pytest.mark.parametrize("status", ["skipped", "failure"])
def test_unsuccessful_run_creates_no_snapshot(root, monkeypatch, status):
    job = WritingJob()
    now = datetime.now()
    monkeypatch.setattr(
        job,
        "run",
        lambda config: JobResult(job.name, now, now, status, 0, None, retryable=False),
    )
    scheduler = make_scheduler(root, job)
    assert scheduler.run_once(job.name).status == status
    assert not (root / "data").exists()


def test_snapshot_io_failure_does_not_publish_success(root, monkeypatch):
    from worldenergydata.scheduler import output

    def fail_copy(*args, **kwargs):
        raise OSError("synthetic disk failure")

    monkeypatch.setattr(output.shutil, "copy2", fail_copy)
    scheduler = make_scheduler(root, WritingJob())
    assert scheduler.run_once("example_refresh").status == "failure"
    assert not (root / "data/modules/example/manifest.json").exists()


def test_current_directory_path_is_valid(root):
    assert (
        WritingJob().resolve_output_dir(
            {"output_dir": ".", "_scheduler_repo_root": root}
        )
        == root
    )


def test_current_directory_with_data_root_override(root, monkeypatch):
    monkeypatch.setenv("WORLDENERGYDATA_DATA_DIR", str(root / "unused"))
    assert (
        WritingJob().resolve_output_dir(
            {"output_dir": ".", "_scheduler_repo_root": root}
        )
        == root
    )


def test_new_data_root_name_takes_precedence(root, monkeypatch):
    monkeypatch.setenv("WORLDENERGYDATA_DATA_DIR", str(root / "chosen"))
    monkeypatch.setenv("WED_DATA_ROOT", str(root / "legacy"))
    assert WritingJob().resolve_output_dir({"_scheduler_repo_root": root}) == (
        root / "chosen/modules/example"
    )


def test_refresh_metadata_does_not_count_historical_runs(root):
    """One live file plus one historical copy still means one current file."""
    from worldenergydata.scheduler.jobs.base import write_refresh_metadata

    (root / "observations.csv").write_text(
        "value\nfirst\n", encoding="utf-8", newline="\n"
    )
    history = root / "runs" / "earlier"
    history.mkdir(parents=True)
    (history / "observations.csv").write_text(
        "value\nold\n", encoding="utf-8", newline="\n"
    )
    write_refresh_metadata("example", root, 1)
    metadata = json.loads((root / "_metadata.json").read_text(encoding="utf-8"))
    assert metadata["file_count"] == 1  # Hand count of the live file above.
    assert metadata["total_size_bytes"] == len(b"value\nfirst\n")


@pytest.mark.parametrize("nested", [False, True])
def test_snapshot_rejects_symlink_payloads(root, nested):
    from worldenergydata.scheduler.output import snapshot_outputs

    payload = root / "payload"
    payload.mkdir()
    parent = payload / "nested" if nested else payload
    parent.mkdir(exist_ok=True)
    outside = root / "outside.csv"
    outside.write_text("private\n", encoding="utf-8", newline="\n")
    (parent / "link.csv").symlink_to(outside)
    with pytest.raises(ValueError, match="symlink"):
        snapshot_outputs(payload)


def test_snapshot_rejects_redirected_history_directory(root):
    from worldenergydata.scheduler.output import snapshot_outputs

    payload = root / "payload"
    payload.mkdir()
    external = root / "outside"
    external.mkdir()
    (payload / "runs").symlink_to(external, target_is_directory=True)
    with pytest.raises(ValueError, match="symlink"):
        snapshot_outputs(payload)
    assert not list(external.iterdir())


def test_spain_metadata_excludes_run_copies(root):
    """One live CSV plus a historical copy gives file_count = one."""
    from worldenergydata.scheduler.jobs.spain_cores_refresh import SpainCoresRefreshJob

    (root / "live.csv").write_text("value\nfirst\n", encoding="utf-8", newline="\n")
    earlier = root / "runs" / "earlier"
    earlier.mkdir(parents=True)
    (earlier / "old.csv").write_text("value\nold\n", encoding="utf-8", newline="\n")
    SpainCoresRefreshJob._write_refresh_metadata(
        root, 1, {"refreshed_at_utc": "2026-01-02T03:04:05+00:00"}
    )
    metadata = json.loads((root / "_metadata.json").read_text(encoding="utf-8"))
    assert metadata["files"] == ["live.csv"]
    assert metadata["file_count"] == 1
    assert metadata["last_refresh"] == "2026-01-02T03:04:05+00:00"


def test_metocean_archive_obeys_output_dir(root, monkeypatch):
    from worldenergydata.metocean import update
    from worldenergydata.scheduler.jobs.metocean_refresh import MetoceanRefreshJob

    calls = []

    def update_archive(config, output_dir):
        calls.append(output_dir)
        return {"failures": [], "records_updated": 0}

    monkeypatch.setattr(update, "update_archive", update_archive)
    result = MetoceanRefreshJob().run(
        {
            "archive": {"stations": []},
            "data_root": str(root / "legacy"),
            "output_dir": "data/modules/metocean",
            "_scheduler_repo_root": root,
        }
    )
    assert result.status == "success"
    assert calls == [root / "data/modules/metocean/archive"]


@pytest.fixture
def archive_payload(monkeypatch):
    """Replace upstream acquisition while retaining real storage and parsing."""
    from worldenergydata.metocean import update
    from worldenergydata.metocean.clients.archive_transport import Download
    from worldenergydata.metocean.clients.ndbc_client import NDBCClient

    raw = b"#YY MM DD hh mm WVHT DPD\n2020 01 02 03 00 1.5 8.3\n"
    requests = []

    def fetch_resource(self, url, transport, headers=None):
        requests.append(url)
        return Download(url, raw, 200, {}, datetime.now(timezone.utc))

    def forbid_network(*args, **kwargs):
        raise AssertionError("Real connections are forbidden in this regression")

    source = {
        "id": "ndbc_archive",
        "update_enabled": True,
        "terms_rechecked": True,
        "account_required": False,
        "terms_quote": "Synthetic fixture only",
    }
    monkeypatch.setattr(update, "get_source", lambda name: source)
    monkeypatch.setattr(NDBCClient, "fetch_resource", fetch_resource)
    monkeypatch.setattr(socket.socket, "connect", forbid_network)
    monkeypatch.setattr(socket, "create_connection", forbid_network)
    return raw, requests


def read_synthetic_archive(archive, raw):
    from worldenergydata.metocean.database.archive_store import ArchiveStore

    store = ArchiveStore(archive)
    assert len(store.entries) == 1
    assert store.verify() == []
    entry = store.entries[0]
    rows = store.read_rows(entry)
    assert len(rows) == 2  # One height and one period from the literal input.
    assert [row["value"] for row in rows] == pytest.approx([1.5, 8.3])
    assert (archive / entry["raw_path"]).read_bytes() == raw
    return store.entries, rows


@pytest.mark.parametrize("scheduled", [False, True])
def test_metocean_archive_preserves_provenance_across_two_runs(
    root, archive_payload, scheduled
):
    """Both scheduler runs retain usable provenance; legacy calls still work."""
    from worldenergydata.scheduler.jobs.metocean_refresh import MetoceanRefreshJob

    raw, requests = archive_payload
    job = MetoceanRefreshJob()
    legacy = root / "legacy"
    output = root / "results"
    settings = {
        "data_root": legacy.as_posix(),
        "archive": {
            "stations": [{"id": "SYN001", "start_year": 2020, "end_year": 2020}]
        },
    }
    if scheduled:
        scheduler = make_scheduler(root, job, output_dir=output.as_posix(), **settings)

    def run():
        return scheduler.run_once(job.name) if scheduled else job.run(settings)

    first = run()
    second = run()
    assert [first.status, second.status] == ["success", "success"]
    # One new height gives one updated record; a cached repeat needs no request.
    assert first.records_updated == 1
    assert second.records_updated == 0
    assert len(requests) == 1
    archive = output / "archive" if scheduled else legacy
    entries, rows = read_synthetic_archive(archive, raw)
    if scheduled:
        assert not legacy.exists()
        health = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
        assert health["status"] == "success"
        snapshots = list((output / "runs").iterdir())
        assert len(snapshots) == 2
        for snapshot in snapshots:
            assert read_synthetic_archive(snapshot / "archive", raw) == (entries, rows)
            assert (snapshot / "archive/manifest.json").read_bytes() == (
                archive / "manifest.json"
            ).read_bytes()
            assert (
                json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))[
                    "status"
                ]
                == "success"
            )


def test_standalone_config_anchors_relative_outputs_at_its_directory(root):
    """Standalone config parent / relative output; no fixed-depth traversal."""
    config = root / "scheduler.yml"
    config.write_text(
        yaml.safe_dump(
            {
                "jobs": [{"name": "example_refresh", "output_dir": "results"}],
                "monitoring": {
                    "log_dir": str(root / "logs"),
                    "status_file": str(root / "status.json"),
                },
            }
        ),
        encoding="utf-8",
        newline="\n",
    )
    scheduler = DataScheduler(str(config))
    scheduler.register_job(WritingJob())
    assert scheduler.run_once("example_refresh").status == "success"
    assert (root / "results/observations.csv").exists()


def test_shipped_config_declares_destinations_for_all_jobs():
    from worldenergydata.scheduler.cli import ALL_JOBS
    from worldenergydata.scheduler.config import load_config, validate_config

    repo_root = Path(__file__).resolve().parents[3]
    config = load_config(str(repo_root / "config/scheduler/scheduler_config.yml"))
    validate_config(config)
    assert {job["name"] for job in config.jobs} == {job.name for job in ALL_JOBS}
    assert all(job["output_dir"] for job in config.jobs)


def test_worked_example_answer(root):
    """Hand count: the literal observations first and second give two rows."""
    import runpy

    repo_root = Path(__file__).resolve().parents[3]
    example = runpy.run_path(
        str(repo_root / "examples/scheduler/output_dir_example.py")
    )
    assert example["run_example"](root) == {
        "status": "success",
        "records_updated": 2,
        "snapshot_matches_live": True,
    }


@pytest.mark.parametrize("destination", ["snapshot", "live"])
def test_manifest_io_failure_does_not_publish_success(root, monkeypatch, destination):
    job = WritingJob()
    scheduler = make_scheduler(root, job)
    output = root / "data/modules/example"
    output.mkdir(parents=True)
    live = output / "manifest.json"
    live.write_text("previous")
    original = Path.replace

    def fail_manifest(path, target):
        location = "live" if target == live else "snapshot"
        if target.name == "manifest.json" and location == destination:
            raise OSError("synthetic manifest failure")
        return original(path, target)

    monkeypatch.setattr(Path, "replace", fail_manifest)
    result = scheduler.run_once(job.name)
    assert result.status == "failure"
    assert not result.retryable
    assert "synthetic manifest failure" in result.error_msg
    assert scheduler.status()["jobs"][job.name]["last_result"] == "failure"
    assert live.read_text() == "previous"


@pytest.mark.parametrize("destination", ["snapshot", "live"])
def test_cleanup_failure_after_publication_keeps_success(
    root, monkeypatch, caplog, destination
):
    # The staging folder cannot be removed after the manifest is replaced.
    # Live health already shows the new run, so the result must agree (#271).
    from worldenergydata.scheduler.jobs import base

    job = WritingJob()
    scheduler = make_scheduler(root, job)
    output = root / "data/modules/example"
    output.mkdir(parents=True)
    live = output / "manifest.json"
    live.write_text("previous")
    original = base.shutil.rmtree

    def fail_cleanup(path, *args, **kwargs):
        path = Path(path)
        beside_live = path.parent.name == output.name
        if path.name.startswith(".manifest-") and beside_live == (
            destination == "live"
        ):
            raise OSError("synthetic cleanup failure")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(base.shutil, "rmtree", fail_cleanup)
    with caplog.at_level("WARNING", logger=base.__name__):
        result = scheduler.run_once(job.name)
    assert result.status == "success", result.error_msg
    assert scheduler.status()["jobs"][job.name]["last_result"] == "success"
    health = json.loads(live.read_text())
    assert health["status"] == "success"
    assert (
        health["last_success_ts"]
        == result.end_time.astimezone(timezone.utc).isoformat()
    )
    assert "synthetic cleanup failure" in caplog.text
    # The leftover staging folder is never copied as payload.
    monkeypatch.setattr(base.shutil, "rmtree", original)
    second = scheduler.run_once(job.name)
    assert second.status == "success"
    latest = max((output / "runs").iterdir())
    assert not any(
        p.name.startswith(".manifest-") for p in latest.iterdir() if p.is_dir()
    )


@pytest.mark.parametrize("destination", ["snapshot", "live"])
def test_staging_write_failure_before_publication_still_fails(
    root, monkeypatch, destination
):
    # The snapshot manifest is staged under runs/<id>/ first, then the live
    # one beside the payload. A failed staged write at either destination
    # must fail the run and leave no staging folder anywhere (#271).
    job = WritingJob()
    scheduler = make_scheduler(root, job)
    output = root / "data/modules/example"
    output.mkdir(parents=True)
    live = output / "manifest.json"
    live.write_text("previous")
    original = Path.write_text
    failed = []

    def fail_staging(path, *args, **kwargs):
        staging = path.parent
        location = "live" if staging.parent == output else "snapshot"
        if staging.name.startswith(".manifest-") and location == destination:
            failed.append(staging)
            raise OSError("synthetic staging failure")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", fail_staging)
    result = scheduler.run_once(job.name)
    assert result.status == "failure"
    assert "synthetic staging failure" in result.error_msg
    assert live.read_text() == "previous"
    assert len(failed) == 1
    assert (failed[0].parent == output) == (destination == "live")
    assert not failed[0].exists()
    assert not list(output.rglob(".manifest-*"))


def test_snapshot_keeps_a_regular_file_with_the_staging_prefix(tmp_path):
    # Only a leftover staging directory is excluded (#271). A regular
    # payload file whose name starts with the prefix is still copied.
    from worldenergydata.scheduler.output import (
        MANIFEST_STAGING_MARKER,
        current_output_files,
        snapshot_outputs,
    )

    output = tmp_path / "example"
    output.mkdir()
    (output / ".manifest-summary.csv").write_text("value\n1\n")
    (output / "other.csv").write_text("value\n2\n")
    leftover = output / ".manifest-abc123"
    leftover.mkdir()
    (leftover / MANIFEST_STAGING_MARKER).touch()
    (leftover / "manifest.json").write_text("{}")

    live = sorted(p.name for p in current_output_files(output))
    snapshot = snapshot_outputs(output)
    copied = sorted(p.name for p in snapshot.iterdir())
    assert live == copied == [".manifest-summary.csv", "other.csv"]
    assert (snapshot / ".manifest-summary.csv").read_text() == "value\n1\n"


def test_snapshot_rejects_a_link_named_like_a_staging_folder(tmp_path):
    from worldenergydata.scheduler.output import snapshot_outputs

    output = tmp_path / "example"
    output.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "external.csv").write_text("value\n3\n")
    try:
        (output / ".manifest-link").symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Cannot create test symlink: {exc}")
    with pytest.raises(ValueError, match="symlinks"):
        snapshot_outputs(output)


def test_manifest_prefixed_payload_survives_refresh(root):
    from worldenergydata.scheduler.output import current_output_files

    job = WritingJob()
    scheduler = make_scheduler(root, job)
    output = root / "data/modules/example"
    report = Path(".manifest-reports/daily.csv")
    (output / report.parent).mkdir(parents=True)
    (output / report).write_bytes(b"value\n1\n")

    result = scheduler.run_once(job.name)
    assert result.status == "success", result.error_msg
    assert output / report in current_output_files(output)
    (snapshot,) = (output / "runs").iterdir()
    assert (snapshot / report).read_bytes() == b"value\n1\n"


def test_marked_stage_with_payload_blocks_publication(tmp_path):
    from worldenergydata.scheduler.output import (
        MANIFEST_STAGING_MARKER,
        snapshot_outputs,
    )

    stage = tmp_path / ".manifest-reports"
    stage.mkdir()
    (stage / MANIFEST_STAGING_MARKER).touch()
    (stage / "daily.csv").write_text("value\n1\n")
    with pytest.raises(ValueError, match="Unexpected entry"):
        snapshot_outputs(tmp_path)


@pytest.mark.parametrize(
    "relative",
    [".manifest-reports", ".manifest-reports/nested", "ordinary/deeper/link", "runs"],
)
def test_junction_never_scanned_or_published(root, monkeypatch, relative):
    from worldenergydata.scheduler.output import current_output_files

    job = WritingJob()
    scheduler = make_scheduler(root, job)
    output = root / "data/modules/example"
    junction = output / relative
    junction.parent.mkdir(parents=True)
    outside = root / "outside"
    outside.mkdir()
    (outside / "daily.csv").write_bytes(b"external")
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", junction, outside], check=True)
    else:
        junction.mkdir()
        (junction / "daily.csv").write_bytes(b"external")
        monkeypatch.setattr(Path, "is_junction", lambda p: p == junction, raising=False)

    original = os.scandir

    def guarded_scan(path):
        if not isinstance(path, int):
            assert Path(path) != junction, "descended into junction"
        return original(path)

    monkeypatch.setattr(os, "scandir", guarded_scan)
    live = output / "manifest.json"
    live.write_bytes(b"previous")
    assert list(current_output_files(output)) == [live]
    result = scheduler.run_once(job.name)
    assert result.status == "failure"
    assert "junction" in result.error_msg
    assert live.read_bytes() == b"previous"
    if relative == "runs":
        monkeypatch.setattr(os, "scandir", original)
        assert [path.name for path in junction.iterdir()] == ["daily.csv"]
    else:
        assert not list((output / "runs").rglob("daily.csv"))
        assert not list((output / "runs").rglob("manifest.json"))


def test_invalid_output_routing_and_walk_inputs(root):
    from worldenergydata.scheduler.output import (
        current_output_files,
        resolve_output_dir,
        snapshot_outputs,
    )

    scheduler = make_scheduler(root, WritingJob())
    for bad in (
        "bad\x00path",
        True,
        np.bool_(False),
        np.ma.masked,
        float("nan"),
        None,
        timedelta(days=1),
        datetime(2025, 1, 1),
        np.timedelta64(1, "D"),
        np.datetime64("2025-01-01"),
        1j,
        "  ",
        np.int32(1),
    ):
        with pytest.raises(ValueError, match="not registered"):
            scheduler.run_once(bad)
        with pytest.raises(ValueError, match="job_name"):
            resolve_output_dir(bad, {})
        with pytest.raises(ValueError, match="config"):
            resolve_output_dir(WritingJob.name, bad)
        for key in ("output_dir", "_scheduler_repo_root"):
            with pytest.raises(ValueError, match="output_dir"):
                resolve_output_dir(WritingJob.name, {key: bad})
        with pytest.raises(ValueError, match="output_dir"):
            list(current_output_files(bad))
        with pytest.raises(ValueError, match="output_dir"):
            snapshot_outputs(bad)


def test_junction_without_pathlib_support(root, monkeypatch):
    """Older Windows runtimes identify mount points by the lstat tag."""
    from worldenergydata.scheduler.output import current_output_files, snapshot_outputs

    junction = root / ".manifest-reports"
    junction.mkdir()
    (junction / "daily.csv").write_bytes(b"external")
    tag = object()
    original = Path.lstat

    def lstat(path):
        if path == junction:
            return SimpleNamespace(st_mode=original(path).st_mode, st_reparse_tag=tag)
        return original(path)

    monkeypatch.setattr(Path, "is_junction", None, raising=False)
    monkeypatch.setattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", tag, raising=False)
    monkeypatch.setattr(Path, "lstat", lstat)
    assert not list(current_output_files(root))
    with pytest.raises(ValueError, match="junction"):
        snapshot_outputs(root)
