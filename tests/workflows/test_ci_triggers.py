"""Keep pull request CI available for every target branch."""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from functools import cache
from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github/workflows"
CI_WORKFLOW = WORKFLOWS / "ci.yml"
FULL_RUN_WORKFLOW = WORKFLOWS / "main-full-run.yml"


@cache
def _load_workflow() -> dict:
    """Read the workflow with the YAML 1.1 event-key conversion handled."""
    return yaml.safe_load(CI_WORKFLOW.read_text(encoding="utf-8"))


def test_pull_request_has_no_branch_filters() -> None:
    """Stacked pull requests receive the same workflow as default-base PRs."""
    workflow = _load_workflow()
    events = workflow["on"] if "on" in workflow else workflow[True]
    assert "pull_request" in events
    pull_request = events["pull_request"]
    assert pull_request is None or isinstance(pull_request, dict)
    filters = pull_request or {}
    assert "branches" not in filters
    assert "branches-ignore" not in filters


def test_push_branch_filter_is_unchanged() -> None:
    """Feature pushes do not duplicate pull request runs."""
    workflow = _load_workflow()
    events = workflow["on"] if "on" in workflow else workflow[True]
    assert events["push"]["branches"] == ["main", "develop"]


def test_required_pull_request_check_name_is_unchanged() -> None:
    """The aggregate keeps the name required by branch protection."""
    assert _render(_load_workflow()["jobs"]["pr-gate"]["name"], {}) == "Test (PR gate)"


def _evaluate_expression(expression: str, context: dict) -> object:
    """Evaluate the workflow's Boolean and JSON/property expression subset."""
    import ast

    expression = re.sub(
        r"(?:github|needs|runner)\.[\w.-]+",
        lambda match: repr(context.get(match[0])),
        expression,
    )
    expression = expression.replace("&&", " and ").replace("||", " or ")
    expression = re.sub(r"\bnull\b", "None", expression)
    expression = re.sub(r"!(?!=)", " not ", expression).strip()

    def evaluate(node):
        """Interpret only literals, comparisons and Boolean operators."""
        if isinstance(node, (ast.Constant, ast.Dict)):
            return ast.literal_eval(node)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id == "format":
                template, *values = (evaluate(arg) for arg in node.args)
                return template.format(*values)
            if node.func.id == "cancelled" and not node.args:
                return False
            assert node.func.id == "fromJSON" and len(node.args) == 1
            return json.loads(evaluate(node.args[0]))
        if isinstance(node, (ast.Subscript, ast.Attribute)):
            value = evaluate(node.value)
            key = evaluate(node.slice) if isinstance(node, ast.Subscript) else node.attr
            return value.get(key) if isinstance(value, dict) else None
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return not evaluate(node.operand)
        if isinstance(node, ast.Compare):
            left, right = evaluate(node.left), evaluate(node.comparators[0])
            return (
                left != right if isinstance(node.ops[0], ast.NotEq) else left == right
            )
        if isinstance(node, ast.BoolOp):
            value = evaluate(node.values[0])
            for operand in node.values[1:]:
                if isinstance(node.op, ast.And):
                    value = value and evaluate(operand)
                else:
                    value = value or evaluate(operand)
            return value
        raise AssertionError(ast.dump(node))

    return evaluate(ast.parse(expression, mode="eval").body)


def _render(template: str, context: dict) -> str:
    """Interpolate Actions expressions in job names and concurrency groups."""
    return re.sub(
        r"\$\{\{(.*?)\}\}",
        lambda match: str(_evaluate_expression(match[1], context)),
        template,
    )


def _concurrency(
    event: str,
    ref: str,
    run_id: int,
    action: str = "opened",
    base_change: object = None,
) -> tuple[str, bool]:
    """Render the configured group and cancellation expression for a run."""
    concurrency = _load_workflow()["concurrency"]
    context = {
        "github.workflow": "CI",
        "github.event_name": event,
        "github.ref": ref,
        "github.run_id": run_id,
        "github.event.action": action,
        "github.run_attempt": "1",
        "github.event.changes.title": {"from": "previous"},
        "github.event.changes.base": base_change,
    }
    group = _render(concurrency["group"], context)
    cancel = concurrency["cancel-in-progress"]
    if isinstance(cancel, str):
        cancel = _evaluate_expression(
            cancel.removeprefix("${{").removesuffix("}}"), context
        )
    assert isinstance(cancel, bool)
    return group, cancel


def test_concurrency_expression_contract() -> None:
    """Only pull request runs share a ref group and cancel earlier runs."""
    concurrency = _load_workflow()["concurrency"]
    assert "github.event.changes.base" in concurrency["group"]
    assert _concurrency("pull_request", "refs/pull/1/merge", 101, "edited") == (
        "CI-101",
        False,
    )
    assert _concurrency("pull_request", "refs/pull/1/merge", 102, "edited", True) == (
        "CI-refs/pull/1/merge",
        True,
    )


@pytest.mark.parametrize("base_change", [None, {"ref": {"from": "main"}}])
def test_concurrency_cancellation_is_boolean(base_change: object) -> None:
    """Actual absent/object event fields cannot become a non-Boolean setting."""
    group, cancel = _concurrency(
        "pull_request", "refs/pull/1/merge", 103, "edited", base_change
    )
    assert cancel is (base_change is not None)
    assert group == ("CI-103" if base_change is None else "CI-refs/pull/1/merge")


def test_concurrency_event_behavior() -> None:
    """Distinct non-PR runs never share groups, even on the same ref."""
    first_pr = _concurrency("pull_request", "refs/pull/1/merge", 101)
    repeated_pr = _concurrency("pull_request", "refs/pull/1/merge", 102)
    other_pr = _concurrency("pull_request", "refs/pull/2/merge", 103)
    assert first_pr == repeated_pr == ("CI-refs/pull/1/merge", True)
    assert other_pr == ("CI-refs/pull/2/merge", True)
    assert first_pr[0] != other_pr[0]

    runs = [
        ("push", 104),
        ("push", 105),
        ("schedule", 106),
        ("workflow_dispatch", 107),
    ]
    groups = []
    for event, run_id in runs:
        group, cancel = _concurrency(event, "refs/heads/main", run_id)
        assert group == f"CI-{run_id}"
        assert cancel is False
        groups.append(group)
    assert len(set(groups)) == len(runs)


def test_pull_request_activity_types() -> None:
    """Retargeting starts fresh gates while preserving the default events."""
    workflow = _load_workflow()
    events = workflow["on"] if "on" in workflow else workflow[True]
    pull_request = events["pull_request"] or {}
    assert pull_request.get("types") == [
        "opened",
        "synchronize",
        "reopened",
        "edited",
    ]


def test_jobs_and_steps_do_not_filter_edit_events() -> None:
    """Step-level full-gate behavior remains independent of metadata edits."""
    for job_id, job in _load_workflow()["jobs"].items():
        if job_id == "mode" or job_id.endswith("-replay"):
            continue
        conditions = []
        conditions.extend(step.get("if", "") for step in job.get("steps", []))
        for condition in conditions:
            for event_field in ("github.event.action", "github.event.changes"):
                assert event_field not in str(condition), (job_id, condition)


def test_base_change_runs_full_gate() -> None:
    """A known metadata edit skips the selector; all other events take the full gate."""
    mode = _load_workflow()["jobs"]["mode"]
    candidate = mode["steps"][0]["env"]["REPLAY"]
    for event, action, base, title, attempt, skip in [
        ("pull_request", "edited", None, {"from": ""}, "1", True),
        ("pull_request", "edited", {"ref": {"from": "main"}}, {"from": ""}, "1", False),
        ("pull_request", "edited", None, {"from": ""}, "2", False),
        ("pull_request", "edited", None, None, "1", False),
        ("pull_request", "opened", None, None, "1", False),
        ("pull_request", "synchronize", None, None, "1", False),
        ("pull_request", "reopened", None, None, "1", False),
        ("push", "edited", None, {"from": ""}, "1", False),
        ("workflow_dispatch", "", None, None, "1", False),
    ]:
        context = {
            "github.event_name": event,
            "github.event.action": action,
            "github.event.changes.base": base,
            "github.event.changes.title": title,
            "github.run_attempt": attempt,
        }
        assert _evaluate_expression(mode["if"][3:-2], context) is (not skip)
        assert _evaluate_expression(candidate[3:-2], context) is skip
        domain = _load_workflow()["jobs"]["domain-tests"]
        assert _evaluate_expression(domain["if"], context) is (
            not skip and event != "workflow_dispatch"
        )


# A successful two-shard run. Vary one input at a time below.
DOMAIN_RESULTS = {
    "DISCOVER_RESULT": "success",
    "TEST_DOMAIN_RESULT": "success",
    "MATRIX_SIZE": "2",
    "ENFORCE_CONTRACT": "false",
}


@pytest.mark.parametrize("field", ["DISCOVER_RESULT", "TEST_DOMAIN_RESULT"])
@pytest.mark.parametrize("result", ["failure", "skipped", "cancelled", ""])
def test_domain_failure_blocks_even_a_successful_workflow(field, result):
    full = _load_workflow()["jobs"]["pr-gate"]["steps"][-1]
    completed = subprocess.run(
        ["bash", "-e", "-c", full["run"]],
        env={**DOMAIN_RESULTS, "FULL_RESULT": "success", field: result},
        capture_output=True,
    )
    assert completed.returncode == 1


@pytest.mark.parametrize("enforce", ["false", "true"])
@pytest.mark.parametrize("size", ["2", "0", "-1", "", "invalid"])
def test_domain_matrix_contract(size, enforce):
    full = _load_workflow()["jobs"]["pr-gate"]["steps"][-1]
    completed = subprocess.run(
        ["bash", "-e", "-c", full["run"]],
        env={
            **DOMAIN_RESULTS,
            "FULL_RESULT": "success",
            "MATRIX_SIZE": size,
            "ENFORCE_CONTRACT": enforce,
        },
        capture_output=True,
        text=True,
    )
    # The original parser rejected non-integers even in advisory mode.
    advisory = size in ("0", "-1", "") and enforce == "false"
    assert completed.returncode == (0 if size == "2" or advisory else 1)
    assert ("::warning::" in completed.stdout) is advisory


def test_required_names_have_single_result_job() -> None:
    """Each required check has one cancellable job that gates full or replay."""
    jobs = _load_workflow()["jobs"]
    required = {
        "Lint": "lint",
        "Security Scan": "security",
        "Test (PR gate)": "domain-tests",
    }
    for name, heavy_id in required.items():
        matches = [
            job for job in jobs.values() if _render(job.get("name", ""), {}) == name
        ]
        assert len(matches) == 1
        gate = matches[0]
        assert gate["needs"] == ["mode", heavy_id]
        assert "!cancelled()" in gate["if"]
        assert "needs.mode.outputs.replay" not in gate["if"]
        assert gate["permissions"] == {}
        replay, full = gate["steps"]
        assert replay["if"] == (
            "needs.mode.result == 'success' && needs.mode.outputs.replay == 'true'"
        )
        assert replay["env"]["REPLAY_RESULT"] == (
            "${{ fromJSON(needs.mode.outputs.evidence || '{}')['"
            + name
            + "'].decision }}"
        )
        assert "GH_TOKEN" not in replay["env"]
        for decision, expected in [("PASS", 0), ("FAIL", 1), ("", 1)]:
            completed = subprocess.run(
                ["bash", "-e", "-c", replay["run"]],
                env={**os.environ, "REPLAY_RESULT": decision},
                capture_output=True,
                check=False,
            )
            assert completed.returncode == expected
        assert full["if"] == (
            "needs.mode.result != 'success' || needs.mode.outputs.replay != 'true'"
        )
        assert full["env"]["FULL_RESULT"] == "${{ needs." + heavy_id + ".result }}"
        for result, expected in [
            ("success", 0),
            ("failure", 1),
            ("skipped", 1),
            ("cancelled", 1),
            ("", 1),
        ]:
            completed = subprocess.run(
                ["bash", "-e", "-c", full["run"]],
                env={**os.environ, **DOMAIN_RESULTS, "FULL_RESULT": result},
                capture_output=True,
            )
            assert completed.returncode == expected
        for mode_result in ("success", "failure", "cancelled"):
            for output in ("true", "false", ""):
                context = {
                    "needs.mode.result": mode_result,
                    "needs.mode.outputs.replay": output,
                }
                assert bool(_evaluate_expression(replay["if"], context)) != bool(
                    _evaluate_expression(full["if"], context)
                )


@pytest.mark.parametrize("gate_id", ["lint-gate", "security-gate", "pr-gate"])
@pytest.mark.parametrize("evidence", [None, "", "{}", "missing", "PASS", "FAIL"])
@pytest.mark.parametrize("replay_selected", [False, True])
def test_result_environment_before_step_selection(gate_id, evidence, replay_selected):
    """Eager env evaluation tolerates absent evidence but cannot grant replay PASS."""
    gate = _load_workflow()["jobs"][gate_id]
    replay, full = gate["steps"]
    context = {
        "needs.mode.result": "success",
        "needs.mode.outputs.replay": "true" if replay_selected else "false",
        "needs." + gate["needs"][1] + ".result": "success",
    }
    if evidence is not None:
        context["needs.mode.outputs.evidence"] = (
            json.dumps(
                {
                    _render(gate["name"], {}): (
                        {} if evidence == "missing" else {"decision": evidence}
                    )
                }
            )
            if evidence in ("missing", "PASS", "FAIL")
            else evidence
        )
    # Evaluate even the unselected step, matching hosted runner evaluation order.
    decision = _evaluate_expression(replay["env"]["REPLAY_RESULT"][3:-2], context)
    assert decision == (evidence if evidence in ("PASS", "FAIL") else None)
    selected = replay if _evaluate_expression(replay["if"], context) else full
    assert bool(_evaluate_expression(full["if"], context)) is not replay_selected
    variable = "REPLAY_RESULT" if replay_selected else "FULL_RESULT"
    value = (
        decision
        if replay_selected
        else _evaluate_expression(full["env"]["FULL_RESULT"][3:-2], context)
    )
    assert variable in selected["env"]
    # The shell contract is executed separately in test_required_names_have_single_result_job.
    if replay_selected:
        assert 'test "$REPLAY_RESULT" = PASS' in selected["run"]
        assert (value == "PASS") is (evidence == "PASS")
    else:
        assert value == "success"


def test_full_jobs_honor_cancellation() -> None:
    """All three fast-gate jobs remain cancellable after mode failure."""
    jobs = _load_workflow()["jobs"]
    domain = jobs["domain-tests"]
    assert not domain.get("needs"), "discovery can run alongside the base-tip lookup"
    assert "!cancelled()" in domain["if"]
    assert "always()" not in domain["if"]
    for key in ("lint", "security"):
        condition = jobs[key]["if"]
        assert "always()" not in condition, key
        assert "!cancelled()" in condition, key
        assert "needs.mode.outputs.replay != 'true'" in condition, key
        assert "needs.mode.result != 'success'" in condition, key
        assert "mode" in jobs[key]["needs"]
    assert jobs["mode"]["permissions"] == {"contents": "read", "actions": "read"}
    artifact = jobs["mode"]["steps"][-1]
    assert artifact["with"]["retention-days"] == 14
    assert artifact["with"]["name"].startswith("gate-tip-")


def test_gitleaks_requires_checkout_and_config(tmp_path: Path) -> None:
    steps = _load_workflow()["jobs"]["security"]["steps"]
    guard = next(s for s in steps if s.get("name") == "Verify secret scan target")
    assert "if" not in guard
    assert not guard.get("continue-on-error")
    command = ["bash", "-e", "-c", guard["run"]]
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    config = checkout / ".gitleaks.toml"
    shutil.copy(WORKFLOWS.parents[1] / config.name, config)
    assert subprocess.run(command, cwd=checkout).returncode != 0
    _git(checkout, "init")
    assert subprocess.run(command, cwd=checkout).returncode != 0
    _commit(checkout, "sample.py", "value = 1\n")
    link = tmp_path / "linked-checkout"
    link.symlink_to(checkout, target_is_directory=True)
    subprocess.run(command, cwd=link, check=True)
    config.unlink()
    assert subprocess.run(command, cwd=link).returncode != 0


def test_gitleaks_uploads_from_workspace_even_outside_runner_home() -> None:
    steps = _load_workflow()["jobs"]["security"]["steps"]
    scan = next(s for s in steps if s.get("uses", "").startswith("gitleaks/"))
    assert not scan.get("continue-on-error")
    assert steps[0]["with"]["fetch-depth"] == 0
    assert steps[steps.index(scan) - 1]["name"] == "Verify secret scan target"
    assert scan["env"]["GITLEAKS_ENABLE_UPLOAD_ARTIFACT"] == "false"
    upload = steps[steps.index(scan) + 1]
    assert upload["uses"].startswith("actions/upload-artifact@")
    assert upload["with"]["path"] == "results.sarif"
    assert upload["with"]["if-no-files-found"] == "error"
    assert upload["if"] == "${{ !cancelled() && steps.gitleaks.outcome != 'skipped' }}"
    assert scan["id"] == "gitleaks"


def _checkout_steps() -> list:
    """Enumerate every checkout, including the optional full test matrix."""
    return [
        (job_id, index)
        for job_id, job in _load_workflow()["jobs"].items()
        for index, step in enumerate(job.get("steps", []))
        if step.get("uses", "").startswith("actions/checkout@")
        and step.get("name") != "Checkout replay lookup"
    ]


@pytest.mark.parametrize("job_id,index", _checkout_steps())
def test_checkout_builds_current_base_merge(job_id: str, index: int) -> None:
    """Every checkout builds and guards the merge without API polling."""
    steps = _load_workflow()["jobs"][job_id]["steps"]
    checkout, merge = steps[index : index + 2]
    assert checkout["with"]["ref"] == (
        "${{ github.event.pull_request.head.sha || github.sha }}"
    )
    assert checkout["with"]["repository"] == (
        "${{ github.event.pull_request.head.repo.full_name || github.repository }}"
    )
    assert merge["id"] == "local_merge"
    assert merge["if"] == "github.event_name == 'pull_request'"
    assert merge["env"] == {
        "BASE_REF": "${{ github.event.pull_request.base.ref }}",
        "BASE_URL": "${{ github.event.pull_request.base.repo.clone_url }}",
        "HEAD_URL": "${{ github.event.pull_request.head.repo.clone_url }}",
        "PR_HEAD_SHA": "${{ github.event.pull_request.head.sha }}",
        "EVENT_BASE": "${{ github.event.pull_request.base.sha }}",
    }
    script = merge["run"]
    assert "${{" not in script
    assert 'echo "tip=$tip"' in script
    assert "git cat-file -p HEAD" in script
    assert "curl" not in script
    # Only the token-free fork scanner downloads a checksummed release.
    assert CI_WORKFLOW.read_text(encoding="utf-8").count("curl") == 1
    for forbidden in ("merge_commit_sha", "gh api", "sleep"):
        assert forbidden not in CI_WORKFLOW.read_text(encoding="utf-8")
    for line in script.splitlines():
        if "EVENT_BASE" in line:
            assert "event_base=$EVENT_BASE" in line


def _git(root: Path, *args: str, input_data: bytes | None = None) -> str:
    """Run a real Git command and include its diagnostics on failure."""
    env = os.environ.copy()
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE"):
        env.pop(key, None)
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        env=env,
        input=input_data,
        capture_output=True,
        check=True,
        timeout=30,
    )
    return result.stdout.decode("utf-8").strip()


def _commit(root: Path, filename: str, contents: str) -> str:
    """Record synthetic parented history without configuring a Git identity."""
    (root / filename).write_text(contents, encoding="utf-8", newline="\n")
    _git(root, "add", filename)
    tree = _git(root, "write-tree")
    parent = _git(
        root,
        "for-each-ref",
        "--format=%(objectname)",
        _git(root, "symbolic-ref", "HEAD"),
    )
    commit = (
        f"tree {tree}\n"
        + (f"parent {parent}\n" if parent else "")
        + "author Fixture <fixture> 0 +0000\n"
        + "committer Fixture <fixture> 0 +0000\n\nfixture change\n"
    )
    revision = _git(
        root,
        "hash-object",
        "-t",
        "commit",
        "-w",
        "--stdin",
        input_data=commit.encode("utf-8"),
    )
    _git(root, "update-ref", "HEAD", revision)
    return revision


def _fixture_history(root: Path, case: str) -> tuple[Path, str, str, str]:
    """Create diverged base/head histories, including shallow ancestry."""
    origin = root / "origin.git"
    _git(root, "init", "--bare", str(origin))
    source = root / "source"
    _git(root, "clone", origin.as_uri(), str(source))
    _git(source, "checkout", "-b", "main")
    event_base = _commit(source, "shared.txt", "original\n")
    if case == "shallow":
        for number in range(55):
            _commit(source, "history.txt", str(number))
    _git(source, "checkout", "-b", "feature")
    filename = "shared.txt" if case == "conflict" else "feature.txt"
    head = _commit(source, filename, "feature\n")
    _git(source, "checkout", "main")
    if case == "descendant":
        tip = _git(source, "rev-parse", "HEAD")
    else:
        filename = "shared.txt" if case == "conflict" else "base.txt"
        tip = _commit(source, filename, "new base\n")
    if case == "shallow":
        for number in range(55):
            tip = _commit(source, "base-history.txt", str(number))
    _git(source, "push", "origin", "main", "feature")
    return origin, event_base, tip, head


def test_fixture_history_does_not_override_git_identity(tmp_path):
    """Synthetic history must not configure an identity or carry an address."""
    _fixture_history(tmp_path, "moved_base")
    source = tmp_path / "source"
    result = subprocess.run(
        [
            "git",
            "-C",
            str(source),
            "config",
            "--local",
            "--get-regexp",
            r"user\.(name|email)",
        ],
        capture_output=True,
        check=False,
    )
    assert result.returncode == 1
    assert _git(source, "rev-list", "--count", "HEAD") == "2"


@pytest.fixture(scope="module")
def history_for(tmp_path_factory):
    """Share each bare origin on this worker. Each script gets its own clone."""

    @cache
    def history(case):
        return _fixture_history(tmp_path_factory.mktemp("history"), case)

    return history


@pytest.mark.slow
@pytest.mark.parametrize("job_id,index", _checkout_steps())
@pytest.mark.parametrize(
    "case",
    [
        "moved_base",
        "conflict",
        # Every case uses a depth-one clone. Nightly also exercises the
        # history that goes beyond the first 50-commit fetch.
        pytest.param("shallow", marks=pytest.mark.nightly_only),
        "descendant",
        "no_api",
    ],
)
def test_local_merge_behavior(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    job_id: str,
    index: int,
    case: str,
    history_for,
) -> None:
    """Execute each inline script against real repositories, without an API."""
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"):
        monkeypatch.delenv(key, raising=False)
    origin, event_base, tip, head = history_for(case)
    runner = tmp_path / "runner"
    _git(
        tmp_path, "clone", "--depth=1", "--branch=feature", origin.as_uri(), str(runner)
    )
    assert _git(runner, "rev-parse", "--is-shallow-repository") == "true"
    tools = tmp_path / "tools"
    tools.mkdir()
    # Isolate Git and the script's text utility; API clients are blocked below.
    for tool in ("git", "sed"):
        executable = shutil.which(tool)
        assert executable
        if os.name == "nt":
            # Windows cannot execute extensionless symlinks to PE programs.
            # A shell wrapper also preserves the executable's DLL search path.
            shell_executable = subprocess.run(
                ["bash", "-c", 'command -v "$1"', "--", tool],
                capture_output=True,
                encoding="utf-8",
                check=True,
            ).stdout.strip()
            (tools / tool).write_text(
                "#!/bin/sh\nexec " + shlex.quote(shell_executable) + ' "$@"\n',
                encoding="utf-8",
                newline="\n",
            )
        else:
            (tools / tool).symlink_to(executable)
    # Git for Windows needs its runtime utilities on PATH. Block API clients
    # explicitly, and record attempts so a handled failure cannot hide a call.
    api_calls = tmp_path / "api-calls"
    if os.name == "nt":
        for tool in ("gh", "curl"):
            (tools / tool).write_text(
                '#!/bin/sh\nprintf "called\\n" >> "$API_CALLS"\nexit 127\n',
                encoding="utf-8",
                newline="\n",
            )
    output = tmp_path / "output"
    env = dict(
        os.environ,
        PATH=(
            str(tools) + os.pathsep + os.environ["PATH"]
            if os.name == "nt"
            else str(tools)
        ),
        API_CALLS=str(api_calls),
        BASE_REF="main",
        BASE_URL=origin.as_uri(),
        HEAD_URL=origin.as_uri(),
        PR_HEAD_SHA=head,
        EVENT_BASE=event_base,
        GITHUB_OUTPUT=str(output),
    )
    script = _load_workflow()["jobs"][job_id]["steps"][index + 1]["run"]
    bash = shutil.which("bash")
    assert bash
    result = subprocess.run(
        [bash, "-e", "-o", "pipefail", "-c", script],
        cwd=runner,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert not api_calls.exists(), "merge attempted an API request"
    if case == "conflict":
        assert result.returncode != 0
        assert "::error::" in result.stdout
        assert _git(runner, "rev-parse", "HEAD") == tip
        assert not (runner / ".git" / "MERGE_HEAD").exists()
        assert not output.exists()
    else:
        assert result.returncode == 0, result.stdout + result.stderr
        parents = _git(runner, "show", "-s", "--format=%P", "HEAD").split()
        assert parents == [tip, head]
        assert output.read_text(encoding="utf-8").splitlines() == [f"tip={tip}"]
        tested = _git(runner, "rev-parse", "HEAD")
        tree = _git(runner, "rev-parse", "HEAD^{tree}")
        assert (
            f"tested={tested} first_parent={tip} second_parent={head} "
            f"tip={tip} event_base={event_base} tree={tree}"
        ) in result.stdout


@pytest.mark.parametrize("marker", ["<<<<<<< HEAD", "=======", ">>>>>>> main", None])
def test_lint_checks_tracked_text_for_conflict_markers(tmp_path, marker):
    """Run the workflow step against real Git text, binary and untracked files."""
    steps = _load_workflow()["jobs"]["lint"]["steps"]
    step = next(s for s in steps if s.get("name") == "Check for merge conflict markers")
    assert "if" not in step and not step.get("continue-on-error", False)

    _git(tmp_path, "init", "--quiet", "--template=")
    (tmp_path / "sample.bin").write_bytes(b"\x00\n<<<<<<< HEAD\n")
    (tmp_path / "notes.md").write_text("=======\n", encoding="utf-8")
    (tmp_path / "guide.md").write_text(
        f"Example: <<<<<<< HEAD\n{marker or '========'}\n", encoding="utf-8"
    )
    _git(tmp_path, "add", "guide.md", "sample.bin")
    result = subprocess.run(
        ["bash", "-e", "-c", step["run"]],
        cwd=tmp_path,
        env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
        capture_output=True,
        text=True,
        timeout=30,
    )
    if marker is None:
        assert result.returncode == 0, result.stdout + result.stderr
    else:
        assert result.returncode == 1
        assert f"guide.md:2:{marker}" in result.stdout


@pytest.mark.parametrize("evidence", ["true", "false", ""])
def test_mode_evidence_controls_full_gate_fallback(tmp_path, evidence):
    """Issue #1350 truth table: only all-PASS evidence can disable full jobs.

    Hand calculation: true selects replay; false or missing selects full CI.
    Every full job contains the same replay != true guard, so false opens it.
    """
    mode = _load_workflow()["jobs"]["mode"]
    assert mode["outputs"]["evidence"] == "${{ steps.lookup.outputs.evidence }}"
    steps = mode["steps"]
    candidate = next(step for step in steps if step.get("id") == "candidate")
    checkout = next(step for step in steps if "checkout" in step.get("uses", ""))
    lookup = next(step for step in steps if step.get("id") == "lookup")
    select = next(step for step in steps if step.get("id") == "mode")
    artifact = next(step for step in steps if "upload-artifact" in step.get("uses", ""))
    assert candidate["id"] == "candidate"
    assert checkout["if"] == lookup["if"] == "steps.candidate.outputs.replay == 'true'"
    assert lookup["id"] == "lookup"
    assert lookup["env"]["GH_TOKEN"] == (
        "${{ github.event.pull_request.head.repo.full_name == github.repository "
        "&& github.token || '' }}"
    )
    assert lookup["run"].endswith("python scripts/ci/replay_gate.py --mode\n")
    assert select["id"] == "mode"
    assert select["env"]["REPLAY"] == "${{ steps.lookup.outputs.replay || 'false' }}"
    assert artifact["if"] == (
        "github.event_name == 'pull_request' && steps.mode.outputs.replay != 'true'"
    )
    output = tmp_path / "output"
    tools = tmp_path / "tools"
    tools.mkdir()
    # Synthetic Git response; the digest content is arbitrary, not a design value.
    tip = "b" * 40
    git = tools / "git"
    git.write_text(
        "#!/bin/sh\nprintf '%s\trefs/heads/main\n' " + tip + "\n",
        encoding="utf-8",
        newline="\n",
    )
    git.chmod(0o755)
    result = subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", select["run"]],
        env={
            **os.environ,
            "PATH": str(tools) + os.pathsep + os.environ["PATH"],
            "REPLAY": evidence or "false",
            "IS_PR": "true",
            "BASE_URL": "unused",
            "BASE_REF": "main",
            "GITHUB_OUTPUT": str(output),
            "RUNNER_TEMP": str(tmp_path),
        },
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.returncode == 0
    values = dict(
        line.split("=", 1) for line in output.read_text(encoding="utf-8").splitlines()
    )
    assert values["replay"] == ("true" if evidence == "true" else "false")
    if evidence != "true":
        assert values["tip"] == tip
        assert (tmp_path / "gate-tip").read_text(encoding="utf-8") == "."
    else:
        assert "tip" not in values
        assert not (tmp_path / "gate-tip").exists()


def _events(path: Path) -> dict:
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    return workflow["on"] if "on" in workflow else workflow[True]


def test_pr_gate_is_fast_only() -> None:
    """PRs run lint, the secret scan and touched-module tests (28 Oct 2026)."""
    jobs = _load_workflow()["jobs"]
    assert set(jobs) == {
        "mode",
        "domain-tests",
        "lint",
        "security",
        "lint-gate",
        "security-gate",
        "pr-gate",
    }
    runner = jobs["domain-tests"]["with"]["test-runner"]
    assert runner.startswith("env WED_FAST_GATE=1 ")
    lint_script = "\n".join(step.get("run", "") for step in jobs["lint"]["steps"])
    assert "uv sync" not in lint_script
    assert "uv lock" not in lint_script


def test_only_the_nightly_full_run_uses_github_schedule() -> None:
    """Owner, 17 Dec 2026: the full run moves to GitHub's nightly schedule."""
    for path in sorted(WORKFLOWS.glob("*.yml")):
        if path != FULL_RUN_WORKFLOW:
            assert "schedule" not in _events(path), path.name


def test_main_full_run_is_nightly_and_covers_the_moved_checks() -> None:
    """Everything removed from the PR gate runs once a night on main instead."""
    assert set(_events(FULL_RUN_WORKFLOW)) == {"schedule", "workflow_dispatch"}
    workflow = yaml.safe_load(FULL_RUN_WORKFLOW.read_text(encoding="utf-8"))
    assert workflow["name"] == "Main full run"
    jobs = workflow["jobs"]
    for key in ("full-suite", "lockfile", "type-check", "docs", "build"):
        assert key in jobs, key
    text = FULL_RUN_WORKFLOW.read_text(encoding="utf-8")
    assert "uv lock --check" in text
    assert "WED_FAST_GATE" not in text
    # A failure opens or updates the single main-health issue; a pass closes it.
    report = jobs["report"]
    assert report["permissions"]["issues"] == "write"
    assert "always()" in report["if"]
    assert set(report["needs"]) >= {
        "full-suite",
        "lockfile",
        "type-check",
        "docs",
        "build",
    }
    assert "scripts/ci/nightly_health_issue.sh" in text


def test_full_run_inventory_helper_is_available() -> None:
    """The dispatched inventory must ship its executable dependency."""
    workflow = yaml.safe_load(FULL_RUN_WORKFLOW.read_text(encoding="utf-8"))
    steps = workflow["jobs"]["f821-inventory"]["steps"]
    inventory = next(step for step in steps if "check_f821.py" in step.get("run", ""))
    helper = "scripts/ci/check_f821.py"
    assert f"python {helper}" in inventory["run"]
    root = WORKFLOWS.parents[1]
    assert (root / helper).is_file(), "Full-run inventory helper is missing"
    result = subprocess.run(
        [sys.executable, helper, "--help"],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert all(
        option in result.stdout for option in ("--runs", "--timeout", "--output")
    )
