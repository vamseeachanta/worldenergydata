"""scripts/ci/fast_check.sh runs Black and isort like CI's Lint step (batch c146).

Throwaway repositories use the real shell scripts. A stand-in for uvx logs
formatter calls, while the uv stand-in runs Python and pytest locally.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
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

[[package]]
name = "flake8"
version = "7.4.1"
"""
# Forward the script's Python and pytest commands to the test interpreter.
FAKE_UV = """#!/usr/bin/env bash
while [ $# -gt 0 ]; do
  case "$1" in
    python) shift; exec "${TEST_PYTHON:-python3}" "$@" ;;
    pytest) shift; exec "$TEST_PYTHON" -m pytest "$@" ;;
  esac
  shift
done
exit 1
"""
# Only the miniature repository's tests run, including in --all mode.
PROBE = """import os

def test_record_environment(worker_id):
    with open(os.environ["PROBE_LOG"], "a", encoding="utf-8") as log:
        print(os.path.basename(__file__), worker_id,
              os.environ.get("WED_NIGHTLY"), os.environ.get("WED_FAST_GATE"), file=log)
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
    (repo / ".flake8").touch()
    (repo / "src" / "old.py").write_text("x = 1\n", encoding="utf-8")
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base")
    _git(repo, "branch", "base")
    return repo


def _run(
    repo: Path, *args: str, ci=False
) -> tuple[subprocess.CompletedProcess, list[str]]:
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
    command = ["bash", "scripts/ci/fast_check.sh", *args]
    if ci:
        steps = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"][
            "lint"
        ]["steps"]
        lint = next(
            s["run"] for s in steps if s.get("name", "").startswith("Run Black")
        )
        env.update(
            MERGE_TIP="base",
            RUNNER_TEMP=str(repo.parent),
            PYTHON_VERSION_DEFAULT="3.12",
        )
        command = ["bash", "-c", lint]
    result = subprocess.run(
        command,
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
    )
    calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return result, calls


@pytest.mark.parametrize("ci", [True, False])
def test_deleted_config_selects_full_lint(repo, ci):
    _git(repo, "rm", ".flake8")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "delete")
    result, calls = _run(repo, "--format-only", "base", ci=ci)
    assert result.returncode == 0, result.stderr
    assert "black==25.1.0 --check --diff src/ tests/" in calls


@pytest.mark.parametrize("ci", [True, False])
def test_git_preserves_non_ascii_lint_paths(repo, ci):
    (repo / "src/café.py").write_text("import os\n", encoding="utf-8")
    _git(repo, "add", "src/café.py")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "add")
    result, calls = _run(repo, "--format-only", "base", ci=ci)
    assert result.returncode == 0, result.stderr
    assert "black==25.1.0 --check --diff src/café.py" in calls
    if ci:
        assert any(
            c.startswith("flake8==") and c.endswith(" src/café.py") for c in calls
        )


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
            "TEST_PYTHON": sys.executable,
            "PROBE_LOG": str(repo.parent / "pytest.log"),
            "PYTEST_ADDOPTS": "",
            "PYTEST_XDIST_AUTO_NUM_WORKERS": "1",
            "WED_NIGHTLY": "0",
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
    _git(repo, "rev-parse", "--verify", "base^{commit}")
    assert (
        subprocess.run(["git", "merge-base", "base", "HEAD"], cwd=repo).returncode == 1
    )
    result = _run_changed(repo)
    assert result.returncode == 2, result.stdout
    assert "could not list changes against base" in result.stderr
    assert "nothing to run" not in result.stdout


@pytest.mark.parametrize(
    "args",
    [
        pytest.param((), marks=pytest.mark.slow, id="smoke"),
        pytest.param(("--dry-run",), id="dry-run"),
    ],
)
def test_changed_selector_failure_is_fatal_even_with_smoke(repo: Path, args) -> None:
    (repo / "scripts/ci/select_test_targets.py").write_text(
        'raise RuntimeError("selection failed")\n', encoding="utf-8"
    )
    core = repo / "tests/unit/core"
    core.mkdir(parents=True)
    (core / "test_smoke.py").write_text(PROBE, encoding="utf-8")
    result = _run_changed(repo, *args)
    assert "selection failed" in result.stderr
    assert "xdist targets (fallback):" in result.stdout
    assert "tests/unit/core" in result.stdout
    log = repo.parent / "pytest.log"
    if args:
        assert not log.exists()
        assert "+ WED_FAST_GATE=" not in result.stdout
    else:
        assert log.read_text(encoding="utf-8").splitlines() == ["test_smoke.py gw0 0 1"]
    assert result.returncode == 2, result.stdout


@pytest.mark.slow
def test_changed_all_clears_fast_gate_for_both_runs(repo: Path) -> None:
    for target in ("unit", "integration", "performance"):
        (repo / "tests" / target).mkdir(parents=True)
    for target in ("unit", "integration"):
        probe = repo / "tests" / target / f"test_{target}.py"
        probe.write_text(PROBE, encoding="utf-8")
    result = _run_changed(repo, "--all")
    assert result.returncode == 0, result.stdout + result.stderr
    log = repo.parent / "pytest.log"
    assert log.read_text(encoding="utf-8").splitlines() == [
        "test_unit.py gw0 1 None",
        "test_integration.py master 1 None",
    ]
