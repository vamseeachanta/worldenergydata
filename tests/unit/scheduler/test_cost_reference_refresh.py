"""Exercise the shipped monthly job without a network connection."""

import shutil
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
import pytest

from worldenergydata.cost import monthly_refresh
from worldenergydata.cost import project_field_crosswalk as crosswalk
from worldenergydata.scheduler import cli
from worldenergydata.scheduler.jobs import CostReferenceRefreshJob
from worldenergydata.scheduler.scheduler import DataScheduler

CONFIG = Path(__file__).resolve().parents[3] / cli.DEFAULT_CONFIG
NAME = "cost_reference_refresh"


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    monkeypatch.delenv("WORLDENERGYDATA_DATA_DIR", raising=False)
    monkeypatch.delenv("WED_DATA_ROOT", raising=False)
    monkeypatch.chdir(tmp_path)
    config = tmp_path / cli.DEFAULT_CONFIG
    config.parent.mkdir(parents=True)
    config.write_bytes(CONFIG.read_bytes())
    return tmp_path


def test_dry_run_lists_cost_without_executing(checkout, capsys):
    before = set(checkout.rglob("*"))
    with patch.object(CostReferenceRefreshJob, "run") as run:
        for args in (["start", "--dry-run"], ["run-job", NAME, "--dry-run"]):
            cli.main(args)
            assert f"{NAME} monthly day 22 at 05:30" in capsys.readouterr().out
        run.assert_not_called()
    assert set(checkout.rglob("*")) == before


def test_calendar_day_bound_to_scheduled_job(checkout):
    scheduler = DataScheduler(cli.DEFAULT_CONFIG)
    scheduler.register_job(CostReferenceRefreshJob())
    scheduler._schedule = Mock()
    scheduler._schedule_jobs()
    timer = scheduler._schedule.every.return_value.day.at
    timer.assert_called_once_with("05:30")
    callback, *args = timer.return_value.do.call_args.args
    with (
        patch("worldenergydata.scheduler.scheduler.datetime") as clock,
        patch.object(scheduler, "run_once") as run,
    ):
        for day in (21, 22, 23):
            clock.now.return_value = datetime(2027, 2, day)
            callback(*args)
        run.assert_called_once_with(NAME)


def test_scheduler_uses_config_checkout_and_records_success(checkout, monkeypatch):
    monkeypatch.chdir(checkout / "config")
    config = str(checkout / cli.DEFAULT_CONFIG)
    assert "monthly day 22" in cli.cmd_status(config)["jobs"][NAME]["next_run"]
    with patch.object(monthly_refresh, "run_refresh", return_value=42) as refresh:
        result = cli.cmd_run_job(NAME, config)
    refresh.assert_called_once_with(checkout)
    assert result.status == "success" and result.records_updated == 42
    assert (checkout / "data/modules/cost/manifest.json").is_file()


def test_scheduler_reports_validation_failure_without_retry(checkout):
    root = CONFIG.parents[2]
    shutil.copytree(root / crosswalk.COST, checkout / crosswalk.COST)
    for path in (crosswalk.CATALOG, crosswalk.FIELD_IDENTITIES):
        (checkout / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / path, checkout / path)
    products = [checkout / path for path in monthly_refresh.PRODUCTS]
    before = {path: path.read_bytes() for path in products if path.exists()}
    with patch.object(
        monthly_refresh.reference,
        "fetch_fred_series",
        return_value=[(datetime.now().date(), -1.0)],
    ) as fetch:
        result = cli.cmd_run_job(NAME)
    fetch.assert_called_once()
    assert result.status == "failure" and result.records_updated == 0
    assert not result.retryable and "non-positive" in result.error_msg
    assert {path: path.read_bytes() for path in products if path.exists()} == before
    assert not (checkout / crosswalk.COST / "manifest.json").exists()


def test_cli_run_with_data_dir_set_keeps_cost_in_the_checkout(checkout, monkeypatch):
    """Review round 3, point 1: the variable must not move or fail the cost job."""
    # Only the checkout is writable. The external path need not exist.
    data = Path(checkout.anchor) / "permanent" / checkout.name
    monkeypatch.setenv("WORLDENERGYDATA_DATA_DIR", str(data))
    results = []
    real = cli.cmd_run_job
    monkeypatch.setattr(
        cli, "cmd_run_job", lambda **kw: results.append(real(**kw)) or results[-1]
    )
    config = str(checkout / cli.DEFAULT_CONFIG)
    with patch.object(monthly_refresh, "run_refresh", return_value=7) as refresh:
        cli.main(["run-job", NAME, "--config", config])
    refresh.assert_called_once_with(checkout)
    assert [r.status for r in results] == ["success"], results[0].error_msg
    assert (checkout / "data/modules/cost/manifest.json").is_file()
    assert not (data / "modules" / "cost").exists()


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(True),
        np.int32(3),
        np.timedelta64(1, "D"),
        float("nan"),
        None,
        complex(1, 2),
        datetime(2026, 1, 1),
        timedelta(days=1),
        np.ma.masked,
        "",
        "  ",
        "a\0b",
    ],
    ids=repr,
)
def test_cost_output_dir_refuses_odd_values(bad, monkeypatch, tmp_path):
    """The checkout exemption still validates output_dir (validate_output_dir)."""
    from worldenergydata.scheduler.output import resolve_output_dir

    monkeypatch.setenv("WORLDENERGYDATA_DATA_DIR", str(tmp_path))
    with pytest.raises(ValueError):
        resolve_output_dir(NAME, {"output_dir": bad, "_scheduler_repo_root": "/r"})
