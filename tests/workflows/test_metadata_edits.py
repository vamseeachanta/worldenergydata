"""Title and body edits start no checks; retargets rerun the full gate (batch c146).

GitHub cannot filter ``pull_request`` ``edited`` events by the changed field, so
CI and PR Validation no longer subscribe to edits at all. pr-retarget.yml is the
only edit subscriber: its two jobs call both workflows when the base changed
and are skipped otherwise. A skipped job there carries a non-required name, so
it can never stand in for a failed required check on the same head commit
(the problem #2551 fixed by running everything on every edit).
"""

import re
from copy import deepcopy
from functools import cache
from pathlib import Path

import pytest
import yaml

from tests.workflows.test_ci_triggers import _evaluate_expression, _render

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github/workflows"
# Compare literal names. GitHub can expose an unevaluated name on a skipped job.
REQUIRED = {
    "ci.yml": {
        "lint-gate": "Lint",
        "security-gate": "Security Scan",
        "pr-gate": "Test (PR gate)",
    },
    "pr-validation.yml": {"sensitive-files": "Check Sensitive Files"},
}
KEPT_VALIDATION = {
    "sensitive-files": "Check Sensitive Files",
    "pack-lint": "Lint Changed Knowledge Packs",
}
RETARGET = "pr-retarget.yml"
CALLS = {
    "ci": "./.github/workflows/ci.yml",
    "validation": "./.github/workflows/pr-validation.yml",
}
MARKER = {"from": ""}
# (changes payload, whether the gate reruns)
EDITS = [
    ({"base": {"ref": {"from": "main"}}}, True),
    ({"base": MARKER, "title": MARKER, "body": MARKER}, True),
    ({"base": MARKER, "title": MARKER}, True),
    ({}, True),  # Unrecognized edit: run the full gate.
    ({"title": MARKER}, False),
    ({"body": MARKER}, False),
    ({"title": MARKER, "body": MARKER}, False),
]


@cache
def workflow(filename):
    return yaml.safe_load((WORKFLOWS / filename).read_text(encoding="utf-8"))


def triggers(filename):
    config = workflow(filename)
    return config.get("on", config.get(True))


def evaluate(condition, context):
    return _evaluate_expression(
        condition.strip().removeprefix("${{").removesuffix("}}"), context
    )


def code_job_runs(job):
    """Evaluate a PR validation job for an ordinary update (synchronize).

    The hygiene workflow tests import this; #2604 removed it with the edit
    contexts, which left three test modules failing at collection.
    """
    context = {
        "github.workflow": workflow("pr-validation.yml")["name"],
        "github.event_name": "pull_request",
        "github.event.action": "synchronize",
        "github.event.pull_request.number": 17,
        "github.ref": "refs/pull/17/merge",
        "github.run_id": 101,
        "github.run_attempt": "1",
    }
    return bool(evaluate(job.get("if", "True"), context))


def edit_context(changes, run_id=101):
    return {
        "github.workflow": workflow(RETARGET)["name"],
        "github.event_name": "pull_request",
        "github.event.action": "edited",
        "github.event.pull_request.number": 17,
        "github.ref": "refs/pull/17/merge",
        "github.run_id": run_id,
        "github.run_attempt": "1",
        **{f"github.event.changes.{key}": value for key, value in changes.items()},
    }


def test_validate_pr_title_job_is_removed():
    jobs = workflow("pr-validation.yml")["jobs"]
    assert {job: spec["name"] for job, spec in jobs.items()} == KEPT_VALIDATION
    for path in WORKFLOWS.glob("*.y*ml"):
        # Decoded values only: the history comment may name the old job.
        text = "\n".join(workflow_strings(workflow(path.name)))
        assert "action-semantic-pull-request" not in text, path
        assert "Validate PR Title" not in text, path


@pytest.mark.parametrize("filename", REQUIRED)
def test_gate_workflows_ignore_edits_and_accept_calls(filename):
    assert triggers(filename)["pull_request"] == {
        "types": ["opened", "synchronize", "reopened"]
    }
    assert "workflow_call" in triggers(filename)
    jobs = workflow(filename)["jobs"]
    for job_id, name in REQUIRED[filename].items():
        assert jobs[job_id]["name"] == name


def test_only_the_retarget_workflow_subscribes_to_edits():
    listeners = set()
    for path in WORKFLOWS.glob("*.y*ml"):
        on = triggers(path.name)
        assert "pull_request_target" not in on, path
        if "edited" in (on.get("pull_request") or {}).get("types", []):
            listeners.add(path.name)
    assert listeners == {RETARGET}
    assert triggers(RETARGET) == {"pull_request": {"types": ["edited"]}}


@pytest.mark.parametrize("changes,reruns", EDITS)
def test_retarget_reruns_both_gates_and_title_edits_run_nothing(changes, reruns):
    jobs = workflow(RETARGET)["jobs"]
    assert {job: spec["uses"] for job, spec in jobs.items()} == CALLS
    context = edit_context(changes)
    for job in jobs.values():
        assert bool(evaluate(job["if"], context)) is reruns


def test_retarget_check_names_cannot_claim_required_names():
    """A skipped caller's checks are prefixed with its name, never a bare required one."""
    required = {name for names in REQUIRED.values() for name in names.values()}
    for job in workflow(RETARGET)["jobs"].values():
        assert job["name"] not in required
        assert "${{" not in job["name"]


def test_retarget_grants_what_the_called_jobs_need():
    """A caller's permissions cap the called workflow's jobs."""
    jobs = workflow(RETARGET)["jobs"]
    assert workflow(RETARGET)["permissions"] == {"contents": "read"}
    assert jobs["ci"]["permissions"] == {"contents": "read", "actions": "read"}
    assert jobs["validation"]["permissions"] == {"contents": "read"}
    needed = {}
    for name in ("ci.yml", "pr-validation.yml"):
        for job in workflow(name)["jobs"].values():
            for scope, level in (job.get("permissions") or {}).items():
                needed.setdefault(scope, set()).add(level)
    assert needed.keys() <= {"contents", "actions"}
    assert all(levels <= {"read"} for levels in needed.values())


def test_called_groups_never_collide_with_code_runs():
    """Called workflows render their concurrency with the caller's name."""
    edit = edit_context({"base": MARKER})
    code = {**edit, "github.event.action": "synchronize"}
    groups = set()
    for name, code_name in (("ci.yml", "CI"), ("pr-validation.yml", "PR Validation")):
        concurrency = workflow(name)["concurrency"]
        retarget_group = _render(concurrency["group"], edit)
        code_group = _render(
            concurrency["group"], {**code, "github.workflow": code_name}
        )
        assert retarget_group.startswith("PR retarget-")
        assert retarget_group != code_group
        groups.add(retarget_group)
    assert len(groups) == 2
    assert "concurrency" not in workflow(RETARGET)


def workflow_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from workflow_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from workflow_strings(item)


def test_no_workflow_reads_pr_text():
    """Change-marker presence is allowed. The current and previous text are inputs."""
    for path in WORKFLOWS.glob("*.y*ml"):
        config = deepcopy(workflow(path.name))
        # Inspect the decoded YAML strings so quoting cannot hide a property.
        text = "\n".join(workflow_strings(config))
        # Normalize bracket-property notation as well as dot-property notation.
        text = re.sub(r"""\[\s*['"](\w+)['"]\s*\]""", r".\1", text)
        assert not re.search(r"pull_request\s*\.\s*(title|body)\b", text, re.I), path
        markers = r"changes\s*\.\s*(title|body)\b"
        text = re.sub(markers + r"\s*[!=]=\s*null\b", "", text, flags=re.I)
        assert not re.search(markers, text, re.I), path
        assert not re.search(
            r"gh\s+pr\s+view[^\n]*--json[^\n]*(body|title)\b", text, re.I
        ), path
