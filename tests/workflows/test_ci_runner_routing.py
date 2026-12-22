"""Guard runner routing and release isolation on persistent workers.

Operational timeout budgets
---------------------------
The timeout ceilings below are chosen operational budgets, not measured runtime
limits or service guarantees. They bound how long a stalled job can occupy a
worker; they are not derived from a benchmark or an external timing standard.

* Discovery: 10 minutes. Test (PR gate): 15 minutes. These select targets and combine
  results without installing application dependencies or running domain tests.
* Domain tests: 60 minutes. This includes Python provisioning, dependency
  installation and the selected domain suite, so it receives the largest budget.
* Lint and security: 30 minutes each. Checkout, history retrieval and tool setup
  precede repository scans, but neither job runs the application test suite.
* Publication: 15 minutes each. These download built artifacts, provision Python
  and upload with an isolated tool; the test-index job also waits 30 seconds and
  checks installation. Package building is a separate prerequisite job.

These budgets cap occupancy on a finite worker pool and shorten the default
six-hour timeout. Revisit the policy and its assertions together if job scope
changes or observed successful runs show that a budget is insufficient.
"""

import ast
import json
import os
import re
import shlex
import subprocess
import sys
from functools import cache
from pathlib import Path

import pytest
import yaml

from tests.workflows.test_ci_triggers import _evaluate_expression, _render

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github/workflows"
NIGHTLY = "main-full-run.yml"
HOSTED_NIGHTLY = {"report", "closure-check", "warm-pr-cache", "coverage"}
# Trusted jobs request either Linux architecture, or Linux x64 where needed.
SELF_HOSTED_LINUX = "self-hosted Linux"
TRUSTED_LABEL_SETS = ({"self-hosted", "linux"}, {"self-hosted", "linux", "x64"})


def is_trusted_linux(labels: object) -> bool:
    return (
        isinstance(labels, list)
        and {label.casefold() for label in labels} in TRUSTED_LABEL_SETS
    )


@cache
def _read_workflow(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_workflow(name: str) -> dict:
    # Synthetic workflows can have the same name in different test directories.
    return _read_workflow(WORKFLOWS / name)


def runner_labels(expression: str, context: dict) -> object:
    """Interpret the selectors' Boolean subset; this is no Actions engine."""
    expression = expression.removeprefix("${{").removesuffix("}}")
    expression = re.sub(
        r"fromJSON\('([^']*)'\)", lambda match: repr(json.loads(match[1])), expression
    )
    expression = re.sub(
        r"(?:github|vars)\.[\w.]+",
        lambda match: repr(context.get(match[0])),
        expression,
    )
    expression = expression.replace("&&", " and ").replace("||", " or ")

    def interpret(node):
        if isinstance(node, (ast.Constant, ast.List)):
            return ast.literal_eval(node)
        if isinstance(node, ast.Compare):
            assert len(node.ops) == 1 and isinstance(node.ops[0], (ast.Eq, ast.NotEq))
            left, right = interpret(node.left), interpret(node.comparators[0])
            return (
                left != right if isinstance(node.ops[0], ast.NotEq) else left == right
            )
        assert isinstance(node, ast.BoolOp)
        result = interpret(node.values[0])
        for operand in node.values[1:]:
            if (isinstance(node.op, ast.And) and not result) or (
                isinstance(node.op, ast.Or) and result
            ):
                return result
            result = interpret(operand)
        return result

    return interpret(ast.parse(f"({expression.strip()})", mode="eval").body)


@pytest.mark.parametrize(
    "event,fork,head,pr_runner,expected",
    [
        ("pull_request", True, "different", None, "ubuntu-latest"),
        ("pull_request", True, "different", "self-hosted", "ubuntu-latest"),
        ("pull_request", None, None, None, "ubuntu-latest"),
        ("pull_request", None, None, "self-hosted", "ubuntu-latest"),
        ("pull_request", False, None, "self-hosted", "ubuntu-latest"),
        ("pull_request", False, "different", "self-hosted", "ubuntu-latest"),
        # Even a legacy override must never move a PR to a persistent worker.
        ("pull_request", False, "same", None, "ubuntu-latest"),
        ("pull_request", False, "same", "", "ubuntu-latest"),
        ("pull_request", False, "same", "ubuntu-latest", "ubuntu-latest"),
        ("pull_request", False, "same", "self-hosted", "ubuntu-latest"),
        ("push", None, None, None, SELF_HOSTED_LINUX),
        ("schedule", None, None, None, SELF_HOSTED_LINUX),
        ("workflow_dispatch", None, None, None, SELF_HOSTED_LINUX),
    ],
)
def test_every_job_routes_trusted_events_and_isolates_forks(
    event: str,
    fork: bool | None,
    head: str | None,
    pr_runner: str | None,
    expected: object,
) -> None:
    """Cover every declared job, including discovery, domain tests and aggregation.

    Check only events that the workflow can receive, including callers of
    reusable workflows (``pull_request`` or ``workflow_call``).
    """
    context = {
        "github.event_name": event,
        "github.ref": "refs/heads/main",
        "github.event.pull_request.head.repo.fork": fork,
        "github.event.pull_request.head.repo.full_name": head,
        "github.repository": "same",
        "vars.WED_PR_RUNNER": pr_runner,
    }
    for path in sorted(WORKFLOWS.glob("*.yml")):
        workflow = load_workflow(path.name)
        events = workflow.get("on", workflow.get(True))
        assert events and set(events) <= {
            "push",
            "pull_request",
            "schedule",
            "workflow_dispatch",
            "workflow_call",
        }, "Unsupported workflow trigger requires a routing policy review"
        for job_id, job in workflow["jobs"].items():
            if "uses" in job:
                # pr-retarget.yml calls the two PR gates (batch c146).
                called = {
                    "ci.yml": {"domain-matrix.yml"},
                    "pr-retarget.yml": {"ci.yml", "pr-validation.yml"},
                }[path.name]
                target = job["uses"].removeprefix("./.github/workflows/")
                assert target in called, (path.name, job_id)
                assert (WORKFLOWS / target).is_file()
                continue
            if path.name == "release.yml" and job_id in {
                "publish-testpypi",
                "publish-pypi",
            }:
                assert job["runs-on"] == "ubuntu-latest"
                assert set(events) <= {"push", "workflow_dispatch"}
                continue
            if path.name == NIGHTLY:
                assert set(events) == {"schedule", "workflow_dispatch"}
                if job_id in HOSTED_NIGHTLY:
                    assert job["runs-on"] == "ubuntu-latest", job_id
                    continue
            if isinstance(job["runs-on"], list):
                assert events and set(events) <= {
                    "push",
                    "schedule",
                    "workflow_dispatch",
                }, "Literal runners require trusted triggers"
                assert is_trusted_linux(
                    job["runs-on"]
                ), "Trusted runners require self-hosted Linux"
                continue
            # pr-retarget.yml (a pull_request workflow) is the only caller of
            # ci.yml and pr-validation.yml, so a call adds no new event there.
            pr_called = path.name in {"ci.yml", "pr-validation.yml"}
            if event not in events and ("workflow_call" not in events or pr_called):
                continue
            if event == "schedule" and "workflow_call" in events:
                # This reusable workflow only accepts pool jobs from trusted pushes.
                assert runner_labels(job["runs-on"], context) == "ubuntu-latest"
                continue
            if job["runs-on"] == "ubuntu-latest":
                # pr-validation.yml is also called, but only by pr-retarget.yml
                # on a pull_request event (batch c146).
                assert set(events) in (
                    {"pull_request"},
                    {"pull_request", "workflow_call"},
                ), (path.name, job_id)
                continue
            labels = runner_labels(job["runs-on"], context)
            if (
                path.name == "domain-matrix.yml"
                and job_id in {"early", "test-domain"}
                and event == "push"
            ):
                assert labels == "ubuntu-latest", (path.name, job_id, event)
                continue
            if expected == SELF_HOSTED_LINUX:
                assert is_trusted_linux(labels), (path.name, job_id, event, labels)
            else:
                assert labels == expected, (path.name, job_id, event)


@pytest.mark.parametrize(
    "event", ["pull_request", "pull_request_target", "workflow_call", ""]
)
def test_no_repository_variable_can_move_pr_jobs_to_the_pool(event):
    checked = set()
    for path in sorted(WORKFLOWS.glob("*.yml")):
        workflow = load_workflow(path.name)
        events = set(workflow.get("on", workflow.get(True)))
        if not events & {"pull_request", "workflow_call"}:
            continue
        checked.add(path.name)
        for job_id, job in workflow["jobs"].items():
            if "uses" in job:
                continue
            selector = job["runs-on"]
            assert "vars." not in selector, (path.name, job_id)
            if selector != "ubuntu-latest":
                assert (
                    runner_labels(selector, {"github.event_name": event})
                    == "ubuntu-latest"
                )
    assert checked == {
        "brand-guard.yml",
        "ci.yml",
        "domain-matrix.yml",
        "pr-retarget.yml",
        "pr-validation.yml",
        "wheel-ownership.yml",
    }


@pytest.mark.parametrize("event", ["push", "schedule", "workflow_dispatch"])
def test_routing_accepts_literal_labels_for_trusted_workflows(
    tmp_path: Path, monkeypatch, event: str
) -> None:
    """A workflow without PR entry points may use a literal runner list."""
    workflow = {
        "on": {event: None},
        "jobs": {"full-suite": {"runs-on": ["self-hosted", "x64", "linux"]}},
    }
    (tmp_path / "trusted.yml").write_text(yaml.safe_dump(workflow), encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "WORKFLOWS", tmp_path)
    test_every_job_routes_trusted_events_and_isolates_forks(
        event, None, None, None, SELF_HOSTED_LINUX
    )


@pytest.mark.parametrize(
    "event", ["pull_request", "workflow_call", "pull_request_target"]
)
def test_literal_labels_cannot_bypass_untrusted_event_routing(
    tmp_path: Path, monkeypatch, event: str
) -> None:
    """Reusable workflows must retain the caller's PR isolation policy."""
    workflow = {
        "on": {"workflow_dispatch": None, event: None},
        "jobs": {"unsafe": {"runs-on": ["self-hosted", "x64"]}},
    }
    (tmp_path / "unsafe.yml").write_text(yaml.safe_dump(workflow), encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "WORKFLOWS", tmp_path)
    with pytest.raises(
        AssertionError,
        match=(
            "Unsupported workflow trigger"
            if event == "pull_request_target"
            else "Literal runners require trusted triggers"
        ),
    ):
        test_every_job_routes_trusted_events_and_isolates_forks(
            "pull_request", None, None, None, "ubuntu-latest"
        )


@pytest.mark.parametrize(
    "event", ["pull_request_target", "issue_comment", "workflow_run"]
)
def test_expression_routing_rejects_unsupported_triggers(tmp_path, monkeypatch, event):
    """A new event cannot silently inherit access to persistent workers."""
    workflow = {
        "on": {event: None},
        "jobs": {"unsafe": {"runs-on": "${{ 'ubuntu-latest' }}"}},
    }
    (tmp_path / "unsafe.yml").write_text(yaml.safe_dump(workflow), encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "WORKFLOWS", tmp_path)
    with pytest.raises(AssertionError, match="Unsupported workflow trigger"):
        test_every_job_routes_trusted_events_and_isolates_forks(
            event, None, None, None, "ubuntu-latest"
        )


def test_literal_runners_require_linux(tmp_path, monkeypatch):
    workflow = {
        "on": {"workflow_dispatch": None},
        "jobs": {"full-suite": {"runs-on": ["self-hosted", "x64"]}},
    }
    (tmp_path / "trusted.yml").write_text(yaml.safe_dump(workflow), encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "WORKFLOWS", tmp_path)
    with pytest.raises(
        AssertionError, match="Trusted runners require self-hosted Linux"
    ):
        test_every_job_routes_trusted_events_and_isolates_forks(
            "workflow_dispatch", None, None, None, SELF_HOSTED_LINUX
        )


@pytest.mark.parametrize("job_id", ["publish-testpypi", "publish-pypi"])
def test_publish_jobs_use_ephemeral_workers(job_id):
    """Index tokens must not share a persistent worker with PR code."""
    job = load_workflow("release.yml")["jobs"][job_id]
    assert job["runs-on"] == "ubuntu-latest"
    assert not any("checkout@" in step.get("uses", "") for step in job["steps"])


@pytest.mark.parametrize(
    "name", ["brand-guard.yml", "ci.yml", "docs.yml", "release.yml"]
)
def test_workflow_tokens_default_to_read_only(name):
    assert load_workflow(name)["permissions"] == {"contents": "read"}
    if name == "release.yml":
        assert load_workflow(name)["jobs"]["github-release"]["permissions"] == {
            "contents": "write"
        }


def test_pr_validation_reads_no_pull_request_data():
    """The title job (batch c146: removed) was the only reader of PR data."""
    workflow = load_workflow("pr-validation.yml")
    assert workflow["permissions"] == {"contents": "read"}
    assert "pr-title" not in workflow["jobs"]
    assert all(
        "pull-requests" not in job.get("permissions", {})
        for job in workflow["jobs"].values()
    )


@pytest.mark.parametrize(
    "name", ["pr-validation.yml", "brand-guard.yml", "docs.yml", "wheel-ownership.yml"]
)
def test_superseded_pr_runs_cancel_within_the_same_workflow_and_ref(name):
    concurrency = load_workflow(name)["concurrency"]
    for event in ("pull_request", "push", "workflow_dispatch"):
        context = {
            "github.workflow": "Check",
            "github.event_name": event,
            "github.ref": "refs/heads/main",
            "github.event.pull_request.number": 17 if event == "pull_request" else None,
            "github.event.action": "synchronize" if event == "pull_request" else None,
            "github.run_attempt": "1",
        }
        context["github.run_id"] = 101
        key = 17 if event == "pull_request" else "refs/heads/main"
        independent = {"brand-guard.yml", "wheel-ownership.yml"}
        if name in independent and event != "pull_request":
            key = 101
        assert _render(concurrency["group"], context) == f"Check-{key}"
        cancel = (
            concurrency["cancel-in-progress"].removeprefix("${{").removesuffix("}}")
        )
        assert _evaluate_expression(cancel, context) is (event == "pull_request")


def test_release_preserves_independent_runs():
    """Release runs retain main's behavior: no shared pending-run queue."""
    workflow = load_workflow("release.yml")
    assert "concurrency" not in workflow
    assert all("concurrency" not in job for job in workflow["jobs"].values())


def test_manual_nightly_run_off_main_stays_hosted():
    context = {
        "github.event_name": "workflow_dispatch",
        "github.ref": "refs/heads/topic",
    }
    for name, job in load_workflow(NIGHTLY)["jobs"].items():
        selector = job["runs-on"]
        if selector != "ubuntu-latest":
            assert runner_labels(selector, context) == "ubuntu-latest", name


def test_hosted_exceptions_keep_writes_and_cache_off_the_pool():
    jobs = load_workflow(NIGHTLY)["jobs"]
    assert {
        name for name, job in jobs.items() if job["runs-on"] == "ubuntu-latest"
    } == HOSTED_NIGHTLY
    assert jobs["coverage"]["needs"] == "full-suite"
    assert "secrets.CODECOV_TOKEN" in str(jobs["coverage"])
    for name, job in jobs.items():
        if name not in HOSTED_NIGHTLY:
            assert "secrets.CODECOV_TOKEN" not in str(job)
            assert "write" not in job.get("permissions", {}).values()
    release = load_workflow("release.yml")["jobs"]
    assert {
        name for name, job in release.items() if job["runs-on"] == "ubuntu-latest"
    } == {"publish-testpypi", "publish-pypi"}


@pytest.mark.parametrize("pr_runner", [None, "self-hosted"])
@pytest.mark.parametrize(
    "event,branch",
    [("push", "main"), ("push", "develop"), ("workflow_dispatch", "main")],
)
def test_hosted_jobs_on_trusted_events(event, branch, pr_runner):
    """The PR switch must leave post-merge and release isolation intact."""
    context = {
        "github.event_name": event,
        "github.ref": f"refs/heads/{branch}",
        "github.event.pull_request.head.repo.full_name": "same",
        "github.repository": "same",
        "vars.WED_PR_RUNNER": pr_runner,
    }
    hosted = set()
    for path in sorted(WORKFLOWS.glob("*.yml")):
        for job_id, job in load_workflow(path.name)["jobs"].items():
            if "uses" in job:
                continue
            selector = job["runs-on"]
            labels = (
                runner_labels(selector, context)
                if isinstance(selector, str) and selector.startswith("${{")
                else selector
            )
            if is_trusted_linux(labels):
                continue
            assert labels == "ubuntu-latest", (path.name, job_id, event, labels)
            hosted.add((path.name, job_id))
    nightly = {(NIGHTLY, job_id) for job_id in load_workflow(NIGHTLY)["jobs"]}
    expected = {
        ("release.yml", "publish-testpypi"),
        ("release.yml", "publish-pypi"),
    }
    expected.update(
        ("pr-validation.yml", job_id)
        for job_id in load_workflow("pr-validation.yml")["jobs"]
    )
    if event == "push" and branch == "main":
        # Both jobs share a selector. Only the regular matrix runs on a push.
        expected.update(
            {("domain-matrix.yml", "test-domain"), ("domain-matrix.yml", "early")}
        )
    caller = load_workflow("ci.yml")["jobs"]["domain-tests"]
    early = caller["with"]["early-domains"].removeprefix("${{").removesuffix("}}")
    assert _evaluate_expression(early, context) is False
    assert hosted - nightly == expected


def test_package_verification_uses_an_isolated_tool_environment():
    steps = load_workflow("release.yml")["jobs"]["build"]["steps"]
    verify = next(step for step in steps if step["name"] == "Verify package")
    assert shlex.split(verify["run"]) == [
        "uv",
        "run",
        "--no-project",
        "--with",
        "twine",
        "twine",
        "check",
        "dist/*",
    ]


@pytest.mark.parametrize(
    "workflow_name,job_id,maximum",
    [
        ("domain-matrix.yml", "discover", 10),
        ("domain-matrix.yml", "test-domain", 60),
        ("domain-matrix.yml", "early", 60),
        ("ci.yml", "pr-gate", 15),
        ("ci.yml", "lint", 30),
        ("ci.yml", "security", 30),
        ("release.yml", "publish-testpypi", 15),
        ("release.yml", "publish-pypi", 15),
    ],
)
def test_expensive_and_publishing_jobs_have_bounded_timeouts(
    workflow_name: str, job_id: str, maximum: int
) -> None:
    """Enforce the operational budgets explained in this module's docstring."""
    assert (
        0 < load_workflow(workflow_name)["jobs"][job_id]["timeout-minutes"] <= maximum
    )


@pytest.mark.parametrize(
    "job_id,step_name,tool",
    [
        ("publish-testpypi", "Publish to Test PyPI", "twine"),
        ("publish-pypi", "Publish to PyPI", "twine"),
        ("publish-testpypi", "Test installation from Test PyPI", "python"),
    ],
)
def test_release_tools_ignore_reused_workspace(
    job_id: str, step_name: str, tool: str
) -> None:
    """Never discover a project or mutate its environment during publication."""
    job = load_workflow("release.yml")["jobs"][job_id]
    step = next(step for step in job["steps"] if step["name"] == step_name)
    assert step.get("working-directory") == "${{ runner.temp }}"
    commands = [
        shlex.split(line)
        for line in step["run"].replace("\\\n", " ").splitlines()
        if line.strip() and not line.lstrip().startswith("sleep ")
    ]
    assert len(commands) == 1
    command = commands[0]
    assert command[:3] == ["uv", "run", "--no-project"]
    assert command[3] == "--with"
    if tool == "twine":
        assert command[4:7] == ["twine", "twine", "upload"]
    else:
        assert "validate" in job["needs"]
        assert command[4] == "worldenergydata==${{ needs.validate.outputs.version }}"
        assert command[-3:] == ["python", "-c", "import worldenergydata"]


def test_domain_gate_has_one_summary_and_read_only_permissions() -> None:
    """Changing the runner route must retain the matrix and aggregate gate."""
    assert load_workflow("ci.yml")["jobs"]["domain-tests"]["uses"] == (
        "./.github/workflows/domain-matrix.yml"
    )
    caller = load_workflow("ci.yml")["jobs"]["domain-tests"]
    # pytest-xdist (from the test extra) goes into the job's own .venv, so
    # tests that re-launch sys.executable never point at a `uv run --with`
    # overlay environment in the runner's shared uv cache, which other jobs
    # can remove mid-run. The heavy extras stay out of the PR gate.
    install = caller["with"]["install-cmd"]
    frozen = "uv sync --frozen --extra test"
    assert _render(install, {"github.event_name": "push"}) == frozen
    assert _render(install, {"github.event_name": "pull_request"}) == (
        frozen + " --no-compile-bytecode"
    )
    assert caller["with"]["test-runner"] == (
        "env WED_FAST_GATE=1 uv run --no-sync pytest --no-cov -p no:cacheprovider"
        " --timeout=60 --durations=50 -p no:dash -p no:faker"
    )
    assert load_workflow("domain-matrix.yml")["env"]["UV_PYTHON"] == "3.12"
    assert "--with" not in caller["with"]["test-runner"]
    workflow = load_workflow("domain-matrix.yml")
    assert "test-runner" in workflow[True]["workflow_call"]["inputs"]
    assert any(
        step.get("env", {}).get("TEST_RUNNER") == "${{ inputs.test-runner }}"
        and "$TEST_RUNNER $TARGETS" in step.get("run", "")
        for step in workflow["jobs"]["test-domain"]["steps"]
    )
    assert workflow["permissions"] == {"contents": "read"}
    jobs = workflow["jobs"]
    assert set(jobs) == {"discover", "early", "test-domain"}
    assert jobs["test-domain"]["strategy"]["fail-fast"] is False
    assert jobs["test-domain"]["strategy"]["matrix"] == (
        "${{ fromJSON(needs.discover.outputs.matrix) }}"
    )
    assert jobs["test-domain"]["needs"] == "discover"
    call = workflow[True]["workflow_call"]
    assert call["inputs"]["enforce-contract"]["default"] is False
    gate = load_workflow("ci.yml")["jobs"]["pr-gate"]
    assert gate["needs"] == ["mode", "domain-tests"]
    full = gate["steps"][-1]
    for key, source in {
        "discover-result": "jobs.discover.result",
        "test-domain-result": "jobs.test-domain.result",
        "early-result": "jobs.early.result",
        "plan": "jobs.discover.outputs.plan",
        "plan0": "jobs.early.outputs.plan0",
        "plan1": "jobs.early.outputs.plan1",
        "plan2": "jobs.early.outputs.plan2",
        "plan3": "jobs.early.outputs.plan3",
        "plan4": "jobs.early.outputs.plan4",
        "plan5": "jobs.early.outputs.plan5",
        "remaining": "jobs.discover.outputs.remaining",
        "matrix-size": "jobs.discover.outputs.matrix-size",
        "enforce-contract": "inputs.enforce-contract",
    }.items():
        assert call["outputs"][key]["value"] == "${{ " + source + " }}"
        variable = key.upper().replace("-", "_")
        assert full["env"][variable] == "${{ needs.domain-tests.outputs." + key + " }}"
    for job in jobs.values():
        for step in job.get("steps", []):
            if "checkout@" in step.get("uses", ""):
                assert step["with"]["persist-credentials"] is False


@pytest.mark.parametrize(
    "job_id,event,name,entry,precompile",
    [
        ("test-domain", "pull_request", "ci", "", True),
        ("early", "pull_request", "", '{"name":"ci"}', True),
        ("early", "pull_request", "", "", False),
        ("test-domain", "push", "ci", "", False),
        ("test-domain", "workflow_dispatch", "ci", "", False),
    ],
)
def test_only_pull_requests_limit_bytecode_compilation(
    job_id, event, name, entry, precompile
) -> None:
    steps = load_workflow("domain-matrix.yml")["jobs"][job_id]["steps"]
    install = next(s for s in steps if s.get("name") == "Install dependencies")
    warm = next(s for s in steps if "compileall" in s.get("run", ""))
    tests = next(s for s in steps if s.get("name", "").startswith("Run domain tests"))
    assert steps.index(install) < steps.index(warm) < steps.index(tests)
    context = {
        "github.event_name": event,
        "matrix.name": name,
        "steps.partition.outputs.entry": entry,
    }
    assert _evaluate_expression(warm["if"], context) is precompile
    # Invalid escapes in these dependencies fail imports under pytest's -W error.
    assert "metocean_stats" in warm["run"]
    assert "virocon" in warm["run"]
    assert "--no-sync" in warm["run"]


def test_domain_contract_reads_utf8_and_writes_lf_with_ascii_locale(tmp_path):
    """Execute the generated validator with UTF-8 mode explicitly disabled."""
    steps = load_workflow("domain-matrix.yml")["jobs"]["discover"]["steps"]
    shell = next(
        step["run"] for step in steps if "DOMAIN_MATRIX_SCRIPT" in step.get("run", "")
    )
    script = shell.split("<<'DOMAIN_MATRIX_SCRIPT'\n", 1)[1].split(
        "\nDOMAIN_MATRIX_SCRIPT", 1
    )[0]
    validator = tmp_path / "validator.py"
    validator.write_text(script, encoding="utf-8", newline="\n")
    source = tmp_path / "selector-output"
    matrix = {
        "include": [{"name": "core", "targets": "tests/\u03bb.py", "mode": "seq"}]
    }
    source.write_text(
        "scope=modules\nmatrix=" + json.dumps(matrix, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    output = tmp_path / "output"
    result = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8=0",
            str(validator),
            str(source),
            "--github-output",
            str(output),
        ],
        env={
            **os.environ,
            "LC_ALL": "C",
            "PYTHONCOERCECLOCALE": "0",
            "PYTHONUTF8": "0",
        },
        capture_output=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr.decode("utf-8")
    assert output.read_bytes() == b"matrix-size=1\n"


@pytest.mark.parametrize("job_id", ["publish-testpypi", "publish-pypi"])
def test_publish_excludes_stale_distributions(tmp_path: Path, job_id: str) -> None:
    """Execute both publish scripts with a stale wheel and repeated downloads."""
    job = load_workflow("release.yml")["jobs"][job_id]
    steps = job["steps"]
    preparations = [step for step in steps if step.get("id") == "release_dist"]
    assert len(preparations) == 1, "Publishing needs a fresh download directory"
    prepare = preparations[0]
    download = next(
        step for step in steps if "download-artifact@" in step.get("uses", "")
    )
    publish = next(step for step in steps if "twine upload" in step.get("run", ""))
    assert steps.index(prepare) < steps.index(download) < steps.index(publish)
    assert download["with"]["path"] == "${{ steps.release_dist.outputs.path }}"
    assert publish["env"]["DIST_DIR"] == download["with"]["path"]
    tools, runner, dist = (tmp_path / name for name in ("tools", "runner temp", "dist"))
    for directory in (tools, runner, dist):
        directory.mkdir()
    stale = dist / "stale-0.1-py3-none-any.whl"
    stale.write_bytes(b"")
    recorder = tools / "uv"
    recorder.write_text(
        '#!/usr/bin/env bash\nprintf "%s\\0" "$@" > "$UPLOAD_ARGS"\n'
        'printf "%s" "$PWD" > "$UPLOAD_CWD"\n',
        encoding="utf-8",
        newline="\n",
    )
    recorder.chmod(0o755)
    env = dict(os.environ, PATH=f"{tools}{os.pathsep}{os.environ['PATH']}")
    env.update(
        RUNNER_TEMP=str(runner),
        UPLOAD_ARGS=str(tmp_path / "upload-args"),
        UPLOAD_CWD=str(tmp_path / "upload-cwd"),
    )
    destinations = []
    for attempt in range(2):
        output = tmp_path / f"output-{attempt}"
        env["GITHUB_OUTPUT"] = str(output)
        subprocess.run(
            ["bash", "-euo", "pipefail", "-c", prepare["run"]],
            cwd=tmp_path,
            env=env,
            check=True,
            capture_output=True,
            encoding="utf-8",
        )
        directory = Path(
            output.read_text(encoding="utf-8").strip().removeprefix("path=")
        )
        assert directory.is_dir() and directory.parent == runner
        assert not list(directory.iterdir())
        destinations.append(directory)
        current = directory / f"current-{attempt}-py3-none-any.whl"
        current.write_bytes(b"")
        env["DIST_DIR"] = str(directory)
        subprocess.run(
            ["bash", "-euo", "pipefail", "-c", publish["run"]],
            cwd=(
                runner
                if publish.get("working-directory") == "${{ runner.temp }}"
                else tmp_path
            ),
            env=env,
            check=True,
            capture_output=True,
            encoding="utf-8",
        )
        arguments = Path(env["UPLOAD_ARGS"]).read_bytes().split(b"\0")[:-1]
        assert arguments[:6] == [
            b"run",
            b"--no-project",
            b"--with",
            b"twine",
            b"twine",
            b"upload",
        ]
        # Compare in the shell's path namespace (Git Bash uses /c/... on Windows).
        expected_cwd = subprocess.run(
            ["bash", "-c", 'printf "%s" "$PWD"'],
            cwd=runner,
            capture_output=True,
            encoding="utf-8",
            check=True,
        ).stdout
        assert Path(env["UPLOAD_CWD"]).read_text(encoding="utf-8") == expected_cwd
        wheels = [os.fsdecode(arg) for arg in arguments if arg.endswith(b".whl")]
        assert [Path(wheel) for wheel in wheels] == [current]
        assert stale.exists()
    assert destinations[0] != destinations[1]


def _events(path: Path) -> dict:
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    return workflow["on"] if "on" in workflow else workflow[True]


def test_pr_gate_is_fast_only() -> None:
    """PRs run lint, the secret scan and touched-module tests (28 Oct 2026)."""
    jobs = load_workflow("ci.yml")["jobs"]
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
    """The nightly full run runs on GitHub's schedule (owner, 17 Dec 2026)."""
    for path in sorted(WORKFLOWS.glob("*.yml")):
        if path.name != NIGHTLY:
            assert "schedule" not in _events(path), path.name
    assert "schedule" in _events(WORKFLOWS / NIGHTLY)


def test_pr_validation_keeps_main_advisory_job_removals() -> None:
    workflow = yaml.safe_load((WORKFLOWS / "pr-validation.yml").read_text())
    assert "changelog-check" not in workflow["jobs"]
    assert "code-owners" not in workflow["jobs"]


@pytest.mark.parametrize(
    "filename,steps",
    [("ci.yml", 1), ("domain-matrix.yml", 4)],
)
def test_self_hosted_jobs_keep_the_uv_cache_on_the_host(
    filename: str, steps: int
) -> None:
    """Self-hosted runners neither download, upload nor prune the uv cache.

    They sit on metered lines and ~/.cache/uv outlives the job. ``enable-cache``
    stays true so setup-uv still exports UV_CACHE_DIR. Hosted runners keep the
    GitHub cache.
    """
    cached = [
        step["with"]
        for job in load_workflow(filename)["jobs"].values()
        for step in job.get("steps", [])
        if step.get("uses", "").startswith("astral-sh/setup-uv@")
        and "enable-cache" in step.get("with", {})
    ]
    assert len(cached) == steps
    for options in cached:
        assert options["enable-cache"] is True
        for environment, expected in (("self-hosted", False), ("github-hosted", True)):
            context = {"runner.environment": environment}
            for key in ("restore-cache", "save-cache"):
                expression = options[key].removeprefix("${{").removesuffix("}}")
                # Without the venv cache (its default) every step keeps the
                # original routing; with it, see the venv-cache contract tests.
                expression = expression.replace("!inputs.venv-cache", "True")
                assert _evaluate_expression(expression, context) is expected


def test_pr_cache_keeps_wheels_and_matches_only_the_nightly_warmer() -> None:
    def setup(filename, job):
        steps = load_workflow(filename)["jobs"][job]["steps"]
        return next(
            step["with"]
            for step in steps
            if step.get("uses", "").startswith("astral-sh/setup-uv@")
        )

    domain = setup("domain-matrix.yml", "test-domain")
    warm = setup(NIGHTLY, "warm-pr-cache")
    lint = setup("ci.yml", "lint")
    for options in (domain, warm, lint):
        assert options["python-version"] == "3.12"
        assert options["cache-dependency-glob"] == "uv.lock"
        assert options["prune-cache"] is False
    assert domain["cache-suffix"] == warm["cache-suffix"] == "test"
    assert lint["cache-suffix"] == "lint"


def test_nightly_caches_only_the_small_pr_install() -> None:
    """All-extras nightly jobs skip the uv cache; one job warms the PR cache."""
    cached = {
        job_id: step["with"]["enable-cache"]
        for job_id, job in load_workflow(NIGHTLY)["jobs"].items()
        for step in job.get("steps", [])
        if step.get("uses", "").startswith("astral-sh/setup-uv@")
        and "enable-cache" in step.get("with", {})
    }
    assert {job_id for job_id, on in cached.items() if on} == {"warm-pr-cache"}
