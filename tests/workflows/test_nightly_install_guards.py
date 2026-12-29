"""Guards for the two install faults that broke the 24 Dec 2026 nightly run.

1. ``mkdocs build --strict`` died with ``Highlight.__init__() missing 1
   required positional argument: 'md'``: the lock paired
   pymdown-extensions 14 with mkdocstrings 1.0.6. The ``md`` argument of
   ``pymdownx.highlight.Highlight`` arrived in pymdown-extensions 12.2 (12.1
   lacks it), and mkdocstrings 1.0.7 is the first release that passes it
   ("Support pymdownx 12.2", commit ff510f2). So any pymdown-extensions
   >= 12.2 needs mkdocstrings >= 1.0.7; pyproject pins 1.0.8 on Python 3.11+.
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
# First pymdown-extensions release whose Highlight.__init__ requires ``md``.
PYMDOWN_HIGHLIGHT_MD = Version("12.2")
# First mkdocstrings release that passes ``md`` to Highlight.
MKDOCSTRINGS_FOR_HIGHLIGHT_MD = Version("1.0.7")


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


# 3.12 is the docs job's interpreter; the others cover each lock fork edge
# (< 3.11, 3.11.0-3.11.4 and >= 3.11.5).
@pytest.mark.parametrize(
    "python", ["3.10.12", "3.11.0", "3.11.4", "3.11.5", "3.12.8", "3.13.1"]
)
def test_locked_mkdocstrings_matches_locked_pymdown_extensions(python: str) -> None:
    """Where the lock installs pymdown-extensions >= 12.2, mkdocstrings is >= 1.0.7."""
    pymdown = _locked_version("pymdown-extensions", python)
    mkdocstrings = _locked_version("mkdocstrings", python)
    assert pymdown and mkdocstrings, "docs tools missing from uv.lock"
    if pymdown >= PYMDOWN_HIGHLIGHT_MD:
        assert mkdocstrings >= MKDOCSTRINGS_FOR_HIGHLIGHT_MD, (
            python,
            pymdown,
            mkdocstrings,
        )


def _package(name: str, version: str, markers: list[str] | None = None) -> str:
    text = f'[[package]]\nname = "{name}"\nversion = "{version}"\n'
    if markers:
        text += "resolution-markers = [\n"
        text += "".join(f'    "{m}",\n' for m in markers) + "]\n"
    return text + "\n"


# The docs entries of uv.lock before #2664 (base c5bfef037), markers verbatim.
PRE_2664_DOCS_LOCK = (
    _package("mkdocstrings", "1.0.6")
    + _package(
        "pymdown-extensions",
        "10.21",
        [
            "python_full_version < '3.11' and platform_machine == 'ARM64'"
            " and sys_platform == 'win32'",
            "python_full_version < '3.11' and (platform_machine != 'ARM64'"
            " or sys_platform != 'win32')",
        ],
    )
    + _package(
        "pymdown-extensions",
        "12.3",
        ["python_full_version >= '3.11' and python_full_version < '3.11.5'"],
    )
    + _package(
        "pymdown-extensions",
        "14.0.1",
        [
            "python_full_version >= '3.15'",
            "python_full_version >= '3.13' and python_full_version < '3.15'",
            "python_full_version == '3.12.*'",
            "python_full_version >= '3.11.5' and python_full_version < '3.12'",
        ],
    )
)


@pytest.fixture
def fake_lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Point the guard at a uv.lock written from ``text``."""

    def write(text: str) -> None:
        path = tmp_path / "uv.lock"
        path.write_text(text, encoding="utf-8")
        monkeypatch.setitem(globals(), "UV_LOCK", path)

    return write


@pytest.mark.parametrize("python", ["3.11", "3.11.0", "3.11.4", "3.11.5", "3.12.8"])
def test_guard_rejects_pre_2664_lock(fake_lock, python: str) -> None:
    """The broken pre-#2664 lock fails the guard on both 3.11+ forks."""
    fake_lock(PRE_2664_DOCS_LOCK)
    with pytest.raises(AssertionError):
        test_locked_mkdocstrings_matches_locked_pymdown_extensions(python)


@pytest.mark.parametrize("python", ["3.10.0", "3.10.12"])
def test_guard_accepts_pre_2664_lock_below_3_11(fake_lock, python: str) -> None:
    """pymdown-extensions 10.21 has no ``md`` argument, so 1.0.6 works there."""
    fake_lock(PRE_2664_DOCS_LOCK)
    test_locked_mkdocstrings_matches_locked_pymdown_extensions(python)


@pytest.mark.parametrize(
    ("pymdown", "mkdocstrings", "broken"),
    [
        ("12.1", "1.0.6", False),  # last pymdown without ``md``
        ("12.2", "1.0.6", True),  # first pymdown with ``md``
        ("12.2", "1.0.7", False),  # first mkdocstrings that passes ``md``
        ("12.3", "1.0.6", True),
        ("14.0.1", "1.0.6", True),
        ("14.0.1", "1.0.7", False),
        ("14.0.1", "1.0.8", False),
    ],
)
def test_guard_threshold_edges(
    fake_lock, pymdown: str, mkdocstrings: str, broken: bool
) -> None:
    """The guard flags exactly the pairs where Highlight needs ``md`` and gets none."""
    fake_lock(
        _package("pymdown-extensions", pymdown) + _package("mkdocstrings", mkdocstrings)
    )
    if broken:
        with pytest.raises(AssertionError):
            test_locked_mkdocstrings_matches_locked_pymdown_extensions("3.12.8")
    else:
        test_locked_mkdocstrings_matches_locked_pymdown_extensions("3.12.8")


def test_guard_fails_when_docs_tool_missing(fake_lock) -> None:
    """A lock without mkdocstrings fails with a clear message, not a TypeError."""
    fake_lock(_package("pymdown-extensions", "14.0.1"))
    with pytest.raises(AssertionError, match="docs tools missing"):
        test_locked_mkdocstrings_matches_locked_pymdown_extensions("3.12.8")
