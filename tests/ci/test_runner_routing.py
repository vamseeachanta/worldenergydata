"""Pin the architecture of each trusted job and the hosted PR fallback."""

import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
BULK_PREFIX = (
    "${{ (github.event_name == 'push' || github.event_name == 'workflow_dispatch') "
    "&& fromJSON('"
)
DOMAIN_PREFIX = (
    "${{ (github.event_name != 'push' || github.ref != 'refs/heads/main') && "
    + BULK_PREFIX.removeprefix("${{ ")
)
FORK_SUFFIX = "') || 'ubuntu-latest' }}"
BULK_ROUTING = BULK_PREFIX + '["self-hosted","Linux"]' + FORK_SUFFIX
WORKFLOWS = [
    ("ci.yml", 6),
    ("docs.yml", 1),
    ("brand-guard.yml", 1),
    ("wheel-ownership.yml", 1),
    ("pr-validation.yml", 4),
    ("domain-matrix.yml", 2),
]
X64_ONLY = {
    "full-suite",
    "f821-inventory",
    "type-check",
    "dependency-audit",
    "performance-benchmark",
}
DOMAIN_X64_ONLY = {"test-domain"}
LIGHTWEIGHT_PR_JOBS = [
    ("pr-validation.yml", "pr-title"),
    ("pr-validation.yml", "file-size"),
    ("pr-validation.yml", "sensitive-files"),
    ("pr-validation.yml", "pack-lint"),
    ("domain-matrix.yml", "discover"),
]


def _local_jobs(filename):
    workflow = yaml.safe_load(
        (ROOT / ".github" / "workflows" / filename).read_text(encoding="utf-8")
    )
    return {name: job for name, job in workflow["jobs"].items() if "uses" not in job}


def _required_labels(selector):
    if isinstance(selector, str):
        selector = " ".join(selector.split())
        prefix = next(
            p for p in (BULK_PREFIX, DOMAIN_PREFIX) if selector.startswith(p)
        )
        assert selector.endswith(FORK_SUFFIX)
        selector = json.loads(selector.removeprefix(prefix).removesuffix(FORK_SUFFIX))
    return {label.casefold() for label in selector}


@pytest.mark.parametrize("filename, job_count", WORKFLOWS)
def test_linux_runner_routing(filename, job_count):
    """Hand count: 6 + 1 + 1 + 1 + 4 + 2 = 15 local jobs.

    Compatible jobs request Linux; frozen all-extras jobs retain Linux x64.
    Only a push or manual dispatch can select the Linux pool.
    The local reusable domain workflow owns two of these selectors.
    """
    jobs = _local_jobs(filename)
    assert len(jobs) == job_count
    prefix = BULK_PREFIX
    for name, job in jobs.items():
        if filename == "pr-validation.yml":
            assert job["runs-on"] == "ubuntu-latest"
        elif filename == "domain-matrix.yml" and name in DOMAIN_X64_ONLY:
            assert " ".join(job["runs-on"].split()) == (
                DOMAIN_PREFIX + '["self-hosted","x64","linux"]' + FORK_SUFFIX
            ), name
        else:
            assert " ".join(job["runs-on"].split()) == (
                prefix + '["self-hosted","Linux"]' + FORK_SUFFIX
            ), name


@pytest.mark.parametrize("filename, job_id", LIGHTWEIGHT_PR_JOBS)
def test_lightweight_pr_jobs_keep_hosted_routing(filename, job_id):
    """Pin each moved job and preserve the exact fork-isolation expression."""
    selector = _local_jobs(filename)[job_id]["runs-on"]
    expected = "ubuntu-latest" if filename == "pr-validation.yml" else BULK_ROUTING
    assert " ".join(selector.split()) == expected


@pytest.mark.parametrize("job_id", sorted(DOMAIN_X64_ONLY))
def test_domain_tests_stay_x64(job_id):
    """CAD-dependent tests retain the existing x64 policy."""
    selector = _local_jobs("domain-matrix.yml")[job_id]["runs-on"]
    assert " ".join(selector.split()) == (
        DOMAIN_PREFIX + '["self-hosted","x64","linux"]' + FORK_SUFFIX
    )


def test_nightly_full_run_preserves_cad_architecture():
    """The frozen CAD dependency has no ARM64 build."""
    jobs = _local_jobs("main-full-run.yml")
    frozen_jobs = {
        name
        for name, job in jobs.items()
        if any(
            "uv sync --frozen --all-extras" in step.get("run", "")
            for step in job["steps"]
        )
    }
    assert frozen_jobs == X64_ONLY
    for name, job in jobs.items():
        if name in X64_ONLY:
            assert 'fromJSON(\'["self-hosted","Linux","X64"]\')' in job["runs-on"], name
        elif name in {"lockfile", "docs", "build", "security-deep"}:
            assert 'fromJSON(\'["self-hosted","Linux"]\')' in job["runs-on"], name


@pytest.mark.parametrize("filename, job_count", WORKFLOWS)
@pytest.mark.parametrize("architecture", ["X64", "ARM64"])
def test_linux_runner_label_matching(filename, job_count, architecture):
    """Both Linux architectures match compatible jobs; ARM64 cannot take CAD jobs."""
    runner_labels = {"self-hosted", "linux", architecture.casefold()}
    jobs = _local_jobs(filename)
    assert len(jobs) == job_count
    for name, job in jobs.items():
        if filename == "pr-validation.yml":
            assert job["runs-on"] == "ubuntu-latest"
            continue
        x64_only = filename == "domain-matrix.yml" and name in DOMAIN_X64_ONLY
        matches = _required_labels(job["runs-on"]) <= runner_labels
        assert matches == (not x64_only or architecture == "X64"), name
