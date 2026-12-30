# ABOUTME: Drift guard for the PR-gate test selector (#496).
# ABOUTME: Fails if any tests/unit/<module> stops being selected, or routing regresses.

"""Tests for scripts/ci/select_test_targets.py."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "ci"))

from select_test_targets import (  # noqa: E402
    ALWAYS_XDIST,
    _has_tests,
    select,
    select_fast,
    to_matrix,
)

from tests.ci.test_package_closure import member  # noqa: E402


def _unit_modules() -> list[str]:
    base = REPO_ROOT / "tests" / "unit"
    return sorted(
        d.name for d in base.iterdir() if d.is_dir() and d.name != "__pycache__"
    )


def test_core_change_runs_full_tree():
    r = select(["src/worldenergydata/engine.py"], REPO_ROOT)
    assert r["scope"] == "full"
    assert "tests/integration" in r["seq"] and "tests/performance" in r["seq"]


def test_selector_self_change_is_core():
    assert select(["scripts/ci/select_test_targets.py"], REPO_ROOT)["scope"] == "full"


@pytest.mark.parametrize(
    "path",
    [
        "scripts/hf_export/publish_explorer_refresh_to_hf.py",
        "reports/field-atlas/atlas_template.html",
        "reports/field-atlas/index.html",
        "reports/lower_tertiary/lifecycle/_performance.json",
        "reports/lower_tertiary/parametric/lt_economics_parametric.json",
        "reports/field-atlas/results/explorer_results_bundle.json",
    ],
)
def test_economics_release_inputs_always_run_site_contracts(path):
    result = select([path], REPO_ROOT)
    assert "tests/unit/site" in result["xdist"]


def test_hse_change_is_module_scoped_not_full():
    r = select(["src/worldenergydata/hse/grounding.py"], REPO_ROOT)
    assert r["scope"] == "modules"
    assert "tests/unit/hse" in r["xdist"]
    # the always-on cross-cutting set is always present
    assert all(t in r["xdist"] for t in ALWAYS_XDIST)


def test_carved_domain_member_change_routes_to_its_shard_not_full():
    """A change under a carved uv workspace member
    (packages/worldenergydata-<domain>/src/worldenergydata/<domain>/) is
    module-scoped to that domain's shard, NOT the full tree (ADR 0001 Phase 2,
    #529)."""
    r = select(
        ["packages/worldenergydata-sodir/src/worldenergydata/sodir/api.py"],
        REPO_ROOT,
    )
    assert r["scope"] == "modules"
    assert "tests/unit/sodir" in r["xdist"]
    assert all(t in r["xdist"] for t in ALWAYS_XDIST)


def test_bsee_cluster_member_routes_each_subpackage_to_its_own_shard():
    """The coupled BSEE cluster ships FOUR subpackages in one member
    (packages/worldenergydata-bsee/ -> bsee, lower_tertiary, hse,
    well_production_dashboard). A change to ANY inner subpackage must route to
    THAT subpackage's shard (tests/unit/<subpkg>), not the member name's shard
    and not the full tree (ADR 0001 Phase 2 batch 3, #529)."""
    for subpkg in (
        "bsee",
        "lower_tertiary",
        "hse",
        "well_production_dashboard",
    ):
        r = select(
            [f"packages/worldenergydata-bsee/src/worldenergydata/{subpkg}/x.py"],
            REPO_ROOT,
        )
        assert r["scope"] == "modules", subpkg
        assert f"tests/unit/{subpkg}" in r["xdist"], subpkg
        assert all(t in r["xdist"] for t in ALWAYS_XDIST), subpkg


def test_fdas_own_member_routes_to_fdas_shard():
    """fdas was carved out of the bsee cluster into its own member
    (packages/worldenergydata-fdas/, #714). Its distribution name equals its
    subpackage name (fdas), so _PACKAGE_MEMBER_RE routes it automatically to
    tests/unit/fdas — WITHOUT a _CLUSTER_MEMBER_RE entry."""
    r = select(
        ["packages/worldenergydata-fdas/src/worldenergydata/fdas/analysis/cashflow.py"],
        REPO_ROOT,
    )
    assert r["scope"] == "modules"
    assert "tests/unit/fdas" in r["xdist"]
    assert all(t in r["xdist"] for t in ALWAYS_XDIST)


def test_core_member_change_still_runs_full_tree():
    """worldenergydata-core ships worldenergydata/common (name != subpackage),
    so it must NOT match the per-domain member regex and must stay full-tree."""
    r = select(
        ["packages/worldenergydata-core/src/worldenergydata/common/config.py"],
        REPO_ROOT,
    )
    assert r["scope"] == "full"


def test_noncode_only_change_skips_full_tree():
    assert (
        "tests/repo_structure/test_report_inventory.py"
        in select(["reports/hse/x.html"], REPO_ROOT)["xdist"]
    )
    for path in ("notebooks/demo.ipynb", "README.md"):
        r = select([path], REPO_ROOT)
        assert r["scope"] == "skip", path
        # skip still runs the cheap always-on set, never module/full dirs
        assert r["xdist"] == [t for t in ALWAYS_XDIST if (REPO_ROOT / t).exists()]


def test_config_repo_structure_routes_to_its_contract():
    r = select(["config/repo_structure.yml"], REPO_ROOT)
    assert r["scope"] == "modules"
    assert "tests/repo_structure" in r["xdist"]


@pytest.mark.parametrize(
    "paths",
    [
        [".gitattributes"],
        ["scripts/maintenance/classify_report_inventory.py"],
        ["docs/modules/report-inventory.csv"],
        ["tests/repo_structure/test_report_inventory.py"],
        ["tests/repo_structure/test_new_contract.py"],
        [
            ".gitattributes",
            "scripts/maintenance/classify_report_inventory.py",
            "tests/repo_structure/test_report_inventory.py",
        ],
    ],
)
def test_inventory_changes_select_structure_and_byte_check(paths):
    # The suite includes test_committed_csv_matches, which invokes --check.
    result = select(paths, REPO_ROOT)
    assert result["scope"] == "modules"
    assert result["xdist"].count("tests/repo_structure") == 1
    matrix = to_matrix(paths, REPO_ROOT)
    assert matrix["scope"] == "modules"
    targets = [t for shard in matrix["include"] for t in shard["targets"].split()]
    assert targets.count("tests/repo_structure") == 1


@pytest.mark.parametrize("module", _unit_modules())
def test_every_unit_module_is_selected(module):
    """Drift guard: a change under any tests/unit/<module> must be module-scoped
    and pull in that module's dir (no module silently regresses to full/skip)."""
    r = select([f"tests/unit/{module}/test_smoke.py"], REPO_ROOT)
    assert r["scope"] == "modules"
    assert f"tests/unit/{module}" in r["xdist"]


def test_integration_module_adds_seq_target():
    r = select(["tests/integration/modules/bsee/test_x.py"], REPO_ROOT)
    if (REPO_ROOT / "tests/integration/modules/bsee").is_dir():
        assert "tests/integration/modules/bsee" in r["seq"]


# --- Matrix-emitter (domain fan-out) tests ---


def _names(m: dict) -> set[str]:
    return {s["name"] for s in m["include"]}


def test_matrix_is_never_empty_on_skip():
    """Docs-only change still yields the always-on shard (matrix never empty)."""
    m = to_matrix(["README.md"], REPO_ROOT)
    assert m["scope"] == "skip"
    assert m["include"], "matrix must never be empty (CI matrix would error)"
    assert _names(m) == {"_always"}


def test_matrix_module_scope_one_shard_per_domain():
    m = to_matrix(
        ["src/worldenergydata/hse/x.py", "src/worldenergydata/sodir/y.py"],
        REPO_ROOT,
    )
    assert m["scope"] == "modules"
    names = _names(m)
    assert "_always" in names
    assert "unit-hse" in names and "unit-sodir" in names
    # always-on dirs are not duplicated into their own shards
    assert "unit-core" not in names and "unit-common" not in names


def test_matrix_full_scope_fans_out_every_unit_domain_with_tests():
    """A core change fans out to one shard per tests/unit/<domain> that has
    tests; pure support dirs (no test files) are excluded to avoid empty shards."""
    m = to_matrix(["uv.lock"], REPO_ROOT)
    assert m["scope"] == "full"
    names = _names(m)
    base = REPO_ROOT / "tests" / "unit"
    for module in _unit_modules():
        if _has_tests(base / module):
            assert f"unit-{module}" in names, f"{module} missing from full matrix"
        else:
            assert f"unit-{module}" not in names, f"{module} is an empty shard"


def test_matrix_full_scope_excludes_non_test_support_dirs():
    """Support dirs under tests/ (fixtures/helpers/mocks/...) must not become
    shards when they contain no test files."""
    m = to_matrix(["uv.lock"], REPO_ROOT)
    names = _names(m)
    for support in ("fixtures", "helpers", "mocks"):
        d = REPO_ROOT / "tests" / support
        if d.is_dir() and not _has_tests(d):
            assert support not in names, f"{support} should not be a shard"


def test_matrix_shards_have_required_fields():
    m = to_matrix(["uv.lock"], REPO_ROOT)
    for shard in m["include"]:
        assert set(shard) >= {"name", "targets", "mode"}
        assert shard["mode"] in {"xdist", "seq"}
        assert shard["targets"].strip()


def test_matrix_targets_only_existing_dirs_in_module_scope():
    m = to_matrix(["src/worldenergydata/subsea/x.py"], REPO_ROOT)
    for shard in m["include"]:
        for tgt in shard["targets"].split():
            assert (REPO_ROOT / tgt).exists(), f"{tgt} does not exist"


@pytest.mark.parametrize(
    "path",
    [
        ".gitleaks.toml",
        ".gitleaksignore",
        ".pre-commit-config.yaml",
        "tests/governance/test_gitleaks_config.py",
    ],
)
def test_governance_always_selected(path):
    result = select([path], REPO_ROOT)
    assert "tests/governance" in result["xdist"]
    matrix = to_matrix([path], REPO_ROOT)
    assert any(
        "tests/governance" in shard["targets"].split() for shard in matrix["include"]
    )


@pytest.mark.parametrize(
    "path,scope",
    [
        ("README.md", "skip"),
        ("src/worldenergydata/hse/grounding.py", "modules"),
        ("tests/governance/test_gitleaks_config.py", "skip"),
        ("pyproject.toml", "full"),
    ],
)
def test_matrix_runs_governance_once_for_every_scope(path, scope):
    m = to_matrix([path], REPO_ROOT)
    assert m["scope"] == scope
    targets = [tgt for shard in m["include"] for tgt in shard["targets"].split()]
    assert targets.count("tests/governance") == 1


def test_field_onepager_generator_selects_field_tests():
    path = "scripts/capabilities/build_field_onepagers.py"
    matrix = to_matrix([path], REPO_ROOT, fast=True)
    assert any(
        "tests/test_field_onepagers.py" in shard["targets"].split()
        for shard in matrix["include"]
    )


@pytest.mark.parametrize(
    "path",
    [
        "scripts/capabilities/build_onepagers.py",
        "tests/test_capability_onepagers.py",
        "reports/capabilities/pdf/sec-economics.html",
        "reports/capabilities/pdf/mooring.html",
    ],
)
def test_capability_contract_paths_select_test_file(path: str) -> None:
    """A capability change collects its root-level contract module."""
    result = select([path], REPO_ROOT)
    assert result["scope"] == "modules"
    assert "tests/test_capability_onepagers.py" in result["xdist"]
    matrix = to_matrix([path], REPO_ROOT)
    assert any(
        shard["targets"] == "tests/test_capability_onepagers.py"
        for shard in matrix["include"]
    )


@pytest.mark.parametrize(
    "path",
    [
        "README.md",
        "packages/worldenergydata-bsee/src/worldenergydata/lower_tertiary/comprehensive_report.py",
        "tests/integration/reporting/test_comprehensive_delivery.py",
    ],
)
def test_reporting_contracts_join_always_on_targets(path):
    target = "tests/integration/reporting"
    assert target in select([path], REPO_ROOT)["xdist"]
    matrix = to_matrix([path], REPO_ROOT)
    always = next(shard for shard in matrix["include"] if shard["name"] == "_always")
    assert target in always["targets"].split()
    targets = [t for shard in matrix["include"] for t in shard["targets"].split()]
    assert targets.count(target) == 1


PAGES_CONTRACTS = ("tests/test_build_pages_assets.py", "tests/test_pages_scope.py")
CATALOG_CONTRACTS = (
    "tests/modules/field_development/test_catalog_atlas_evidence.py",
    "tests/modules/field_development/test_catalog_evidence.py",
    "tests/modules/field_development/test_catalog_evidence_example.py",
)


@pytest.mark.parametrize("fast", [False, True])
@pytest.mark.parametrize(
    "path,expected",
    [
        *[(path, (path,)) for path in PAGES_CONTRACTS + CATALOG_CONTRACTS],
        ("scripts/build_pages.py", PAGES_CONTRACTS),
        ("scripts/pages_scope.py", (PAGES_CONTRACTS[1],)),
        (".github/workflows/pages.yml", PAGES_CONTRACTS),
        (
            "src/worldenergydata/field_development/catalog_integration.py",
            CATALOG_CONTRACTS,
        ),
        (
            "src/worldenergydata/field_development/catalog_evidence.py",
            CATALOG_CONTRACTS,
        ),
        ("tests/modules/field_development/catalog_test_support.py", CATALOG_CONTRACTS),
        ("scripts/field_atlas/build_atlas_feed.py", CATALOG_CONTRACTS),
        ("scripts/field_atlas/catalog_extension.py", CATALOG_CONTRACTS),
        ("scripts/field_development/example_catalog_evidence.py", CATALOG_CONTRACTS),
    ],
)
def test_publication_contract_inputs_run_their_tests(path, expected, fast):
    matrix = to_matrix([path], REPO_ROOT, fast=fast)
    assert matrix["scope"] == "modules"
    targets = [
        target for shard in matrix["include"] for target in shard["targets"].split()
    ]
    for test in expected:
        assert (
            sum(test == target or test.startswith(target + "/") for target in targets)
            == 1
        )


@pytest.mark.parametrize("fast", [False, True])
def test_catalog_contract_routing_preserves_unit_selection(fast):
    matrix = to_matrix(
        ["src/worldenergydata/field_development/catalog_integration.py"],
        REPO_ROOT,
        fast=fast,
    )
    targets = [
        target for shard in matrix["include"] for target in shard["targets"].split()
    ]
    assert targets.count("tests/unit/field_development") == 1
    assert all(target in targets for target in ALWAYS_XDIST)


@pytest.mark.parametrize("fast", [False, True])
@pytest.mark.parametrize("path", PAGES_CONTRACTS + CATALOG_CONTRACTS)
def test_publication_shard_names_can_be_used_in_artifact_names(path, fast):
    matrix = to_matrix([path], REPO_ROOT, fast=fast)
    assert matrix["include"]
    for shard in matrix["include"]:
        assert "/" not in shard["name"]
        assert "\\" not in shard["name"]


REPORT_EVAL_PATHS = [
    "examples/report-evals/README.md",
    "examples/report-evals/evalkit.py",
    "examples/report-evals/results.schema.json",
    "examples/report-evals/issue-002-gom-well-permits/PROMPT.md",
    "examples/report-evals/issue-002-gom-well-permits/eval.py",
    "examples/report-evals/issue-002-gom-well-permits/last-run.json",
    "examples/report-evals/issue-002-gom-well-permits/results.json",
    "tests/report_evals/test_report_evals.py",
]


@pytest.mark.parametrize(
    "paths", [REPORT_EVAL_PATHS, *[[p] for p in REPORT_EVAL_PATHS]]
)
def test_report_eval_paths_select_their_suite(paths):
    for chooser in (select, select_fast):
        result = chooser(paths, REPO_ROOT)
        assert result["scope"] == "modules", chooser.__name__
        assert result["xdist"].count("tests/report_evals") == 1, chooser.__name__
    for fast in (False, True):
        matrix = to_matrix(paths, REPO_ROOT, fast=fast)
        targets = [t for shard in matrix["include"] for t in shard["targets"].split()]
        assert matrix["scope"] == "modules"
        assert targets.count("tests/report_evals") == 1


@pytest.mark.parametrize(
    "path",
    [
        "data/modules/bsee/boem_lease_history_layout.json",
        "tests/fixtures/bsee/boem_raw/LABRawData/mv_lease_area_block.txt",
        "tests/fixtures/bsee/boem_raw_holders/LABRawData/mv_lease_area_block.txt",
    ],
)
def test_boem_layout_paths_select_bsee(path):
    for chooser in (select, select_fast):
        result = chooser([path], REPO_ROOT)
        assert result["scope"] == "modules"
        assert result["xdist"].count("tests/unit/bsee") == 1
    for fast in (False, True):
        matrix = to_matrix([path], REPO_ROOT, fast=fast)
        targets = [t for shard in matrix["include"] for t in shard["targets"].split()]
        assert matrix["scope"] == "modules"
        if not fast:
            assert targets.count("tests/unit/bsee") == 1
            continue
        # For the split job the same contract holds at file granularity.
        # Use the repository's pytest patterns independently of the selector.
        import tomllib

        project = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text())
        patterns = project["tool"]["pytest"]["ini_options"]["python_files"]
        suite = REPO_ROOT / "tests/unit/bsee"
        files = {file for pattern in patterns for file in suite.rglob(pattern)}
        assert files
        roots = [REPO_ROOT / target for target in targets]
        for file in files:
            assert sum(file.is_relative_to(root) for root in roots) == 1, file


@pytest.mark.parametrize("selector", [select, select_fast])
def test_browser_shard_script_runs_site_contracts(selector):
    result = selector(["scripts/hf_export/browser_shards.py"], REPO_ROOT)
    assert result["scope"] == "modules"
    assert "tests/unit/site" in result["xdist"]


@pytest.mark.parametrize("layout", ["member", "legacy"])
def test_source_change_adds_transitive_dependent_homes(tmp_path, layout):
    member(tmp_path, "alpha", "import worldenergydata.beta.api\n")
    member(tmp_path, "beta", "import worldenergydata.gamma.api\n")
    changed = member(tmp_path, "gamma", "")
    member(tmp_path, "alpha", "", "../extra/api.py")
    homes = [
        "tests/unit/alpha",
        "tests/unit/beta",
        "tests/unit/gamma",
        "tests/unit/extra",
        "packages/worldenergydata-alpha/tests",
    ]
    for home in homes:
        (tmp_path / home).mkdir(parents=True)
    if layout == "legacy":
        changed = "src/worldenergydata/gamma/deleted.py"
    result = select([changed, changed], tmp_path)
    assert result["scope"] == "modules"
    assert set(result["xdist"]) == set(homes)
    assert len(result["xdist"]) == len(homes)
    assert select_fast([changed], tmp_path) == {
        "scope": "modules",
        "xdist": ["tests/unit/gamma"],
        "seq": [],
    }


def test_shared_graph_gives_the_same_selection_without_rescanning(
    tmp_path, monkeypatch
):
    import package_closure
    from select_test_targets import dependency_graph

    member(tmp_path, "alpha", "import worldenergydata.beta.api\n")
    changed = member(tmp_path, "beta", "")
    for home in ("tests/unit/alpha", "tests/unit/beta"):
        (tmp_path / home).mkdir(parents=True)
    expected = select([changed], tmp_path)
    assert "tests/unit/alpha" in expected["xdist"]
    graph = dependency_graph(tmp_path)

    def rescan(root):
        raise AssertionError("scanned again")

    monkeypatch.setattr(package_closure, "scan", rescan)
    assert select([changed], tmp_path, graph=graph) == expected
    assert dependency_graph(tmp_path) is None


@pytest.mark.parametrize("failure", ["parse", "io", "unexpected"])
def test_dependency_scan_failure_runs_full_tree(tmp_path, monkeypatch, failure):
    import package_closure

    changed = member(tmp_path, "gamma", "def broken(\n" if failure == "parse" else "")
    (tmp_path / "tests/unit/gamma").mkdir(parents=True)
    if failure != "parse":

        def fail(root):
            raise OSError() if failure == "io" else RuntimeError()

        monkeypatch.setattr(package_closure, "scan", fail)
    assert select([changed], tmp_path) == {
        "scope": "full",
        "xdist": ["tests/unit"],
        "seq": ["tests/integration", "tests/performance"],
    }
    assert select_fast([changed], tmp_path)["scope"] == "modules"


@pytest.mark.parametrize(
    "path",
    [
        "data/modules/cost/curated/cost_component_timeseries.csv",
        "data/modules/bsee/atlas/2023/2023plays.csv",
        "data/catalog/curation.yml",
        "data/catalog/CATALOG.md",
    ],
)
def test_catalogued_data_paths_select_curation_report(path):
    """A data file or catalog edit must run the row-count check (#2864).

    Three cost PRs added rows to a catalogued CSV; no PR gate ran
    test_counts, so the drift surfaced only in the nightly full run.
    """
    assert (REPO_ROOT / path).is_file()
    suite = "tests/unit/audit/test_curation_report.py"
    assert (REPO_ROOT / suite).is_file()
    for chooser in (select, select_fast):
        result = chooser([path], REPO_ROOT)
        assert result["scope"] != "full", chooser.__name__
        assert result["xdist"].count(suite) == 1, chooser.__name__
    for fast in (False, True):
        matrix = to_matrix([path], REPO_ROOT, fast=fast)
        targets = [t for shard in matrix["include"] for t in shard["targets"].split()]
        assert targets.count(suite) == 1, fast
