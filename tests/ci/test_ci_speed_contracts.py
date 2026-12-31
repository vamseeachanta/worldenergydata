"""Contracts for the PR-speed changes (batch c132): lint targets, the domain
venv cache, shard overlap and shallow checkouts. The PR title limit
went with the title check (batch c146)."""

from __future__ import annotations

import random
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from tests.workflows.test_ci_triggers import _evaluate_expression

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
sys.path.insert(0, str(ROOT / "scripts" / "ci"))

import select_lint_targets as lint  # noqa: E402
import select_test_targets as selector  # noqa: E402


def _workflow(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


# ------------------------------------------------------------- lint targets --


def _touch(root: Path, *paths: str) -> None:
    for path in paths:
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("x = 1\n", encoding="utf-8")


def test_lint_checks_only_changed_python_under_the_linted_trees(tmp_path):
    _touch(tmp_path, "src/a.py", "src/b.pyi", "tests/test_c.py", "scripts/d.py")
    changed = ["src/a.py", "src/b.pyi", "tests/test_c.py", "scripts/d.py", "README.md"]
    result = lint.select(changed + ["src/gone.py"], set(), tmp_path)
    assert result == {
        "mode": "changed",
        "format": ["src/a.py", "src/b.pyi", "tests/test_c.py"],
        "flake8": ["src/a.py", "src/b.pyi"],
    }


def test_flake8_checks_black_exclusions_and_tracked_ignored_files(tmp_path):
    paths = ["src/build/a.py", "src/_build/rates.py", "src/ignored.py"]
    changed = paths + ["tests/.venv/b.py", "src/.venv/c.py"]
    _touch(tmp_path, *changed)
    result = lint.select(changed, {"src/ignored.py"}, tmp_path)
    assert result == {"mode": "changed", "format": [], "flake8": paths}


def test_flake8_applies_its_own_exclusions(tmp_path):
    paths = ["src/__pycache__/a.py", "src/demo.egg-info/b.py"]
    _touch(tmp_path, *paths)
    assert lint.select(paths, set(), tmp_path)["flake8"] == []


@pytest.mark.parametrize("path", sorted(lint.FULL_LINT_PATHS))
def test_lint_config_or_version_changes_lint_the_full_tree(tmp_path, path):
    _touch(tmp_path, "src/a.py")
    assert lint.select(["src/a.py", path], set(), tmp_path)["mode"] == "full"


def test_wide_changes_lint_the_full_tree(tmp_path):
    paths = [f"src/m{i}.py" for i in range(lint.MAX_CHANGED + 1)]
    _touch(tmp_path, *paths)
    assert lint.select(paths, set(), tmp_path)["mode"] == "full"
    assert lint.select(paths[:-1], set(), tmp_path)["mode"] == "changed"


def test_lint_selector_cli_writes_nul_lists(tmp_path):
    _touch(tmp_path, "src/a b.py", "tests/t.py")
    changed = tmp_path / "changed.txt"
    changed.write_bytes(b"src/a b.py\0tests/t.py\0")
    out = tmp_path / "out"
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/ci/select_lint_targets.py"),
            "--files-from",
            str(changed),
            "--out-dir",
            str(out),
            "--root",
            str(tmp_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "mode=changed" in result.stdout.splitlines()
    assert (out / "format.lst").read_text() == "src/a b.py\0tests/t.py\0"
    assert (out / "flake8.lst").read_text() == "src/a b.py\0"


def test_lint_step_is_full_on_pushes_and_selects_on_pull_requests():
    lint_job = _workflow("ci.yml")["jobs"]["lint"]
    step = next(
        s for s in lint_job["steps"] if s.get("name", "").startswith("Run Black")
    )
    assert step["env"]["MERGE_TIP"] == "${{ steps.local_merge.outputs.tip }}"
    run = step["run"]
    assert "mode=full" in run
    assert 'if [ -n "$MERGE_TIP" ]' in run
    # Full mode keeps the original commands.
    assert 'uvx "${py[@]}" "black==$black" --check --diff src/ tests/' in run
    assert 'uvx "${py[@]}" "isort==$isort" --check-only --diff src/ tests/' in run
    assert "--filter-files" in run
    assert '*) echo "::error::Unknown lint mode' in run
    # The selector is itself a lint input.
    assert "scripts/ci/select_lint_targets.py" in lint.FULL_LINT_PATHS
    assert ".github/workflows/ci.yml" in lint.FULL_LINT_PATHS


# --------------------------------------------------------- domain venv cache --

DOMAIN = _workflow("domain-matrix.yml")


def _step(job: str, step_id: str) -> dict:
    return next(s for s in DOMAIN["jobs"][job]["steps"] if s.get("id") == step_id)


def _strip(expression: str) -> str:
    return expression.strip().removeprefix("${{").removesuffix("}}").strip()


def test_ci_enables_the_venv_cache_and_both_test_jobs_share_it():
    assert _workflow("ci.yml")["jobs"]["domain-tests"]["with"]["venv-cache"] is True
    inputs = DOMAIN[True]["workflow_call"]["inputs"]
    assert inputs["venv-cache"]["default"] is False
    for job in ("early", "test-domain"):
        ids = [s.get("id") for s in DOMAIN["jobs"][job]["steps"]]
        assert ids.index("venv-key") < ids.index("venv") < ids.index("install")
        names = [s.get("name") for s in DOMAIN["jobs"][job]["steps"]]
        assert names.index("Restore the uv cache") == ids.index("venv") + 1
        names = [s.get("name") for s in DOMAIN["jobs"][job]["steps"]]
        assert names[-1] == "Save the test environment"
    assert _step("early", "venv") == _step("test-domain", "venv")


def _setup_uv(name: str) -> dict:
    return next(
        s for s in DOMAIN["jobs"]["test-domain"]["steps"] if s.get("name") == name
    )


@pytest.mark.parametrize("venv_cache", [True, False])
@pytest.mark.parametrize("hit", ["true", "false", ""])
@pytest.mark.parametrize("environment", ["github-hosted", "self-hosted"])
def test_uv_cache_is_fetched_once_and_only_when_needed(venv_cache, hit, environment):
    """A venv hit skips the uv cache; every other case restores it as before."""
    first, second = _setup_uv("Install uv"), _setup_uv("Restore the uv cache")
    assert {k: v for k, v in first["with"].items() if "cache" not in k} == {
        k: v for k, v in second["with"].items() if "cache" not in k
    }
    assert first["with"]["cache-suffix"] == second["with"]["cache-suffix"] == "test"
    context = {"runner.environment": environment}
    key = "k" if venv_cache and environment != "self-hosted" else ""
    flag = "True" if venv_cache else "False"

    def value(step, option):
        return _evaluate_expression(
            _strip(step["with"][option]).replace("inputs.venv-cache", flag), context
        )

    second_runs = _evaluate_expression(
        second["if"],
        {"steps.venv-key.outputs.key": key, "steps.venv.outputs.cache-hit": hit},
    )
    restores = [value(first, "restore-cache")]
    if second_runs:
        restores.append(value(second, "restore-cache"))
    hosted = environment != "self-hosted"
    expected = 1 if hosted and not (key and hit == "true") else 0
    assert sum(map(bool, restores)) == expected
    assert value(first, "save-cache") == value(first, "restore-cache")


def test_venv_key_runs_only_on_hosted_runners_with_a_shard():
    condition = _step("test-domain", "venv-key")["if"].replace(
        "inputs.venv-cache", "True"
    )
    for env, name, entry, expected in [
        ("github-hosted", "ci", "", True),
        ("github-hosted", "", '{"name":"ci"}', True),
        ("github-hosted", "", "", False),
        ("self-hosted", "ci", "", False),
    ]:
        context = {
            "runner.environment": env,
            "matrix.name": name,
            "steps.partition.outputs.entry": entry,
        }
        assert bool(_evaluate_expression(condition, context)) is expected


def test_venv_key_covers_every_editable_install_input():
    run = _step("test-domain", "venv-key")["run"]
    for needle in (
        "uv python find",
        "uv.lock uv.toml",
        "**/pyproject.toml",
        "**/setup.py",
        "**/setup.cfg",
        "MANIFEST.in",
        "src/worldenergydata",
        "packages/*/src/worldenergydata/**",
        "--no-compile-bytecode",
    ):
        assert needle in run, needle
    restore = _step("test-domain", "venv")
    assert restore["uses"].startswith("actions/cache/restore@")
    assert restore["with"] == {
        "path": ".venv",
        "key": "${{ steps.venv-key.outputs.key }}",
    }


def test_venv_key_layout_lists_top_level_source_packages():
    run = _step("test-domain", "venv-key")["run"]
    sed = re.search(r"sed -nE '([^']+)'", run)[1]
    paths = "\n".join(
        [
            "src/worldenergydata/__init__.py",
            "src/worldenergydata/cli/main.py",
            "packages/worldenergydata-bsee/src/worldenergydata/hse/x/y.py",
        ]
    )
    out = subprocess.run(
        ["sed", "-nE", sed], input=paths, capture_output=True, text=True, check=True
    ).stdout.split("\n")
    assert out[:3] == [
        "layout src/worldenergydata/__init__.py",
        "layout src/worldenergydata/cli",
        "layout packages/worldenergydata-bsee/src/worldenergydata/hse",
    ]


@pytest.mark.parametrize(
    "hit,suffix",
    [("true", " --no-install-workspace --inexact"), ("false", ""), ("", "")],
)
def test_install_is_a_no_op_frozen_check_only_on_a_hit(hit, suffix):
    run = _step("test-domain", "install")["run"]
    head, expression = run.split("}}", 1)
    assert head == "${{ inputs.install-cmd "
    value = _evaluate_expression(
        _strip(expression), {"steps.venv.outputs.cache-hit": hit}
    )
    assert (value or "") == suffix


@pytest.mark.parametrize(
    "event,slot,index,hit,saves",
    [
        ("pull_request", 0, 0, "false", True),  # PR slot 0 on a miss
        ("pull_request", 0, 0, "true", False),  # never re-save a hit
        ("pull_request", 1, 1, "false", False),
        ("pull_request", None, 0, "false", False),  # PR remaining-matrix job
        ("push", None, 0, "false", True),  # first shard of a push
        ("push", None, 1, "false", False),
    ],
)
def test_one_job_per_run_saves_a_missed_environment(event, slot, index, hit, saves):
    step = next(
        s
        for s in DOMAIN["jobs"]["test-domain"]["steps"]
        if s.get("name") == "Save the test environment"
    )
    assert step["uses"].startswith("actions/cache/save@")
    condition = step["if"].replace("strategy.job-index", str(index))
    context = {
        "github.event_name": event,
        "matrix.slot": slot,
        "steps.install.outcome": "success",
        "steps.venv-key.outputs.key": "k",
        "steps.venv.outputs.cache-hit": hit,
    }
    assert bool(_evaluate_expression(condition, context)) is saves
    context["steps.install.outcome"] = "failure"
    assert not _evaluate_expression(condition, context)


# ------------------------------------------------------- checkouts and jobs --


def test_pull_request_discovery_uses_a_shallow_checkout():
    checkout = DOMAIN["jobs"]["discover"]["steps"][0]
    depth = _strip(checkout["with"]["fetch-depth"])
    assert _evaluate_expression(depth, {"github.event_name": "pull_request"}) == 1
    for event in ("push", "workflow_dispatch"):
        assert _evaluate_expression(depth, {"github.event_name": event}) == 0
    select = next(
        s for s in DOMAIN["jobs"]["discover"]["steps"] if s.get("id") == "sel"
    )
    assert 'git fetch --no-tags --quiet --depth=1 origin "$BASE_SHA"' in select["run"]
    assert '"$BASE_SHA"...HEAD' in select["run"]


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    ).stdout


def test_shallow_two_dot_diff_matches_the_full_history_three_dot_diff(tmp_path):
    """Hand check on a real merge: base..merge equals base...merge."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "ci@example.invalid")
    _git(repo, "config", "user.name", "ci")
    for name in ("a", "b"):
        (repo / name).write_text("0\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "base")
    base = _git(repo, "rev-parse", "HEAD").strip()
    _git(repo, "checkout", "-qb", "topic")
    (repo / "a").write_text("1\n")
    _git(repo, "commit", "-qam", "topic")
    _git(repo, "checkout", "-q", "main")
    (repo / "b").write_text("1\n")
    _git(repo, "commit", "-qam", "main moves")
    _git(repo, "merge", "-q", "--no-ff", "-m", "merge", "topic")
    three = _git(repo, "diff", "--no-renames", "--name-only", f"{base}...HEAD")
    two = _git(repo, "diff", "--no-renames", "--name-only", base, "HEAD")
    assert three == two == "a\nb\n"


def test_wheel_ownership_runs_only_when_wheel_inputs_change():
    paths = _workflow("wheel-ownership.yml")[True]["pull_request"]["paths"]
    for needed in (
        "src/**",
        "packages/**",
        "pyproject.toml",
        "uv.lock",
        "scripts/ci/check_wheel_*.py",
        "tests/unit/packaging/**",
        ".github/workflows/wheel-ownership.yml",
    ):
        assert needed in paths


def test_sensitive_files_job_also_reports_large_files():
    jobs = _workflow("pr-validation.yml")["jobs"]
    assert "file-size" not in jobs
    steps = jobs["sensitive-files"]["steps"]
    assert steps[0]["with"]["fetch-depth"] == 2
    large = next(s for s in steps if s.get("name") == "Check for large files")
    assert "::warning::" in large["run"] and "exit 1" not in large["run"]
    assert "HEAD^1 HEAD" in large["run"]


# ------------------------------------------------- no test runs in 2 shards --


def _overlaps(matrix: dict) -> list[tuple[str, str]]:
    targets = [t for e in matrix["include"] for t in e["targets"].split()]
    return [
        (a, b)
        for i, a in enumerate(targets)
        for b in targets[i + 1 :]
        if a == b or a.startswith(b + "/") or b.startswith(a + "/")
    ]


@pytest.mark.parametrize("fast", [False, True])
def test_audit_suite_covers_the_always_on_curation_test_once(fast):
    matrix = selector.to_matrix(
        ["tests/unit/audit/test_curation_report.py"], ROOT, fast=fast
    )
    targets = [t for shard in matrix["include"] for t in shard["targets"].split()]
    assert "tests/unit/audit" in targets
    assert not _overlaps(matrix)


def test_matrix_requires_relative_paths_directory_and_boolean_mode(tmp_path):
    import numpy as np

    invalid_values = (
        np.bool_(True),
        np.ma.masked,
        np.nan,
        None,
        np.int32(1),
        np.timedelta64(1, "s"),
        np.datetime64("2020-01-01"),
        1j,
        "../outside",
    )
    for invalid in invalid_values:
        with pytest.raises(ValueError, match="fast"):
            selector.to_matrix([], tmp_path, fast=invalid)
    for invalid in (True, *invalid_values):
        with pytest.raises(ValueError, match="changed"):
            selector.to_matrix(invalid, tmp_path)
        with pytest.raises(ValueError, match="changed"):
            selector.to_matrix([invalid], tmp_path)
        with pytest.raises(ValueError, match="root"):
            selector.to_matrix([], invalid)


def test_no_selected_test_path_runs_in_two_shards():
    """Slots, the remaining matrix and the PR gate never repeat a test path."""
    files = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "src", "packages", "tests", "scripts"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    rng = random.Random(132)
    # A small fixed sample keeps this under a second; the selector's own
    # suite covers the routing rules.
    samples = [[f] for f in rng.sample(files, 20)]
    samples += [rng.sample(files, 25) for _ in range(2)]
    samples.append(["tests/unit/bsee/test_" + "x.py", "tests/contracts/test_x.py"])
    for changed in samples:
        matrix = selector.to_matrix(changed, ROOT, fast=True)
        assert not _overlaps(matrix), changed
