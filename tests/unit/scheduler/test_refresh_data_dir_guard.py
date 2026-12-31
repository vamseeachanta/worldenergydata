"""A refresh stops unless WORLDENERGYDATA_DATA_DIR names a folder outside every checkout.

The 18 Dec 2026 refresh wrote its tables inside a job checkout, and they were
deleted with it. These tests keep that from happening again.
"""

from datetime import datetime, timedelta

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
    data = tmp_path / "permanent" / "data"
    data.mkdir(parents=True)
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
    if value == "wed-data":
        landed = resolve_output_dir(
            "bsee_refresh",
            {"output_dir": "data/modules/bsee", "_scheduler_repo_root": checkout},
        )
        assert checkout.resolve() in landed.parents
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


def test_home_relative_value_is_expanded(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    got = require_data_dir(environ={"WORLDENERGYDATA_DATA_DIR": "~/wed-data"})
    assert got == (tmp_path / "wed-data").resolve()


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
    got = require_data_dir(environ={"WORLDENERGYDATA_DATA_DIR": tmp_path / "d"})
    assert got == (tmp_path / "d").resolve()
