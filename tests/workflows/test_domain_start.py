"""Exercise the PR domain split and the result checks from the workflow."""

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github/workflows"
JOBS = yaml.safe_load((WORKFLOWS / "domain-matrix.yml").read_text())["jobs"]
SHARDS = [
    {"name": "_always", "targets": "tests/contracts", "mode": "xdist"},
    {"name": "ci", "targets": "tests/ci", "mode": "xdist"},
    {"name": "unit-a", "targets": "tests/unit/a", "mode": "xdist"},
    {"name": "seq-b", "targets": "tests/integration/modules/b", "mode": "seq"},
]


def split(tmp_path, shards, slot="", early=True):
    job = JOBS["early" if slot else "discover"]
    step = next(s for s in job["steps"] if s.get("id") == "partition")
    output = tmp_path / f"outputs-{slot}"
    subprocess.run(
        ["bash", "-e", "-c", step["run"]],
        env=dict(
            os.environ,
            EARLY=str(early).lower(),
            SLOT=slot,
            LIMIT="10",
            MATRIX=json.dumps({"include": shards}),
            GITHUB_OUTPUT=str(output),
        ),
        check=True,
    )
    return dict(line.split("=", 1) for line in output.read_text().splitlines())


@pytest.mark.parametrize("count", [1, 2, 4])
def test_each_selected_domain_runs_once(tmp_path, count):
    selected = SHARDS[:count]
    discovery = split(tmp_path, selected)
    early = [split(tmp_path, selected, str(i)) for i in (0, 1)]
    for i, worker in enumerate(early):
        assert worker[f"plan{i}"] == discovery["plan"]
    started = [json.loads(s["entry"]) for s in early if s.get("entry")]
    remaining = json.loads(discovery["matrix"])["include"]
    assert discovery["parallel"] == "8"
    assert started == selected[:2]
    assert started + remaining == selected
    assert discovery["remaining"] == ("true" if count > 2 else "false")


def test_normal_matrix_is_unchanged(tmp_path):
    result = split(tmp_path, SHARDS, early=False)
    assert json.loads(result["matrix"]) == {"include": SHARDS}
    assert result["remaining"] == "true"
    assert result["parallel"] == "10"


def test_early_workers_share_selector_and_test_steps():
    early, normal = JOBS["early"], JOBS["test-domain"]
    caller = yaml.safe_load((WORKFLOWS / "ci.yml").read_text())["jobs"]["domain-tests"]
    assert (
        caller["with"]["early-domains"] == "${{ github.event_name == 'pull_request' }}"
    )
    assert early["if"] == "inputs.early-domains"
    assert not early.get("needs")
    assert early["strategy"] == {"fail-fast": False, "matrix": {"slot": [0, 1]}}
    assert early["steps"][:4] == JOBS["discover"]["steps"]
    assert early["steps"][4:] == normal["steps"][1:]
    assert normal["if"] == "needs.discover.outputs.remaining == 'true'"
    assert early["outputs"] == {
        f"plan{i}": "${{ steps.partition.outputs.plan" + str(i) + " }}" for i in (0, 1)
    }


@pytest.mark.parametrize(
    "changes,passes",
    [
        ({}, True),
        (
            {"REMAINING": "true", "MATRIX_SIZE": "4", "TEST_DOMAIN_RESULT": "success"},
            True,
        ),
        ({"MATRIX_SIZE": "3"}, False),
        ({"REMAINING": "true"}, False),
        ({"REMAINING": ""}, False),
        ({"TEST_DOMAIN_RESULT": "failure"}, False),
        ({"EARLY_RESULT": "failure"}, False),
        ({"EARLY_RESULT": "cancelled"}, False),
        ({"EARLY_RESULT": "skipped"}, False),
        ({"DISCOVER_RESULT": "failure"}, False),
        ({"PLAN0": ""}, False),
        ({"PLAN1": "other"}, False),
        ({"MATRIX_SIZE": "0"}, False),
        ({"MATRIX_SIZE": "bad"}, False),
        (
            {
                "EARLY": "false",
                "EARLY_RESULT": "skipped",
                "REMAINING": "true",
                "TEST_DOMAIN_RESULT": "success",
            },
            True,
        ),
        ({"EARLY": "false", "EARLY_RESULT": "skipped"}, False),
    ],
)
def test_aggregate_fails_closed(tmp_path, changes, passes):
    step = JOBS["aggregate"]["steps"][-1]
    env = dict(
        os.environ,
        RUNNER_TEMP=str(tmp_path),
        EARLY="true",
        EARLY_RESULT="success",
        DISCOVER_RESULT="success",
        TEST_DOMAIN_RESULT="skipped",
        PLAN="same",
        PLAN0="same",
        PLAN1="same",
        REMAINING="false",
        MATRIX_SIZE="2",
        ENFORCE_CONTRACT="true",
        SCOPE="modules",
    )
    result = subprocess.run(["bash", "-e", "-c", step["run"]], env=env | changes)
    assert (result.returncode == 0) == passes
