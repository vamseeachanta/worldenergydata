# ABOUTME: PR fast gate (28 Oct 2026): core paths no longer fan out the whole tree on PRs.
# ABOUTME: Dispatch keeps the full fan-out; quarantine parsing matches the conftest.

"""Tests for the fast-gate mode of scripts/ci/select_test_targets.py."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SELECTOR = REPO_ROOT / "scripts" / "ci" / "select_test_targets.py"
sys.path.insert(0, str(REPO_ROOT / "scripts" / "ci"))

from select_test_targets import (  # noqa: E402
    ALWAYS_XDIST,
    is_fast_gate,
    select,
    select_fast,
    to_matrix,
)


@pytest.mark.parametrize("path", ["pyproject.toml", "uv.lock", "tests/conftest.py"])
def test_core_change_on_pr_runs_always_on_set_not_full_tree(path):
    assert select([path], REPO_ROOT)["scope"] == "full"
    r = select_fast([path], REPO_ROOT)
    assert r["scope"] == "modules"
    assert r["xdist"] == [t for t in ALWAYS_XDIST if (REPO_ROOT / t).exists()]
    assert r["seq"] == []


@pytest.mark.parametrize(
    "path",
    [
        "scripts/ci/select_test_targets.py",
        ".github/workflows/ci.yml",
        ".github/workflows/main-full-run.yml",
    ],
)
def test_ci_tooling_change_on_pr_runs_ci_contract_suite(path):
    r = select_fast([path], REPO_ROOT)
    assert r["scope"] == "modules"
    assert "tests/ci" in r["xdist"]
    m = to_matrix([path], REPO_ROOT, fast=True)
    assert [s["name"] for s in m["include"]] == ["_always", "ci"]


@pytest.mark.slow
@pytest.mark.parametrize(
    "path",
    [
        "src/worldenergydata/engine.py",
        "packages/worldenergydata-core/src/worldenergydata/common/units.py",
    ],
)
def test_shared_code_change_on_pr_adds_the_modules_that_import_it(path):
    """Owner, 17 Dec 2026: shared code runs smoke + its importers' tests."""
    assert select([path], REPO_ROOT)["scope"] == "full"
    r = select_fast([path], REPO_ROOT)
    assert r["scope"] == "modules"
    always = [t for t in ALWAYS_XDIST if (REPO_ROOT / t).exists()]
    # An always-on test file drops out when its importer directory is selected.
    for t in always:
        assert t in r["xdist"] or any(t.startswith(d + "/") for d in r["xdist"]), t
    extra = [t for t in r["xdist"] if t not in always]
    assert extra and all(t.startswith("tests/unit/") for t in extra)
    # Never the whole tree.
    assert len(extra) < len(list((REPO_ROOT / "tests" / "unit").iterdir())) // 2


def test_importer_scan_finds_direct_users():
    from select_test_targets import importer_modules

    found = importer_modules(
        ["packages/worldenergydata-core/src/worldenergydata/common/finance.py"],
        REPO_ROOT,
    )
    assert "economics" in found and "common" not in found


def test_wide_shared_change_is_packed_into_a_bounded_number_of_jobs():
    from select_test_targets import MAX_PR_SHARDS

    m = to_matrix(
        ["packages/worldenergydata-core/src/worldenergydata/common/logging.py"],
        REPO_ROOT,
        fast=True,
    )
    assert m["include"][0]["name"] == "_always"
    assert 1 < len(m["include"]) <= MAX_PR_SHARDS + 1
    targets = " ".join(s["targets"] for s in m["include"][1:]).split()
    assert len(targets) == len(set(targets))


def test_core_plus_module_change_keeps_the_module_shard():
    m = to_matrix(
        ["pyproject.toml", "src/worldenergydata/hse/grounding.py"], REPO_ROOT, fast=True
    )
    assert m["scope"] == "modules"
    assert [s["name"] for s in m["include"]] == ["_always", "unit-hse"]


def test_non_core_selection_preserves_fast_targets():
    paths = ["src/worldenergydata/hse/grounding.py"]
    assert select_fast(paths, REPO_ROOT) == {
        "scope": "modules",
        "xdist": ALWAYS_XDIST + ["tests/unit/hse"],
        "seq": [],
    }
    assert set(select_fast(paths, REPO_ROOT)["xdist"]) <= set(
        select(paths, REPO_ROOT)["xdist"]
    )
    for paths in (
        ["README.md"],
        ["config/repo_structure.yml"],
        ["tests/integration/modules/bsee/test_x.py"],
    ):
        assert select_fast(paths, REPO_ROOT) == select(paths, REPO_ROOT)


def test_full_fan_out_is_kept_outside_pull_requests():
    m = to_matrix(["uv.lock"], REPO_ROOT)
    assert m["scope"] == "full"
    assert len(m["include"]) > 10


@pytest.mark.parametrize(
    "event,expected",
    [
        ("pull_request", True),
        ("push", True),
        ("workflow_dispatch", False),
        (None, False),
    ],
)
def test_fast_gate_follows_the_event(event, expected):
    environ = {} if event is None else {"GITHUB_EVENT_NAME": event}
    assert is_fast_gate(environ) is expected


@pytest.mark.parametrize(
    "event,scope", [("pull_request", "modules"), ("push", "modules")]
)
def test_cli_emits_fast_matrix_for_pull_requests(tmp_path, event, scope):
    changed = tmp_path / "changed.txt"
    changed.write_text("uv.lock\n", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(SELECTOR), "--emit-matrix", "--files-from", str(changed)],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, "GITHUB_EVENT_NAME": event},
    )
    lines = dict(line.split("=", 1) for line in result.stdout.splitlines())
    assert lines["scope"] == scope
    assert json.loads(lines["matrix"])["include"]


def test_quarantine_file_parses_with_reasons_and_deselects(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "wed_tests_conftest", REPO_ROOT / "tests" / "conftest.py"
    )
    conftest = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(conftest)
    entries = conftest._load_quarantine()
    for node_id, (reason, _deselect) in entries.items():
        assert node_id.startswith("tests/") and "::" in node_id, node_id
        assert reason.startswith("quarantined: ") and len(reason) > 13, node_id
    # Nothing is removed from the run today. The "deselect:" comment is still
    # supported, so check it on a sample list.
    assert [node for node, (_r, d) in entries.items() if d] == []
    sample = tmp_path / "quarantine.txt"
    sample.write_text(
        "# group reason\n"
        "tests/a.py::test_fails\n"
        "tests/b.py::test_crashes  # deselect: stops the worker\n",
        encoding="utf-8",
    )
    parsed = conftest._load_quarantine(sample)
    assert parsed["tests/a.py::test_fails"] == ("quarantined: group reason", False)
    assert [node for node, (_r, d) in parsed.items() if d] == [
        "tests/b.py::test_crashes"
    ]
    # Both historical spellings collapse to one canonical entry.
    assert conftest._canonical_node_id("unit/cli/x.py::t") == "tests/unit/cli/x.py::t"


@pytest.mark.parametrize(
    "path, target",
    [
        ("reports/capabilities/pdf/new.html", "tests/test_capability_onepagers.py"),
        (
            "reports/field_benchmark/_facts.json",
            "tests/unit/production/unified/test_benchmark_hub.py",
        ),
        (
            "scripts/reporting/build_wenergymix_report.py",
            "tests/unit/energy_mix/test_module_report.py",
        ),
        (
            "docs/reports/modules/wvalidation/index.html",
            "tests/unit/reports/test_validation_module_report.py",
        ),
        ("scripts/lower_tertiary/build_dc_drilldown.py", "tests/unit/lower_tertiary"),
        ("reports/hse/new.html", "tests/repo_structure/test_report_inventory.py"),
    ],
)
def test_publication_inputs_select_regeneration(path, target):
    assert target in select_fast([path], REPO_ROOT)["xdist"]


def test_fast_bsee_matrix_covers_both_filename_patterns_and_new_directories(tmp_path):
    """Two direct tests and two nested suites, each collected exactly once."""
    folder = tmp_path / "tests/unit/bsee"
    for relative in (
        "test_root.py",
        "more_test.py",
        "helper.py",
        "analysis/test_nested.py",
        "new/deeper/nested_test.py",
    ):
        path = folder / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    changed = ["tests/unit/bsee/test_root.py"]
    assert select_fast(changed, tmp_path)["xdist"] == ["tests/unit/bsee"]
    parts = to_matrix(changed, tmp_path, fast=True)["include"]
    assert len(parts) == 2
    assert len({part["name"] for part in parts}) == 2
    assert all(part["mode"] == "xdist" for part in parts)
    assert sorted(t for part in parts for t in part["targets"].split()) == [
        "tests/unit/bsee/analysis",
        "tests/unit/bsee/more_test.py",
        "tests/unit/bsee/new",
        "tests/unit/bsee/test_root.py",
    ]
    assert to_matrix(changed, tmp_path)["include"] == [
        {"name": "unit-bsee", "targets": "tests/unit/bsee", "mode": "xdist"}
    ]


def test_fast_bsee_matrix_falls_back_to_directory_for_unquoted_paths(tmp_path):
    folder = tmp_path / "tests/unit/bsee"
    (folder / "extra").mkdir(parents=True)
    (folder / "extra/test_nested.py").touch()
    (folder / "test_with spaces.py").touch()
    parts = to_matrix(["tests/unit/bsee/test_with spaces.py"], tmp_path, fast=True)
    assert [part["targets"] for part in parts["include"]] == ["tests/unit/bsee"]


def test_bsee_uses_no_extra_job_at_the_cap(tmp_path):
    from select_test_targets import MAX_PR_SHARDS

    modules = ["bsee", *(f"other{i}" for i in range(MAX_PR_SHARDS - 1))]
    changed = [f"tests/unit/{name}/test_root.py" for name in modules]
    for relative in [*changed, "tests/unit/bsee/analysis/test_nested.py"]:
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    parts = to_matrix(changed, tmp_path, fast=True)["include"]
    assert sorted(part["targets"] for part in parts) == [
        f"tests/unit/{name}" for name in sorted(modules)
    ]
