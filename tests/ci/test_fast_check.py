"""scripts/ci/fast_check.sh runs Black and isort like CI's Lint step (batch c146).

Each test builds a throwaway repository with the real script and the real lint
selector, and fake ``uv``/``uvx`` executables that record what they were asked
to run, so no formatter is downloaded.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "ci" / "fast_check.sh"
SELECTOR = ROOT / "scripts" / "ci" / "select_lint_targets.py"

LOCK = """version = 1

[[package]]
name = "black"
version = "25.1.0"

[[package]]
name = "isort"
version = "6.0.1"
"""
# uv run --no-project --python 3.12 python ARGS -> python3 ARGS
FAKE_UV = """#!/usr/bin/env bash
if [[ " $* " == *" pytest "* ]]; then
  echo "pytest nightly=$WED_NIGHTLY fast=$WED_FAST_GATE"
  exit 0
fi
while [ $# -gt 0 ] && [ "$1" != python ]; do shift; done
shift
exec python3 "$@"
"""
# uvx --python 3.12 TOOL==V ARGS: log the call; fail when a file says BAD.
FAKE_UVX = """#!/usr/bin/env bash
shift 2
tool="$1"; shift
echo "$tool $*" >> "$FAKE_LOG"
for arg in "$@"; do
  if [ -f "$arg" ] && grep -q BAD "$arg"; then exit 1; fi
done
exit 0
"""


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def _executable(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "scripts" / "ci").mkdir(parents=True)
    (repo / "src").mkdir()
    shutil.copy(SCRIPT, repo / "scripts" / "ci" / "fast_check.sh")
    shutil.copy(SELECTOR, repo / "scripts" / "ci" / "select_lint_targets.py")
    _executable(repo / "scripts" / "test_changed.sh", 'echo "tests ran: $*"\n')
    (repo / "uv.lock").write_text(LOCK, encoding="utf-8")
    (repo / "src" / "old.py").write_text("x = 1\n", encoding="utf-8")
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base")
    _git(repo, "branch", "base")
    return repo


def _run(repo: Path, *args: str) -> tuple[subprocess.CompletedProcess, list[str]]:
    bin_dir = repo.parent / "bin"
    bin_dir.mkdir(exist_ok=True)
    _executable(bin_dir / "uv", FAKE_UV)
    _executable(bin_dir / "uvx", FAKE_UVX)
    log = repo.parent / "calls.log"
    log.unlink(missing_ok=True)
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "FAKE_LOG": str(log),
    }
    result = subprocess.run(
        ["bash", "scripts/ci/fast_check.sh", *args],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
    )
    calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return result, calls


def test_checks_only_changed_files_at_the_locked_versions(repo: Path) -> None:
    (repo / "src" / "new.py").write_text("y = 2\n", encoding="utf-8")
    (repo / "README.md").write_text("docs\n", encoding="utf-8")
    result, calls = _run(repo, "--format-only", "base")
    assert result.returncode == 0, result.stderr
    assert "black 25.1.0, isort 6.0.1" in result.stdout
    assert calls == [
        "black==25.1.0 --check --diff src/new.py",
        "isort==6.0.1 --check-only --diff --filter-files src/new.py",
    ]


def test_unformatted_change_fails_but_tests_still_run(repo: Path) -> None:
    (repo / "src" / "new.py").write_text("BAD = 1\n", encoding="utf-8")
    result, _ = _run(repo, "base")
    assert result.returncode == 1
    assert "formatting FAILED" in result.stderr
    assert "tests ran: --base base" in result.stdout


def test_clean_change_runs_the_pr_gate_tests(repo: Path) -> None:
    (repo / "src" / "new.py").write_text("y = 2\n", encoding="utf-8")
    result, _ = _run(repo, "base")
    assert result.returncode == 0, result.stderr
    assert "tests ran: --base base" in result.stdout


def test_lock_or_config_change_formats_the_whole_tree(repo: Path) -> None:
    (repo / "uv.lock").write_text(LOCK + "\n", encoding="utf-8")
    result, calls = _run(repo, "--format-only", "base")
    assert result.returncode == 0, result.stderr
    assert calls == [
        "black==25.1.0 --check --diff src/ tests/",
        "isort==6.0.1 --check-only --diff src/ tests/",
    ]


def test_no_python_change_runs_no_formatter(repo: Path) -> None:
    (repo / "README.md").write_text("docs\n", encoding="utf-8")
    result, calls = _run(repo, "--format-only", "base")
    assert result.returncode == 0 and calls == []


def test_ci_lint_reads_the_same_versions_and_selection() -> None:
    """fast_check.sh mirrors the CI step it predicts."""
    steps = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"][
        "lint"
    ]["steps"]
    lint = next(s["run"] for s in steps if s.get("name", "").startswith("Run Black"))
    local = SCRIPT.read_text(encoding="utf-8")
    for shared in (
        'tomllib.load(open("uv.lock", "rb"))["package"]',
        "scripts/ci/select_lint_targets.py",
        '"black==$black" --check --diff',
        '"isort==$isort" --check-only --diff --filter-files',
    ):
        assert shared in lint, shared
    for shared in (
        'tomllib.load(open("uv.lock", "rb"))["package"]',
        "scripts/ci/select_lint_targets.py",
        '"black==$black"',
        '"isort==$isort"',
        "--check-only --diff --filter-files",
    ):
        assert shared in local, shared


def _run_changed(repo: Path, *args: str) -> subprocess.CompletedProcess:
    """Run the real selection script and record both pytest environments."""
    bin_dir = repo.parent / "bin"
    bin_dir.mkdir()
    _executable(bin_dir / "uv", FAKE_UV)
    return subprocess.run(
        ["bash", str(ROOT / "scripts/test_changed.sh"), "--base", "base", *args],
        cwd=repo,
        env={
            **os.environ,
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "WED_FAST_GATE": "1",
        },
        capture_output=True,
        text=True,
    )


def test_changed_rejects_missing_merge_base(repo: Path) -> None:
    _git(
        repo,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@t",
        "commit",
        "--allow-empty",
        "-qm",
        "tip",
    )
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo)
    (repo / ".git/shallow").write_bytes(head)
    result = _run_changed(repo)
    assert result.returncode == 2, result.stdout
    assert "nothing to run" not in result.stdout


@pytest.mark.parametrize("args", [(), ("--dry-run",)])
def test_changed_selector_failure_is_fatal_even_with_smoke(repo: Path, args) -> None:
    (repo / "scripts/ci/select_test_targets.py").write_text(
        'raise RuntimeError("selection failed")\n', encoding="utf-8"
    )
    (repo / "tests/unit/core").mkdir(parents=True)
    result = _run_changed(repo, *args)
    assert "selection failed" in result.stderr
    assert "tests/unit/core" in result.stdout
    assert result.stdout.count("pytest nightly=") == (0 if args else 1)
    assert result.returncode == 2, result.stdout


def test_changed_all_clears_fast_gate_for_both_runs(repo: Path) -> None:
    (repo / "tests/unit").mkdir(parents=True)
    result = _run_changed(repo, "--all")
    assert result.returncode == 0, result.stderr
    assert result.stdout.count("pytest nightly=1 fast=\n") == 2
