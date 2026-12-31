"""A refresh stops unless WORLDENERGYDATA_DATA_DIR names a folder outside every checkout.

The 18 Dec 2026 refresh wrote its tables inside a job checkout, and they were
deleted with it. These tests keep that from happening again.
"""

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
def test_cli_refresh_exits_before_any_job_runs(
    command, tmp_path, monkeypatch, capsys
):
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
