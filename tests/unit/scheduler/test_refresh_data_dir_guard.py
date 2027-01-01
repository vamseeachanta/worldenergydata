"""A refresh stops unless WORLDENERGYDATA_DATA_DIR names a folder outside every checkout.

The 18 Dec 2026 refresh wrote its tables inside a job checkout, and they were
deleted with it. These tests keep that from happening again.
"""

from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from worldenergydata.scheduler import cli
from worldenergydata.scheduler.output import DataDirError, require_data_dir


def test_unset_variable_stops_with_message():
    with pytest.raises(DataDirError, match="WORLDENERGYDATA_DATA_DIR is not set"):
        require_data_dir(environ={})


def test_blank_variable_stops():
    with pytest.raises(DataDirError, match="is not set"):
        require_data_dir(environ={"WORLDENERGYDATA_DATA_DIR": "  "})


def test_folder_inside_a_git_checkout_stops(tmp_path):
    checkout = tmp_path / "checkout"
    (checkout / ".git").mkdir(parents=True)
    data = checkout / "data"
    data.mkdir()
    with pytest.raises(DataDirError, match="inside the checkout"):
        require_data_dir(environ={"WORLDENERGYDATA_DATA_DIR": str(data)})


def test_worktree_checkout_with_git_file_stops(tmp_path):
    checkout = tmp_path / "worktree"
    checkout.mkdir()
    (checkout / ".git").write_text("gitdir: /elsewhere\n")
    with pytest.raises(DataDirError, match="inside the checkout"):
        require_data_dir(environ={"WORLDENERGYDATA_DATA_DIR": str(checkout / "x")})


def test_folder_inside_the_repo_root_stops(tmp_path):
    root = tmp_path / "repo"
    (root / "data").mkdir(parents=True)
    with pytest.raises(DataDirError, match="inside the checkout"):
        require_data_dir(
            repo_root=root, environ={"WORLDENERGYDATA_DATA_DIR": str(root / "data")}
        )


def test_folder_outside_every_checkout_is_returned(tmp_path):
    # The test temp directory can itself be inside a checkout. No writes needed.
    data = Path(tmp_path.anchor) / "permanent" / tmp_path.name
    got = require_data_dir(
        repo_root=tmp_path / "repo", environ={"WORLDENERGYDATA_DATA_DIR": str(data)}
    )
    assert got == data.resolve()


@pytest.mark.parametrize("command", [["run-job", "bsee_refresh"], ["start"]])
def test_cli_refresh_exits_before_any_job_runs(command, tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("WORLDENERGYDATA_DATA_DIR", raising=False)
    ran = []
    monkeypatch.setattr(cli, "cmd_run_job", lambda **kw: ran.append(kw))
    monkeypatch.setattr(cli, "_build_scheduler", lambda *a: ran.append(a))
    with pytest.raises(SystemExit) as exc:
        cli.main([*command, "--config", str(tmp_path / "c.yml")])
    assert exc.value.code == 2
    assert ran == []
    assert "Refresh stopped: WORLDENERGYDATA_DATA_DIR is not set" in (
        capsys.readouterr().err
    )


@pytest.mark.parametrize("value", ["wed-data", "./wed-data", "../wed-data"])
def test_relative_value_stops_with_cwd_away_from_repo_root(
    value, tmp_path, monkeypatch
):
    """A relative value would land inside the checkout (review round 2, point 1)."""
    from worldenergydata.scheduler.output import resolve_output_dir

    checkout = tmp_path / "checkout"
    (checkout / ".git").mkdir(parents=True)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    monkeypatch.setenv("WORLDENERGYDATA_DATA_DIR", value)
    with pytest.raises(DataDirError, match="relative path"):
        resolve_output_dir(
            "bsee_refresh",
            {"output_dir": "data/modules/bsee", "_scheduler_repo_root": checkout},
        )
    with pytest.raises(DataDirError, match="relative path"):
        require_data_dir(repo_root=checkout)


def test_cli_refuses_relative_value_with_absolute_config(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    config = checkout / "config" / "scheduler" / "reload_data_disk.yml"
    config.parent.mkdir(parents=True)
    (checkout / ".git").mkdir()
    config.write_text("jobs: {}\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("WORLDENERGYDATA_DATA_DIR", "wed-data")
    assert cli._data_dir_ok(str(config)) is False


def _guard_and_writer(raw, tmp_path, monkeypatch):
    """Run the guard and the writer on the same raw value, cwd away from the repo."""
    from worldenergydata.scheduler.output import resolve_output_dir

    checkout = tmp_path / "checkout"
    (checkout / ".git").mkdir(parents=True, exist_ok=True)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir(exist_ok=True)
    monkeypatch.chdir(elsewhere)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("WORLDENERGYDATA_DATA_DIR", raw)
    config = {
        "output_dir": "data/modules/bsee/loaded",
        "_scheduler_repo_root": checkout,
    }
    try:
        got = require_data_dir(repo_root=checkout)
    except DataDirError:
        with pytest.raises(DataDirError):
            resolve_output_dir("bsee_refresh", config)
        return None, None, checkout
    return got, resolve_output_dir("bsee_refresh", config), checkout


def _odd_spellings(perm):
    return ["~/x", "~", f" {perm}", f"\t{perm}", f"{perm} ", f"{perm}\n"]


@pytest.mark.parametrize("index", range(6))
def test_guard_passes_only_the_folder_the_writer_uses(index, tmp_path, monkeypatch):
    """Review round 3, point 1: the guard and the writer must agree on the folder."""
    raw = _odd_spellings(str(tmp_path / "perm"))[index]
    got, landed, checkout = _guard_and_writer(raw, tmp_path, monkeypatch)
    if got is not None:
        assert got in landed.parents
        assert checkout.resolve() not in landed.parents


@pytest.mark.parametrize("index", range(6))
def test_tilde_and_whitespace_values_are_refused(index, tmp_path, monkeypatch):
    raw = _odd_spellings(str(tmp_path / "perm"))[index]
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    with pytest.raises(DataDirError, match="starts with ~|whitespace"):
        require_data_dir(environ={"WORLDENERGYDATA_DATA_DIR": raw})


def test_absolute_value_matches_the_writer(tmp_path, monkeypatch):
    perm = Path(tmp_path.anchor) / "permanent" / tmp_path.name
    got, landed, checkout = _guard_and_writer(str(perm), tmp_path, monkeypatch)
    assert got == perm.resolve()
    assert landed == perm.resolve() / "modules" / "bsee" / "loaded"


def test_cli_refuses_tilde_value_with_absolute_config(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    config = checkout / "config" / "scheduler" / "reload_data_disk.yml"
    config.parent.mkdir(parents=True)
    (checkout / ".git").mkdir()
    config.write_text("jobs: {}\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("WORLDENERGYDATA_DATA_DIR", "~/wed-data")
    assert cli._data_dir_ok(str(config)) is False


@pytest.mark.parametrize("bad", [True, 3, "", "   "])
def test_bad_repo_root_is_refused(bad, tmp_path):
    with pytest.raises(ValueError):
        require_data_dir(
            repo_root=bad, environ={"WORLDENERGYDATA_DATA_DIR": str(tmp_path / "d")}
        )


_ODD = [
    True,
    np.bool_(True),
    np.int32(3),
    np.timedelta64(1, "D"),
    float("nan"),
    complex(1, 2),
    datetime(2026, 12, 31),
    timedelta(days=1),
    np.ma.masked,
]


@pytest.mark.parametrize("bad", _ODD, ids=repr)
def test_odd_variable_value_is_refused(bad):
    with pytest.raises(ValueError):
        require_data_dir(environ={"WORLDENERGYDATA_DATA_DIR": bad})


@pytest.mark.parametrize("bad", [*_ODD, "   "], ids=repr)
def test_odd_repo_root_is_refused(bad, tmp_path):
    with pytest.raises(ValueError):
        require_data_dir(
            repo_root=bad, environ={"WORLDENERGYDATA_DATA_DIR": str(tmp_path / "d")}
        )


def test_nul_in_value_is_refused():
    with pytest.raises(ValueError, match="NUL"):
        require_data_dir(environ={"WORLDENERGYDATA_DATA_DIR": "/data\0x"})


def test_path_value_is_accepted(tmp_path):
    data = Path(tmp_path.anchor) / "permanent" / tmp_path.name
    got = require_data_dir(environ={"WORLDENERGYDATA_DATA_DIR": data})
    assert got == data.resolve()


def test_linked_job_destination_is_refused_at_preflight_and_resolution(
    tmp_path, monkeypatch, external_storage
):
    from worldenergydata.scheduler.output import resolve_output_dir

    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / ".git").write_text("gitdir: elsewhere\n")
    external = tmp_path / "external"
    (external / "modules").mkdir(parents=True)
    (external / "modules/bsee").symlink_to(checkout, target_is_directory=True)
    monkeypatch.setenv("WORLDENERGYDATA_DATA_DIR", str(external))
    config = (
        Path(__file__).resolve().parents[3] / "config/scheduler/reload_data_disk.yml"
    )
    assert require_data_dir() == external.resolve()
    assert not cli._data_dir_ok(str(config))
    with pytest.raises(DataDirError, match="checkout"):
        resolve_output_dir("bsee_refresh", {"output_dir": "data/modules/bsee/loaded"})
    assert not (checkout / "loaded").exists()


def test_resolver_validates_inputs_before_routing(tmp_path):
    from worldenergydata.scheduler.output import resolve_output_dir

    for bad in [*_ODD, None, "", "  ", "a\0b", np.datetime64("2026-12-31")]:
        with pytest.raises(ValueError):
            resolve_output_dir(bad, {})
        with pytest.raises(ValueError):
            resolve_output_dir("bsee_refresh", bad)
        with pytest.raises(ValueError):
            resolve_output_dir("bsee_refresh", {"_scheduler_repo_root": bad})
        with pytest.raises(ValueError):
            cli._data_dir_ok(bad)


def test_running_scheduler_rejects_redirected_root(
    tmp_path, monkeypatch, external_storage
):
    from unittest.mock import patch

    from worldenergydata.scheduler.jobs.base import JobResult
    from worldenergydata.scheduler.jobs.sodir_refresh import SodirRefreshJob
    from worldenergydata.scheduler.scheduler import DataScheduler

    checkout = tmp_path / "checkout"
    (checkout / ".git").mkdir(parents=True)
    external = tmp_path / "permanent"
    external.mkdir()
    link = tmp_path / "data"
    link.symlink_to(external, target_is_directory=True)
    monkeypatch.setenv("WORLDENERGYDATA_DATA_DIR", str(link))
    monkeypatch.chdir(tmp_path)
    config = (
        Path(__file__).resolve().parents[3] / "config/scheduler/reload_data_disk.yml"
    )
    assert cli._data_dir_ok(str(config))
    scheduler = DataScheduler(str(config))
    job = SodirRefreshJob()
    scheduler.register_job(job)
    link.rename(tmp_path / "original")
    link.symlink_to(checkout / "data", target_is_directory=True)
    now = datetime.now()
    skipped = JobResult(job.name, now, now, "skipped", 0, None)
    with patch.object(job, "run", return_value=skipped):
        with pytest.raises(DataDirError, match="checkout"):
            scheduler.run_once(job.name)
    assert not (checkout / "data").exists()
