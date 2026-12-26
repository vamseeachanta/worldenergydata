"""Startup/import-surface tests for the standalone BSEE refresh CLI."""

from __future__ import annotations

import builtins
import importlib.util
import shutil
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = REPO_ROOT / "scripts" / "refresh_bsee_all.py"

FORBIDDEN_HELP_IMPORT_PREFIXES = (
    "pandas",
    "requests",
    "worldenergydata.bsee.data.refresh.url_registry",
)


@contextmanager
def _forbid_imports(prefixes: tuple[str, ...]) -> Iterator[None]:
    original_import = builtins.__import__

    def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
        if any(name == prefix or name.startswith(f"{prefix}.") for prefix in prefixes):
            raise AssertionError(f"forbidden eager import before CLI execution: {name}")
        return original_import(name, globals, locals, fromlist, level)

    builtins.__import__ = guarded_import
    try:
        yield
    finally:
        builtins.__import__ = original_import


def test_refresh_bsee_all_module_import_does_not_load_download_dependencies():
    """Importing the script for --help/parser access must avoid heavy runtime deps."""
    module_name = "_issue_353_refresh_bsee_all_startup"
    sys.modules.pop(module_name, None)
    spec = importlib.util.spec_from_file_location(module_name, SCRIPT_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module

    with _forbid_imports(FORBIDDEN_HELP_IMPORT_PREFIXES):
        spec.loader.exec_module(module)

    assert hasattr(module, "main")


def test_refresh_dry_run_plans_war_and_borehole_without_pythonpath():
    """Running the script directly must discover both archives from the checkout."""
    import os
    import subprocess

    environment = os.environ.copy()
    environment.pop("PYTHONPATH", None)
    # Include both archives in the plan even if a developer has cached them.
    result = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--dry-run", "--force"],
        cwd=REPO_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    for archive in ("eWellWARRawData.zip", "BoreholeRawData.zip"):
        url = f"https://www.data.bsee.gov/Well/Files/{archive}"
        assert f"DRY-RUN: would download {url}" in result.stderr
    assert "BSEE DATA REFRESH SUMMARY" in result.stdout
    assert "Total downloaded: 0.0 MB" in result.stdout


def test_workspace_bootstrap_roots_and_idempotent_path(tmp_path, monkeypatch):
    """Existing source directories are ordered; missing roots are omitted."""
    monkeypatch.syspath_prepend(str(REPO_ROOT / "scripts"))
    from workspace_bootstrap import bootstrap_workspace, workspace_source_roots

    root_src = tmp_path / "src"
    alpha_src = tmp_path / "packages" / "alpha" / "src"
    zeta_src = tmp_path / "packages" / "zeta" / "src"
    for directory in (zeta_src, root_src, alpha_src):
        directory.mkdir(parents=True)
    (tmp_path / "packages" / "missing").mkdir()
    file_src = tmp_path / "packages" / "file" / "src"
    file_src.parent.mkdir()
    file_src.touch()
    expected = [root_src, alpha_src, zeta_src]
    assert workspace_source_roots(tmp_path) == expected
    assert workspace_source_roots(tmp_path / "absent") == []

    monkeypatch.setattr(sys, "path", ["unrelated"])
    bootstrap_workspace(tmp_path)
    bootstrap_workspace(tmp_path)
    assert sys.path == [str(path) for path in expected] + ["unrelated"]


def test_refresh_dry_run_no_network_regression_pin(monkeypatch, capsys):
    """Regression pin: the complete dry-run CLI issues no request or download."""
    from unittest.mock import Mock

    import requests

    monkeypatch.syspath_prepend(str(REPO_ROOT / "scripts"))
    import refresh_bsee_all

    request = Mock(side_effect=AssertionError("dry run attempted a network request"))
    download = Mock(side_effect=AssertionError("dry run attempted a download"))
    monkeypatch.setattr(requests.sessions.Session, "request", request)
    monkeypatch.setattr(
        refresh_bsee_all.BSEERefreshOrchestrator, "_download_zip", download
    )
    monkeypatch.setattr(sys, "argv", [str(SCRIPT_PATH), "--dry-run"])
    monkeypatch.setattr(sys, "path", sys.path.copy())
    refresh_bsee_all.main()
    request.assert_not_called()
    download.assert_not_called()
    assert "Total downloaded: 0.0 MB" in capsys.readouterr().out


def test_edited_make_data_chain_uses_shared_bootstrap():
    """Each edited chain script delegates source-path setup to the helper."""
    import ast

    for script in (SCRIPT_PATH,):
        tree = ast.parse(script.read_text())
        calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)]
        assert any(
            isinstance(node.func, ast.Name) and node.func.id == "bootstrap_workspace"
            for node in calls
        ), script.name
        assert any(
            isinstance(node, ast.ImportFrom) and node.module == "workspace_bootstrap"
            for node in ast.walk(tree)
        ), script.name
        assert not any(
            ast.unparse(node.func) in ("sys.path.insert", "sys.path.append")
            for node in calls
        ), script.name


@pytest.mark.skipif(
    shutil.which("make") is None,
    reason="GNU make is required to execute the POSIX data recipes",
)
def test_make_data_recipes_can_import_registry_without_installed_workspace():
    """Exercise the failing import with only the source roots from make."""
    import os
    import shlex
    import subprocess

    for target in ("data", "data-dry"):
        dry = subprocess.run(
            ["make", "-n", target],
            cwd=REPO_ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        tokens = shlex.split(dry.stdout.strip())
        assignment, *command = tokens
        assert assignment.startswith("PYTHONPATH=")
        # Passing the script directly to uv selects its inline dependencies.
        expected = ["uv", "run", "scripts/refresh_bsee_all.py"]
        if target == "data-dry":
            expected.append("--dry-run")
        assert command == expected
        env = os.environ.copy()
        env["PYTHONPATH"] = assignment.partition("=")[2]
        result = subprocess.run(
            [
                sys.executable,
                "-S",
                "-c",
                "from worldenergydata.bsee.data.refresh.url_registry import get_all_specs",
            ],
            check=False,
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr
