"""Full refresh delegates to the existing registry script without network I/O."""

import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from worldenergydata.cli.commands import bsee
from worldenergydata.common import data_resolver

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "scripts" / "refresh_bsee_all.py"
LEGACY_MODULE = "worldenergydata.bsee.data.refresh.data_refresh"
runner = CliRunner()
# Typer forces Rich colour output when GITHUB_ACTIONS is set, which inserts
# ANSI escapes between option-name fragments and draws wrapped panels.
_ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
_PANEL_BORDER = re.compile(r"[\u2500-\u257f]")


def _plain(output):
    """Return CLI output as plain text with panel borders and wrapping removed."""
    text = _PANEL_BORDER.sub(" ", _ANSI_ESCAPE.sub("", output))
    return " ".join(text.split())


def _write_one_bin(cfg):
    """Stand-in router: a legacy refresh writes one binary file."""
    if cfg["meta"]["mode"] == "legacy":
        paths = cfg["parameters"]["filepath"]
        target = Path(paths["apm" if cfg["data"]["apm"] else "production"]["bin"])
        target.mkdir(parents=True, exist_ok=True)
        (target / "sample.bin").write_bytes(b"1")
    return {}, None


@pytest.fixture
def dispatch(monkeypatch, tmp_path):
    monkeypatch.setenv("WED_DATA_ROOT", str(tmp_path))
    data_resolver.get_data_root.cache_clear()
    child = Mock(return_value=subprocess.CompletedProcess([], 0))
    monkeypatch.setattr(subprocess, "run", child)
    legacy = Mock()
    legacy.return_value.router.side_effect = _write_one_bin
    module = ModuleType(LEGACY_MODULE)
    module.DataRefresh = legacy
    monkeypatch.setitem(sys.modules, LEGACY_MODULE, module)
    yield child, legacy
    data_resolver.get_data_root.cache_clear()


@pytest.mark.parametrize(
    "arguments,forwarded",
    [
        ([], []),
        (["--type", "all"], []),
        (["--force"], ["--force"]),
        (["--dry-run"], ["--dry-run"]),
        (["--force", "--dry-run", "--verbose"], ["--force", "--dry-run"]),
        (
            ["--force", "--dir", "war", "--write-digests", "war.json"],
            ["--force", "--dir", "war", "--write-digests", "war.json"],
        ),
        (
            ["--dir", "war", "--verify", "war.json"],
            ["--dir", "war", "--verify", "war.json"],
        ),
    ],
)
def test_full_refresh_uses_registry_script(dispatch, arguments, forwarded):
    child, legacy = dispatch
    result = runner.invoke(bsee.app, ["refresh", *arguments])
    assert result.exit_code == 0, result.output
    child.assert_called_once_with(
        [sys.executable, str(SCRIPT), *forwarded], check=False
    )
    legacy.assert_not_called()


@pytest.mark.parametrize("code", [1, 7])
def test_full_refresh_preserves_failure_exit_code(dispatch, code):
    child, legacy = dispatch
    child.return_value = subprocess.CompletedProcess([], code)
    result = runner.invoke(bsee.app, ["refresh"])
    assert result.exit_code == code
    assert "completed successfully" not in result.output
    legacy.assert_not_called()


@pytest.mark.parametrize("code,expected", [(-2, 130), (-9, 137), (-15, 143)])
def test_full_refresh_maps_signal_exit_code(dispatch, code, expected):
    child, legacy = dispatch
    child.return_value = subprocess.CompletedProcess([], code)
    result = runner.invoke(bsee.app, ["refresh"])
    assert result.exit_code == expected
    assert "completed successfully" not in result.output
    legacy.assert_not_called()


def test_full_refresh_reports_process_start_failure(dispatch):
    child, legacy = dispatch
    child.side_effect = OSError("process unavailable")
    result = runner.invoke(bsee.app, ["refresh"])
    assert result.exit_code == 1
    assert "process unavailable" in result.output
    legacy.assert_not_called()


def test_missing_script_reports_checkout_requirement(dispatch, tmp_path, monkeypatch):
    child, legacy = dispatch
    monkeypatch.setattr(
        bsee, "__file__", str(tmp_path / "src/worldenergydata/cli/commands/bsee.py")
    )
    result = runner.invoke(bsee.app, ["refresh"])
    assert result.exit_code == 1
    assert "repository checkout" in result.output
    child.assert_not_called()
    legacy.assert_not_called()


@pytest.mark.parametrize(
    "data_type,enabled",
    [
        ("well", {"apm"}),
        ("production", {"production"}),
        ("platform", {"platform"}),
        ("pipeline_permit", {"pipeline_permit"}),
        ("deepwater_structure", {"deepwater_structure"}),
        ("pipeline_location", {"pipeline_location"}),
        (
            "infrastructure",
            {"platform", "pipeline_permit", "deepwater_structure", "pipeline_location"},
        ),
    ],
)
def test_typed_refresh_retains_existing_router(dispatch, data_type, enabled):
    child, legacy = dispatch
    result = runner.invoke(bsee.app, ["refresh", "--type", data_type])
    assert result.exit_code == 0, result.output
    child.assert_not_called()
    legacy.assert_called_once_with()
    legacy.return_value.router.assert_called_once()
    config = legacy.return_value.router.call_args.args[0]
    assert config["data"]["refresh"] is True
    assert {
        name for name, value in config["data"].items() if value and name != "refresh"
    } == enabled
    assert config["meta"]["mode"] == (
        "legacy" if data_type in ("well", "production") else "enhanced"
    )


@pytest.mark.parametrize("kind", ["block", "lease"])
def test_unsupported_refresh_never_dispatches(dispatch, kind):
    child, legacy = dispatch
    result = runner.invoke(bsee.app, ["refresh", "--type", kind])
    assert result.exit_code == 2
    assert kind in result.output
    legacy.assert_not_called()
    child.assert_not_called()


@pytest.mark.parametrize(
    "options",
    [
        ["--dry-run"],
        ["--dir", "war"],
        ["--write-digests", "war.json"],
        ["--verify", "war.json"],
    ],
)
def test_typed_refresh_rejects_registry_options(dispatch, options):
    child, legacy = dispatch
    result = runner.invoke(bsee.app, ["refresh", "--type", "well", *options])
    assert result.exit_code == 2
    assert f"{options[0]} is only supported with --type all" in _plain(result.output)
    child.assert_not_called()
    legacy.assert_not_called()


def test_typed_refresh_import_failure_is_unsuccessful(dispatch):
    child, legacy = dispatch
    legacy.side_effect = ImportError("refresh dependency unavailable")
    result = runner.invoke(bsee.app, ["refresh", "--type", "well"])
    assert result.exit_code == 1
    assert "refresh dependency unavailable" in result.output
    assert "Error:" not in _plain(result.output)
    child.assert_not_called()


def test_refresh_help_includes_safe_preview(dispatch):
    child, legacy = dispatch
    result = runner.invoke(bsee.app, ["refresh", "--help"])
    assert result.exit_code == 0
    assert "dry-run" in _plain(result.output)
    child.assert_not_called()
    legacy.assert_not_called()


def test_refresh_help_limits_verbose_to_typed_refreshes(dispatch):
    result = runner.invoke(bsee.app, ["refresh", "--help"])
    assert result.exit_code == 0
    output = _plain(result.output)
    assert "Enable verbose output for typed refreshes only" in output
    assert "refresh --type all --verbose" not in output


@pytest.mark.integration
def test_full_refresh_dry_run_from_another_directory(tmp_path):
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from worldenergydata.cli.commands.bsee import app; app()",
            "refresh",
            "--dry-run",
            "--force",  # Plan downloads even when the checkout has a full cache.
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    assert "BSEE DATA REFRESH SUMMARY" in result.stdout
    assert "Total downloaded: 0.0 MB" in result.stdout
    assert "DRY-RUN: would download" in result.stderr
    assert list(tmp_path.iterdir()) == []
