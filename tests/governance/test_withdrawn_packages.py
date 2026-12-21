"""A package withdrawn from PyPI for a security fault must not return.

uv refuses a withdrawn ("yanked") release in a new resolution, so one in the
dependency tree breaks the documented installation (README.md, docs/CLI.md).
"""

from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WITHDRAWN = "wkhtmltopdf"


def _load(name: str) -> dict:
    return tomllib.loads((ROOT / name).read_text(encoding="utf-8"))


def test_lock_does_not_install_the_withdrawn_package():
    packages = _load("uv.lock")["package"]
    assert WITHDRAWN not in {package["name"] for package in packages}
    needed = {d["name"] for p in packages for d in p.get("dependencies", [])}
    assert WITHDRAWN not in needed


def test_both_uv_settings_files_carry_the_same_override():
    """`uv lock` reads pyproject.toml; `uv pip` reads uv.toml."""
    project = _load("pyproject.toml")["tool"]["uv"]["override-dependencies"]
    assert project == _load("uv.toml")["override-dependencies"]
    assert any(line.startswith(WITHDRAWN) for line in project)
