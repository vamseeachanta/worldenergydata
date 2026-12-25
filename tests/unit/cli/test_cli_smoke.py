"""Bounded CLI smoke tests for public entry points."""

from __future__ import annotations

import os
import shutil
import subprocess
import sysconfig

import pytest


def _cli_command() -> list[str]:
    """Return the console script installed beside the running interpreter.

    A command found elsewhere on PATH could belong to another checkout, and
    calling the module instead would hide a missing script.
    """
    scripts = sysconfig.get_path("scripts")
    executable = shutil.which("worldenergydata", path=scripts)
    assert executable, f"worldenergydata is not installed in {scripts}"
    return [executable]


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    src_path = os.path.abspath("src")
    assetutilities_path = os.path.abspath("../assetutilities/src")
    env["PYTHONPATH"] = os.pathsep.join(
        p for p in (src_path, assetutilities_path, env.get("PYTHONPATH", "")) if p
    )
    return subprocess.run(
        [*_cli_command(), *args],
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=60,
        env=env,
    )


def test_root_help_info_and_version_are_bounded_safe():
    """Public root commands should execute without data, network, or credentials."""
    commands = [
        ("--help",),
        ("info",),
        ("version",),
        ("landman", "--help"),
        ("fieldecon", "--help"),
    ]

    for command in commands:
        result = _run_cli(*command)
        assert result.returncode == 0, (
            command,
            result.stdout[-500:],
            result.stderr[-500:],
        )


def test_info_lists_all_registered_public_subapps():
    """The CLI's own module list should match the registered public sub-apps."""
    result = _run_cli("info")

    assert result.returncode == 0, result.stderr
    for subapp in (
        "bsee",
        "dashboard",
        "eia",
        "marine-safety",
        "fieldecon",
        "lower-tertiary",
        "forecast",
        "sodir",
        "metocean",
        "ndbc",
        "texas-rrc",
        "canada",
        "mexico-cnh",
        "landman",
        "lng-terminals",
        "safety-analysis",
    ):
        assert subapp in result.stdout


def test_missing_console_script_is_reported(monkeypatch, tmp_path):
    """A missing script must fail, not fall back to another command on PATH."""
    monkeypatch.setattr(sysconfig, "get_path", lambda name: str(tmp_path))

    with pytest.raises(AssertionError, match="is not installed"):
        _cli_command()
