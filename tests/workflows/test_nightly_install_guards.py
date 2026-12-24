"""Guards for the two install faults that broke the 24 Dec 2026 nightly run.

1. ``mkdocs build --strict`` died with ``Highlight.__init__() missing 1
   required positional argument: 'md'``: the lock paired
   pymdown-extensions 14 with mkdocstrings 1.0.6, which predates that API.
   mkdocstrings 1.0.8 builds the site cleanly against it.
2. ``uv sync`` failed with ``Python startup timed out (60s)`` while
   bytecode-compiling on a busy runner; uv's default 60 s budget is too
   short there, so the nightly workflow sets a longer one.
"""

import tomllib
from pathlib import Path

import pytest
import yaml
from packaging.markers import Marker, default_environment
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[2]
FULL_RUN_WORKFLOW = ROOT / ".github/workflows/main-full-run.yml"
UV_LOCK = ROOT / "uv.lock"

# uv's built-in bytecode-compile timeout, in seconds.
UV_DEFAULT_COMPILE_TIMEOUT_S = 60
# First mkdocstrings release that builds against pymdown-extensions 14.
MKDOCSTRINGS_FOR_PYMDOWN_14 = Version("1.0.8")


def _locked_version(name: str, python: str) -> Version | None:
    """Version of ``name`` that uv.lock installs on Linux for ``python``."""
    env = default_environment() | {
        "python_full_version": python,
        "python_version": ".".join(python.split(".")[:2]),
    }
    lock = tomllib.loads(UV_LOCK.read_text(encoding="utf-8"))
    for package in lock["package"]:
        if package["name"] != name:
            continue
        markers = package.get("resolution-markers", [])
        if not markers or any(Marker(m).evaluate(env) for m in markers):
            return Version(package["version"])
    return None


def test_nightly_allows_slow_bytecode_compile() -> None:
    """Every nightly job inherits a compile timeout above uv's 60 s default."""
    workflow = yaml.safe_load(FULL_RUN_WORKFLOW.read_text(encoding="utf-8"))
    value = str(workflow["env"].get("UV_COMPILE_BYTECODE_TIMEOUT", ""))
    assert value.isdigit(), f"timeout must be whole seconds, got {value!r}"
    assert int(value) > UV_DEFAULT_COMPILE_TIMEOUT_S


# 3.12 is the docs job's interpreter; the others cover each lock fork edge.
@pytest.mark.parametrize("python", ["3.10.12", "3.11.0", "3.11.5", "3.12.8", "3.13.1"])
def test_locked_mkdocstrings_matches_locked_pymdown_extensions(python: str) -> None:
    """Where the lock installs pymdown-extensions 14, mkdocstrings is >= 1.0.8."""
    pymdown = _locked_version("pymdown-extensions", python)
    mkdocstrings = _locked_version("mkdocstrings", python)
    assert pymdown and mkdocstrings, "docs tools missing from uv.lock"
    if pymdown >= Version("14"):
        assert mkdocstrings >= MKDOCSTRINGS_FOR_PYMDOWN_14, (python, mkdocstrings)
