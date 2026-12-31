"""Choose the files the PR lint step checks (stdlib only).

Black, isort and flake8 judge each file on its own, so on a pull request the
changed Python files under the linted trees give the same verdict as the whole
tree, unless something that changes the verdict for every file changed too:
the tool versions (uv.lock), their configuration or this selection itself.
Then, or when many files changed, the full tree is linted as before.

Output (key=value lines for $GITHUB_OUTPUT): ``mode`` is ``full``, ``changed``
or ``none``. In ``changed`` mode the NUL-separated file lists are written to
``--out-dir`` as ``format.lst`` (Black and isort: src/ and tests/) and
``flake8.lst`` (flake8: src/).
"""

from __future__ import annotations

import argparse
import os
import re
from pathlib import Path

# A change to any of these can change the lint verdict of an unchanged file.
FULL_LINT_PATHS = frozenset(
    {
        "pyproject.toml",
        "uv.lock",
        "uv.toml",
        ".flake8",
        "setup.cfg",
        "tox.ini",
        ".isort.cfg",
        ".github/workflows/ci.yml",
        "scripts/ci/select_lint_targets.py",
    }
)
# Above this many changed Python files the full tree is about as fast.
MAX_CHANGED = 300
FORMAT_ROOTS = ("src/", "tests/")
FLAKE8_ROOTS = ("src/",)
# Black's default --exclude, which a full-tree run applies while discovering
# files; explicitly named files skip it, so it is applied here instead.
BLACK_DEFAULT_EXCLUDE = re.compile(
    r"/(\.direnv|\.eggs|\.git|\.hg|\.ipynb_checkpoints|\.mypy_cache|\.nox"
    r"|\.pytest_cache|\.ruff_cache|\.tox|\.svn|\.venv|\.vscode|__pypackages__"
    r"|_build|buck-out|build|dist|venv)/"
)


# Match the directory exclusions passed to flake8 in ci.yml.
FLAKE8_EXCLUDE = re.compile(r"/(__pycache__|[^/]*\.egg-info|\.git|\.venv)/")


def select(changed: list[str], ignored: set[str], root: Path) -> dict:
    """Return ``{"mode", "format", "flake8"}`` for the changed paths."""
    if any(path in FULL_LINT_PATHS for path in changed):
        return {"mode": "full", "format": [], "flake8": []}
    present = [
        path
        for path in dict.fromkeys(changed)
        if path.endswith((".py", ".pyi")) and (root / path).is_file()
    ]
    formatted = [
        p
        for p in present
        if p.startswith(FORMAT_ROOTS)
        and p not in ignored
        and not BLACK_DEFAULT_EXCLUDE.search(p)
    ]
    flake8 = [
        p
        for p in present
        if p.startswith(FLAKE8_ROOTS) and not FLAKE8_EXCLUDE.search(p)
    ]
    if len(set(formatted).union(flake8)) > MAX_CHANGED:
        return {"mode": "full", "format": [], "flake8": []}
    return {
        "mode": "changed" if formatted or flake8 else "none",
        "format": formatted,
        "flake8": flake8,
    }


def _paths(path: str | None) -> list[str]:
    if not path:
        return []
    return [os.fsdecode(p) for p in Path(path).read_bytes().split(b"\0") if p]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--files-from", required=True, help="NUL-separated changed paths"
    )
    parser.add_argument(
        "--ignored-from", help="NUL-separated tracked but git-ignored paths"
    )
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--root", default=".", type=Path)
    args = parser.parse_args(argv)
    result = select(_paths(args.files_from), set(_paths(args.ignored_from)), args.root)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for name in ("format", "flake8"):
        text = "".join(path + "\0" for path in result[name])
        (args.out_dir / f"{name}.lst").write_bytes(os.fsencode(text))
    print(f"mode={result['mode']}")
    print(f"format-count={len(result['format'])}")
    print(f"flake8-count={len(result['flake8'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
