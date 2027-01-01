#!/usr/bin/env python3
# ABOUTME: Single-source PR-gate test selector — maps changed files -> pytest targets.
# ABOUTME: Auto-discovers modules from the filesystem so new modules never drift (#496).

"""Select pytest targets for the PR gate from a list of changed files.

Replaces the three hand-maintained, drift-prone lists that used to live in
``ci.yml`` (the ``dorny/paths-filter`` filters, the ``unclassified`` negation
list, and the bash ``module_xdist`` map). The module list is now the filesystem:
a module is "mapped" iff ``tests/unit/<module>/`` exists. Adding a module needs
no CI edit — and the drift-guard test (``tests/ci/test_select_test_targets.py``)
fails if any ``tests/unit/<module>`` stops being selected.

Decision tree (first match wins):
  * a **core** path changed (engine, common, base_configs, packaging, conftest,
    the workflow itself, this selector) -> ``scope=full`` (whole tree).
  * otherwise collect the modules touched under ``src/worldenergydata/<m>/`` or
    ``tests/unit/<m>/`` (+ integration under ``tests/integration/modules/<m>/``)
    and any contracts routed by prefix or exact path (e.g. ``config/repo_structure.yml``
    -> ``tests/repo_structure``) -> ``scope=modules``.
  * if nothing test-relevant changed (docs / reports / notebooks only)
    -> ``scope=skip`` — still runs the cheap always-on cross-cutting set so the
    required "Test (PR gate)" check passes fast, never the full tree.

The always-on set always runs, so the xdist target list is never empty.

Usage::

    python3 scripts/ci/select_test_targets.py --files-from changed.txt > targets.txt
    git diff --no-renames --name-only BASE...HEAD |
        python3 scripts/ci/select_test_targets.py --files-from -

Emits ``scope=`` / ``xdist_targets=`` / ``seq_targets=`` as UTF-8 lines
(GitHub Actions ``$GITHUB_OUTPUT`` format).
"""

from __future__ import annotations

import argparse
import ast
import codecs
import json
import os
import re
import sys
from itertools import count
from pathlib import Path

# Always-on cross-cutting set: engine contract, assetutilities contracts, the
# durable-workflow registry. Runs for every PR (so xdist is never empty).
ALWAYS_XDIST = [
    "tests/unit/core",
    "tests/unit/common",
    "tests/contracts",
    "tests/workflows",
    "tests/governance",
    "tests/integration/reporting",
    # Catalog row counts and coverage, about 1 s: any data edit can drift them
    # and no module owns data/catalog/curation.yml (#2864).
    "tests/unit/audit/test_curation_report.py",
]

# Changing any of these can affect every module -> run the whole tree.
CORE_EXACT = {
    "src/worldenergydata/engine.py",
    "src/worldenergydata/__main__.py",
    # pyproject.toml is now the SINGLE pytest config (#529): root pytest.ini
    # and tests/pytest.ini were deleted, so a config change here already routes
    # to the full tree via this entry.
    "pyproject.toml",
    "uv.lock",
    "tests/conftest.py",
    ".github/workflows/ci.yml",
}
CORE_PREFIXES = (
    "src/worldenergydata/base_configs/",
    "src/worldenergydata/common/",
    # Shared core carved into the worldenergydata-core workspace member
    # (ADR 0001 Phase 2 PR #1). common/ now lives here; touching it must still
    # fail safe to the full tree. Keep the legacy src/ path above for history.
    "packages/worldenergydata-core/",
    "scripts/ci/",  # the selector itself / its tests -> fail safe to full
)

# Publication contracts live outside the auto-discovered unit-module tree.
PAGES_CONTRACTS = ("tests/test_build_pages_assets.py", "tests/test_pages_scope.py")
CATALOG_CONTRACTS = (
    "tests/modules/field_development/test_catalog_atlas_evidence.py",
    "tests/modules/field_development/test_catalog_evidence.py",
    "tests/modules/field_development/test_catalog_evidence_example.py",
)
CATALOG_SCHEMA_CONTRACT = (
    "tests/modules/field_development/test_catalog_schema_contract.py"
)

# Exact paths may select one contract suite or several related test files.
CONTRACT_ROUTES = {
    "scripts/capabilities/build_field_onepagers.py": "tests/test_field_onepagers.py",
    "data/modules/vessel_hull_models/INVENTORY.md": "tests/unit/vessel_fleet",
    "data/modules/offshore_assets/schema.yaml": CATALOG_SCHEMA_CONTRACT,
    "data/modules/offshore_assets/catalog_integration_schema.json": CATALOG_SCHEMA_CONTRACT,
    "scripts/career/build_semiconductor_packet.py": "tests/career/test_semiconductor_packet.py",
    "docs/career/semiconductor-packet.json": "tests/career/test_semiconductor_packet.py",
    "docs/reports/semiconductor-career-packet.html": "tests/career/test_semiconductor_packet.py",
    "tests/career/test_semiconductor_packet.py": "tests/career/test_semiconductor_packet.py",
    "tests/ci/test_career_routes.py": (
        "tests/career/test_semiconductor_packet.py",
        "tests/ci/test_career_routes.py",
    ),
    "config/fields.yml": "tests/unit/cost/test_project_field_crosswalk.py",
    "src/worldenergydata/field_development/past_projects.yml": (
        "tests/unit/cost/test_project_field_crosswalk.py",
        "tests/unit/field_development",
        "tests/modules/field_development/test_past_projects.py",
    ),
    "scripts/cost/validate_project_field_crosswalk.py": "tests/unit/cost/test_project_field_crosswalk.py",
    "scripts/build_pages.py": PAGES_CONTRACTS,
    "scripts/pages_scope.py": "tests/test_pages_scope.py",
    ".github/workflows/pages.yml": PAGES_CONTRACTS,
    "tests/test_build_pages_assets.py": "tests/test_build_pages_assets.py",
    "tests/test_pages_scope.py": "tests/test_pages_scope.py",
    "tests/modules/field_development/catalog_test_support.py": CATALOG_CONTRACTS,
    "scripts/field_atlas/build_atlas_feed.py": CATALOG_CONTRACTS,
    "scripts/field_atlas/catalog_extension.py": CATALOG_CONTRACTS,
    "scripts/field_development/example_catalog_evidence.py": CATALOG_CONTRACTS,
    # Keep export and display withholding under CI when only an input changes.
    "scripts/hf_export/publish_explorer_refresh_to_hf.py": "tests/unit/site",
    "scripts/hf_export/browser_shards.py": "tests/unit/site",
    "reports/field-atlas/atlas_template.html": "tests/unit/site",
    "reports/field-atlas/index.html": "tests/unit/site",
    "reports/lower_tertiary/lifecycle/_performance.json": "tests/unit/site",
    "reports/lower_tertiary/parametric/lt_economics_parametric.json": "tests/unit/site",
    "reports/field-atlas/results/explorer_results_bundle.json": "tests/unit/site",
    "scripts/eda/report.py": "tests/unit/eda",
    "docs/examples/eda/README.md": "tests/unit/eda",
    "docs/examples/eda/manifest.json": "tests/unit/eda",
    "docs/examples/eda/report.md": "tests/unit/eda",
    "config/repo_structure.yml": "tests/repo_structure",
    ".gitattributes": "tests/repo_structure",
    "scripts/maintenance/classify_report_inventory.py": "tests/repo_structure",
    "docs/modules/report-inventory.csv": "tests/repo_structure",
    "scripts/capabilities/build_onepagers.py": "tests/test_capability_onepagers.py",
    "tests/test_capability_onepagers.py": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/benchmark.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/completion.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/economics-anchor.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/economics-big_foot.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/economics-cascade_chinook.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/economics-jack_st_malo.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/economics-julia.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/economics-shenandoah.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/economics-stones.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/fd-bsee-matched.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/fd-playbook.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/fd-portfolio.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/fd-showcase.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/imo.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/mooring.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/ms-exec.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/ms-fatality.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/ms-foundering.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/ms-hatch.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/portfolio.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/sec-economics.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/sec-playbook.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/sec-safety.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/sec-validation.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/sec-wells.html": "tests/test_capability_onepagers.py",
    "reports/capabilities/pdf/well-path.html": "tests/test_capability_onepagers.py",
}

# Prefix routes: any change under the prefix selects the suite. Report evals
# (results.json, eval.py, PROMPT.md, run records and the shared evalkit) are
# checked by tests/report_evals.
CONTRACT_PREFIX_ROUTES = (
    ("reports/", "tests/repo_structure/test_report_inventory.py"),
    ("reports/capabilities/", "tests/test_capability_onepagers.py"),
    ("scripts/capabilities/", "tests/test_capability_onepagers.py"),
    ("reports/field_benchmark/", "tests/unit/production/unified/test_benchmark_hub.py"),
    ("reports/lower_tertiary/", "tests/unit/lower_tertiary"),
    ("scripts/lower_tertiary/", "tests/unit/lower_tertiary"),
    ("docs/reports/modules/wenergymix/", "tests/unit/energy_mix/test_module_report.py"),
    (
        "scripts/reporting/build_wenergymix_report.py",
        "tests/unit/energy_mix/test_module_report.py",
    ),
    (
        "docs/reports/modules/wfederalacreage/",
        "tests/unit/federal_acreage/test_module_report.py",
    ),
    (
        "scripts/reports/build_federal_acreage_report.py",
        "tests/unit/federal_acreage/test_module_report.py",
    ),
    (
        "docs/reports/modules/wfielddevelopment/",
        "tests/modules/field_development/test_module_report.py",
    ),
    (
        "docs/reports/modules/wvalidation/",
        "tests/unit/reports/test_validation_module_report.py",
    ),
    (
        "scripts/build_validation_module_report.py",
        "tests/unit/reports/test_validation_module_report.py",
    ),
    ("data/modules/cost/", "tests/unit/cost"),
    (
        "data/modules/facility_specs/",
        "tests/modules/field_development/test_withheld_data.py",
    ),
    ("data/modules/fields_international/", "tests/unit/international_sources"),
    ("data/modules/frontier_basins/", "tests/unit/canada"),
    ("data/modules/offshore_assets/", "tests/unit/field_development"),
    (
        "data/modules/offshore_assets/",
        "tests/modules/field_development/test_withheld_data.py",
    ),
    ("data/modules/offshore_value_chain/", "tests/unit/offshore_value_chain"),
    ("data/modules/subsea/", "tests/unit/subsea"),
    ("data/modules/subsea/", "tests/unit/curated"),
    ("data/modules/bsee/boem_lease_history_layout.json", "tests/unit/bsee"),
    ("tests/fixtures/bsee/boem_raw/", "tests/unit/bsee"),
    ("tests/fixtures/bsee/boem_raw_holders/", "tests/unit/bsee"),
    ("examples/report-evals/", "tests/report_evals"),
    ("tests/report_evals/", "tests/report_evals"),
)

# Paths that exercise the durable-workflow registry (covered by tests/workflows,
# already in ALWAYS_XDIST) but should still count as "test-relevant".
WORKFLOW_PREFIXES = (
    "docs/registry/",
    "examples/workflows/",
    "tests/workflows/",
)

_MODULE_RE = re.compile(r"^(?:src/worldenergydata|tests/unit)/([^/]+)/")
_INTEGRATION_RE = re.compile(r"^tests/integration/modules/([^/]+)/")
# Domains carved into uv workspace members (ADR 0001 Phase 2, #529) live under
# packages/worldenergydata-<domain>/src/worldenergydata/<domain>/. A change
# there must route to that domain's own shard (tests/unit/<domain>), NOT to the
# full tree — so this maps the member path to the domain name, mirroring
# _MODULE_RE for the in-root layout. The backreference \1 requires the member
# distribution name to equal the inner namespace subpackage; this holds for the
# domain members (worldenergydata-sodir -> worldenergydata/sodir/...) but NOT
# for worldenergydata-core (ships worldenergydata/common/), which therefore does
# not match here and stays in CORE_PREFIXES -> full tree (fail safe).
_PACKAGE_MEMBER_RE = re.compile(
    r"^packages/worldenergydata-([^/]+)/src/worldenergydata/\1/"
)

# Phase 2 batch 3 (#529): the coupled BSEE cluster ships FOUR subpackages in ONE
# member (packages/worldenergydata-bsee/ contains bsee, lower_tertiary, hse,
# well_production_dashboard — they share an import cycle and cannot be split).
# For those, the distribution name (bsee) does NOT equal three of the four inner
# subpackage names, so the backreferenced _PACKAGE_MEMBER_RE above only routes
# the bsee/ subtree. This second regex routes EACH inner subpackage of the
# cluster member to its OWN shard (tests/unit/<subpkg>). It is scoped to the
# known cluster member name so it never matches worldenergydata-core (whose
# `common` subpackage must stay full-tree, fail-safe), and captures the inner
# subpackage (group 2) as the routed domain.
#
# fdas is NO LONGER here: it was carved to its own member
# (packages/worldenergydata-fdas/, #714) where distribution name == subpackage
# name (fdas), so _PACKAGE_MEMBER_RE routes it automatically — no cluster entry.
_CLUSTER_MEMBER_RE = re.compile(
    r"^packages/worldenergydata-(bsee)/src/worldenergydata/"
    r"(bsee|lower_tertiary|hse|well_production_dashboard)/"
)


def _is_core(path: str) -> bool:
    return path in CORE_EXACT or path.startswith(CORE_PREFIXES)


def _has_tests(directory: Path) -> bool:
    """True if ``directory`` contains at least one pytest file.

    Keeps non-test support dirs (fixtures/, helpers/, mocks/, _archive/, …)
    out of the domain matrix so they don't become empty shards. Note: a dir
    that *has* test files but is excluded by ``norecursedirs`` still becomes a
    shard — the CI step treats pytest's "no tests collected" (exit 5) as a
    pass, so such shards are harmless.
    """
    for pattern in ("test_*.py", "*_test.py"):
        if next(directory.rglob(pattern), None) is not None:
            return True
    return False


def _select_direct(changed: list[str], root: Path) -> dict:
    """Return {scope, xdist, seq} for the given changed files."""
    if any(_is_core(p) for p in changed):
        full = _full_tree(root)
        return {
            "scope": "full",
            "xdist": full,
            "seq": ["tests/integration", "tests/performance"],
        }

    modules: set[str] = set()
    seq_modules: set[str] = set()
    contracts: set[str] = set()
    relevant = False

    for p in changed:
        if p.startswith("tests/repo_structure/"):
            contracts.add("tests/repo_structure")
            relevant = True
            continue
        # Exact contracts supplement the owning directory's targets.
        contract_targets = [
            t for prefix, t in CONTRACT_PREFIX_ROUTES if p.startswith(prefix)
        ]
        if p in CONTRACT_ROUTES:
            targets = CONTRACT_ROUTES[p]
            contract_targets.extend((targets,) if isinstance(targets, str) else targets)
        if contract_targets:
            contracts.update(contract_targets)
            relevant = True
            continue
        if p.startswith("src/worldenergydata/field_development/catalog_"):
            contracts.update(CATALOG_CONTRACTS)
            relevant = True
            # Keep the existing unit-module route for the same production path.
        if p.startswith("tests/modules/field_development/test_catalog_") and p.endswith(
            ".py"
        ):
            contracts.add(p)
            relevant = True
        if p.startswith(WORKFLOW_PREFIXES):
            relevant = True  # covered by ALWAYS_XDIST tests/workflows
            continue
        m = _MODULE_RE.match(p)
        if m:
            modules.add(m.group(1))
            relevant = True
        pm = _PACKAGE_MEMBER_RE.match(p)
        if pm:
            modules.add(pm.group(1))
            relevant = True
        cm = _CLUSTER_MEMBER_RE.match(p)
        if cm:
            # Route to the INNER subpackage's shard (group 2), not the member
            # distribution name (group 1) — the cluster member ships 5 domains.
            modules.add(cm.group(2))
            relevant = True
        mi = _INTEGRATION_RE.match(p)
        if mi:
            seq_modules.add(mi.group(1))
            relevant = True
        # anything else (reports/, notebooks/, *.md, docs/ non-registry,
        # scripts/ non-ci, examples/ other than workflows and report evals)
        # is not test-relevant.

    xdist = list(ALWAYS_XDIST)
    for mod in sorted(modules):
        xdist.append(f"tests/unit/{mod}")
    xdist.extend(sorted(contracts))
    seq = [f"tests/integration/modules/{m}" for m in sorted(seq_modules)]

    # keep existing directories and test files, dedupe, preserve order
    xdist = _existing_unique(xdist, root)
    seq = _existing_unique(seq, root)
    return {"scope": "modules" if relevant else "skip", "xdist": xdist, "seq": seq}


def _package_closure():
    """The sibling scanner, also when this file is loaded by path (no sys.path entry)."""
    folder = str(Path(__file__).resolve().parent)
    if folder not in sys.path:
        sys.path.append(folder)
    import package_closure

    return package_closure


def dependency_graph(root: Path) -> dict | None:
    """Scan once for a caller that selects many paths in an unchanged tree.

    None (the scan failed) makes :func:`select` scan again and report the failure.
    """
    try:
        return _package_closure().scan(root)
    except Exception:
        return None


def select(changed: list[str], root: Path, *, graph: dict | None = None) -> dict:
    """Select direct tests and existing test homes of reverse-importing members.

    ``graph`` is an optional :func:`dependency_graph` of the same unchanged tree.
    """
    result = _select_direct(changed, root)
    source_changes = [
        p
        for p in changed
        if p.startswith("src/worldenergydata/")
        or re.match(r"^packages/worldenergydata-[^/]+/src/", p)
    ]
    if result["scope"] == "full" or not source_changes:
        return result
    try:
        package_closure = _package_closure()
        if graph is None:
            graph = package_closure.scan(root)
        if graph["not_evaluated"]:
            raise ValueError("incomplete dependency graph")
        touched = set()
        for package in graph["imports"]:
            prefix = f"packages/{package}/src/"
            if any(p.startswith(prefix) for p in source_changes):
                touched.add(package)
            # Legacy root-source paths use the same namespace as members.
            namespace_root = root / "packages" / package / "src/worldenergydata"
            namespaces = (
                [p.name for p in namespace_root.iterdir() if p.is_dir()]
                if namespace_root.is_dir()
                else []
            )
            if any(
                p.startswith(f"src/worldenergydata/{namespace}/")
                for namespace in namespaces
                for p in source_changes
            ):
                touched.add(package)
        dependents = {
            dependent
            for package in touched
            for dependent in package_closure.dependents(package, graph["imports"])
        }
        homes = set()
        for dependent in dependents:
            namespace = root / "packages" / dependent / "src/worldenergydata"
            if namespace.is_dir():
                homes.update(
                    f"tests/unit/{p.name}" for p in namespace.iterdir() if p.is_dir()
                )
            homes.add(f"packages/{dependent}/tests")
        result["xdist"] = _existing_unique(result["xdist"] + sorted(homes), root)
        if dependents:
            result["scope"] = "modules"
        return result
    except Exception as error:
        # An incomplete graph must never silently narrow the selected tests.
        print(
            f"Dependency selection failed ({type(error).__name__}); selecting full scope",
            file=sys.stderr,
        )
        return {
            "scope": "full",
            "xdist": _full_tree(root),
            "seq": ["tests/integration", "tests/performance"],
        }


# PR fast gate (owner ruling 28 Oct 2026): a pull request runs lint plus the
# touched-module tests only, finishing in minutes. A core-path change no longer
# fans out to the whole tree on a PR; the daily "Main full run" workflow runs
# the full suite on main instead. Core paths in the CI tooling still run the
# CI contract suite. To run the full tree for a branch, dispatch "Main full
# run" on it.
FAST_CORE_TARGETS = (
    # (changed path prefix, extra target)
    ("scripts/ci/", "tests/ci"),
    (".github/workflows/", "tests/ci"),
)


def select_fast(changed: list[str], root: Path) -> dict:
    """PR fast-gate selection: like :func:`select`, without the core fan-out.

    A shared-code change (fast CI, owner decision 17 Dec 2026) runs the smoke
    set plus the unit tests of every module that imports the changed code
    (see :func:`importer_modules`). Packaging, conftest and CI-file changes
    have no importers to find, so they run the smoke set (plus ``tests/ci``
    for CI files); the nightly full run covers the rest of the tree.
    """
    core = [p for p in changed if _is_core(p)]
    result = _select_direct([p for p in changed if not _is_core(p)], root)
    extra = [
        target
        for path in changed
        for prefix, target in FAST_CORE_TARGETS
        if path.startswith(prefix)
    ]
    if not core and not extra:
        return result
    extra += [f"tests/unit/{m}" for m in sorted(importer_modules(core, root))]
    return {
        "scope": "modules",
        "xdist": _existing_unique(result["xdist"] + extra, root),
        "seq": result["seq"],
    }


# Shared code whose importers can be found by module name: (path prefix,
# dotted package). A change to one of these files adds the unit tests of every
# module whose source or tests import it.
IMPORTABLE_CORE = (
    (
        "packages/worldenergydata-core/src/worldenergydata/common/",
        "worldenergydata.common",
    ),
    ("src/worldenergydata/common/", "worldenergydata.common"),
    ("src/worldenergydata/engine.py", "worldenergydata.engine"),
)
# Where module code lives; group 1 is the module (domain) name.
_OWNER_RES = (
    re.compile(r"^packages/worldenergydata-[^/]+/src/worldenergydata/([^/]+)/"),
    re.compile(r"^src/worldenergydata/([^/]+)/"),
    re.compile(r"^tests/unit/([^/]+)/"),
)
_SCAN_DIRS = ("src/worldenergydata", "packages", "tests/unit")


def _dotted_name(path: str) -> str | None:
    """Dotted module name of a shared-code .py file, or None."""
    for prefix, package in IMPORTABLE_CORE:
        if path == prefix:
            return package
        if prefix.endswith("/") and path.startswith(prefix) and path.endswith(".py"):
            rest = path[len(prefix) : -3].replace("/", ".")
            if rest == "__init__":
                return package
            return f"{package}.{rest.removesuffix('.__init__')}"
    return None


def _imported_names(tree: ast.AST, file_package: str) -> set[str]:
    """Every dotted name a file imports (``from a import b`` gives ``a.b``)."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = file_package.split(".")
                parts = (
                    parts[: len(parts) - node.level + 1] if node.level > 1 else parts
                )
                base = ".".join(p for p in parts + [base] if p)
            names.add(base)
            names.update(f"{base}.{alias.name}" for alias in node.names)
    return names


def _file_package(rel: str) -> str:
    """Dotted package of a source file, for resolving relative imports."""
    marker = "src/"
    folder = rel.rsplit("/", 1)[0]
    if marker in folder:
        folder = folder.split(marker, 1)[1]
    return folder.replace("/", ".")


def importer_modules(core_paths: list[str], root: Path) -> set[str]:
    """Modules (with a ``tests/unit/<m>`` home) that import the changed shared code."""
    targets = {name for name in map(_dotted_name, core_paths) if name}
    if not targets:
        return set()
    # common/__init__.py re-exports some submodules; a change to one of those
    # also reaches every ``from worldenergydata.common import ...`` user.
    init = root / "packages/worldenergydata-core/src/worldenergydata/common/__init__.py"
    if init.is_file() and any(t.startswith("worldenergydata.common.") for t in targets):
        exported = _imported_names(
            ast.parse(init.read_text(encoding="utf-8")), "worldenergydata.common"
        )
        if any(name.startswith(t) for t in targets for name in exported):
            targets.add("worldenergydata.common")

    def hits(name: str) -> bool:
        return any(
            name == t
            or name.startswith(t + ".")
            or (name != "worldenergydata" and t.startswith(name + "."))
            for t in targets
        )

    keywords = {t.rsplit(".", 1)[-1] for t in targets}
    found: set[str] = set()
    for scan in _SCAN_DIRS:
        for path in (root / scan).rglob("*.py"):
            rel = path.relative_to(root).as_posix()
            owner = next(
                (m.group(1) for rx in _OWNER_RES if (m := rx.match(rel))), None
            )
            if not owner or owner in found or owner in {"common", "__pycache__"}:
                continue
            if not (root / "tests" / "unit" / owner).is_dir():
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
                if not any(k in text for k in keywords):
                    continue  # cheap pre-filter before parsing
                tree = ast.parse(text)
            except (SyntaxError, ValueError, OSError):
                continue
            if any(hits(n) for n in _imported_names(tree, _file_package(rel))):
                found.add(owner)
    return found


# A wide shared-code change can select many modules. Pack them into at most
# this many CI jobs (balanced by test-file count) so the fan-out stays inside
# the runner pool and the 2-3 minute PR target.
MAX_PR_SHARDS = 8


def _split_bsee(shards: list[dict], root: Path) -> list[dict]:
    """Use a spare job for BSEE's top-level files, about half its worker time."""
    if len(shards) >= MAX_PR_SHARDS:
        return shards
    for shard in shards:
        if shard["targets"] != "tests/unit/bsee":
            continue
        files, directories = [], []
        for child in sorted((root / shard["targets"]).iterdir()):
            if child.is_dir() and _has_tests(child):
                group = directories
            elif child.is_file() and (
                child.match("test_*.py") or child.match("*_test.py")
            ):
                group = files
            else:
                continue
            # The runner splits targets on spaces and expands shell globs.
            # Keep normal directory collection for an unusual filename.
            if not re.fullmatch(r"[A-Za-z0-9_.-]+", child.name):
                return shards
            group.append(child.relative_to(root).as_posix())
        if files and directories:
            return [
                *[s for s in shards if s is not shard],
                {**shard, "targets": " ".join(directories)},
                {**shard, "name": "unit-bsee-files", "targets": " ".join(files)},
            ]
    return shards


def _pack_shards(
    shards: list[dict], root: Path, limit: int = MAX_PR_SHARDS
) -> list[dict]:
    """Merge xdist shards into at most ``limit`` groups, largest first."""
    if len(shards) <= limit:
        return shards

    def weight(shard: dict) -> int:
        total = 0
        for target in shard["targets"].split():
            path = root / target
            total += sum(1 for _ in path.rglob("test_*.py")) if path.is_dir() else 1
        return max(total, 1)

    bins: list[list] = [[0, []] for _ in range(limit)]
    for shard in sorted(shards, key=weight, reverse=True):
        smallest = min(bins, key=lambda b: b[0])
        smallest[0] += weight(shard)
        smallest[1].append(shard["targets"])
    return [
        {"name": f"group-{i + 1}", "targets": " ".join(targets), "mode": "xdist"}
        for i, (_w, targets) in enumerate(bins)
        if targets
    ]


def is_fast_gate(environ=os.environ) -> bool:
    """Retest the whole push range with the same selection as a pull request."""
    return environ.get("GITHUB_EVENT_NAME") in {"pull_request", "push"}


def _existing_unique(targets: list[str], root: Path) -> list[str]:
    """Filter a list of relative POSIX target paths under an existing root Path."""
    if not isinstance(root, Path) or not root.is_dir():
        raise ValueError("Expected a root directory")
    if not isinstance(targets, list):
        raise TypeError("Expected a list of test targets")
    seen, out = set(), []
    for t in targets:
        if (
            not isinstance(t, str)
            or "\0" in t
            or any(part in ("", ".", "..") for part in t.split("/"))
        ):
            raise ValueError("Expected a relative target path")
        target = root / t
        is_test_file = (
            target.is_file()
            and target.name.startswith("test_")
            and target.suffix == ".py"
        )
        if not (target.is_dir() or is_test_file):
            continue
        # Both runners split on whitespace and the shell expands globs.
        # Collect from the directory above the first unsafe component.
        unsafe = re.search(r"[\s*?\[]", t)
        if unsafe:
            t = t[: unsafe.start()].rpartition("/")[0]
            if not t:
                raise ValueError("No safe enclosing test directory")
        if t not in seen:
            seen.add(t)
            out.append(t)
    # A direct page route and its owning suite may both be touched.
    return [t for t in out if not any(t.startswith(parent + "/") for parent in seen)]


def _full_tree(root: Path) -> list[str]:
    tests = root / "tests"
    out = []
    for child in sorted(tests.iterdir()):
        if child.is_dir() and child.name not in {
            "performance",
            "integration",
            "__pycache__",
        }:
            out.append(f"tests/{child.name}")
        elif (
            child.is_file() and child.name.startswith("test_") and child.suffix == ".py"
        ):
            out.append(f"tests/{child.name}")
    return out


def to_matrix(changed: list[str], root: Path, fast: bool = False) -> dict:
    """Build a GitHub-Actions matrix of per-domain shards from changed files.

    Accept a list of repository-relative POSIX paths (possibly empty), an
    existing root directory as a Path, and a Python bool for fast mode.

    Each shard is ``{"name", "targets", "mode"}`` where ``mode`` is ``xdist``
    (parallel, ``-n auto``) or ``seq`` (sequential, for integration/perf).

    Unlike :func:`select` (one big target list), this fans the work out so
    every domain runs as its own CI job — faster wall-clock and per-domain
    pass/fail isolation (a red domain no longer blocks green siblings).

    * ``scope=full`` -> one shard per ``tests/unit/<domain>`` plus one per other
      top-level ``tests/<dir>`` plus a ``_root`` shard for top-level test files.
    * ``scope=modules`` -> always-on + one shard per touched module
      (two for BSEE when space permits) +
      one per routed contract; seq shards per touched integration module.
    * ``scope=skip`` -> just the always-on shard (never empty).

    ``fast=True`` (pull requests) selects with :func:`select_fast`, so a core
    change runs the always-on shard plus the touched modules, never the tree.
    """
    # Git paths may contain tabs, newlines and colons. A leading slash,
    # doubled slash or trailing slash produces an empty component.
    if not isinstance(changed, list) or not all(
        isinstance(p, str)
        and "\0" not in p
        and all(part not in ("", ".", "..") for part in p.split("/"))
        for p in changed
    ):
        raise ValueError("Expected changed files as a list of relative paths")
    if not isinstance(root, Path) or not root.is_dir():
        raise ValueError("Expected a root directory")
    if not isinstance(fast, bool):
        raise ValueError("Expected a boolean fast mode")
    result = select_fast(changed, root) if fast else select(changed, root)
    scope = result["scope"]
    shards: list[dict] = []

    if scope == "full":
        unit = root / "tests" / "unit"
        if unit.is_dir():
            for child in sorted(unit.iterdir()):
                if child.is_dir() and child.name != "__pycache__" and _has_tests(child):
                    shards.append(
                        {
                            "name": f"unit-{child.name}",
                            "targets": f"tests/unit/{child.name}",
                            "mode": "xdist",
                        }
                    )
        tests = root / "tests"
        root_files: list[str] = []
        for child in sorted(tests.iterdir()):
            if (
                child.is_dir()
                and child.name
                not in {
                    "unit",
                    "performance",
                    "integration",
                    "__pycache__",
                }
                and _has_tests(child)
            ):
                shards.append(
                    {
                        "name": child.name,
                        "targets": f"tests/{child.name}",
                        "mode": "xdist",
                    }
                )
            elif (
                child.is_file()
                and child.name.startswith("test_")
                and child.suffix == ".py"
            ):
                root_files.append(f"tests/{child.name}")
        if root_files:
            shards.append(
                {"name": "_root", "targets": " ".join(root_files), "mode": "xdist"}
            )
        for seq in ("tests/integration", "tests/performance"):
            if (root / seq).is_dir():
                shards.append(
                    {
                        "name": seq.split("/")[-1],
                        "targets": seq,
                        "mode": "seq",
                    }
                )
    else:
        # Keep the selector's deduplication when a module already covers
        # an always-on file, e.g. the audit suite and its curation test.
        always = [t for t in result["xdist"] if t in ALWAYS_XDIST]
        if always:
            shards.append(
                {"name": "_always", "targets": " ".join(always), "mode": "xdist"}
            )
        module_shards = []
        for tgt in result["xdist"]:
            if tgt in ALWAYS_XDIST:
                continue  # already in the always-on shard
            name = (
                tgt.replace("tests/unit/", "unit-")
                .replace("tests/", "")
                .replace("/", "-")
            )
            module_shards.append({"name": name, "targets": tgt, "mode": "xdist"})
        # Pull requests: cap the number of jobs a wide change fans out to.
        if fast:
            module_shards = _pack_shards(_split_bsee(module_shards, root), root)
        shards.extend(module_shards)
        for tgt in result["seq"]:
            name = tgt.replace("tests/integration/modules/", "seq-")
            shards.append({"name": name, "targets": tgt, "mode": "seq"})

    # Only the job labels must satisfy domain-matrix.yml's ASCII contract.
    # Reserve even later names so a fallback never displaces a real suite.
    reserved = {shard["name"] for shard in shards}
    fallbacks = (f"shard-{i}" for i in count(1))
    seen = set()
    for shard in shards:
        name = shard["name"]
        if name in seen or not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
            shard["name"] = next(label for label in fallbacks if label not in reserved)
        seen.add(shard["name"])

    return {"scope": scope, "include": shards}


def decode_git_path(path: str) -> str:
    """Decode a nonempty, NUL-free Git path in UTF-8 with surrogateescape."""
    if not isinstance(path, str):
        raise TypeError("Git path must be a string")
    if path.startswith('"'):
        # escape_decode alone accepts unknown escapes and overflowing octals.
        if not re.fullmatch(r'"(?:[^"\\]|\\(?:[abfnrtv"\\]|[0-3][0-7]{2}))*"', path):
            raise ValueError("invalid Git path quoting")
        # With core.quotePath=false a quoted name can still contain raw bytes.
        payload = path[1:-1].encode("utf-8", errors="surrogateescape")
        raw, _ = codecs.escape_decode(payload)
        path = raw.decode("utf-8", errors="surrogateescape")
    if not path or "\0" in path:
        raise ValueError("Git path must be nonempty and contain no NUL")
    return path


def _read_changed(args: argparse.Namespace) -> list[str]:
    """Read argparse's literal path list or Git name-only records from FILE or -."""
    if not isinstance(args, argparse.Namespace):
        raise TypeError("expected parsed selector arguments")
    if args.files_from is None:
        if not isinstance(args.files, list) or not all(
            isinstance(path, str) and path and "\0" not in path for path in args.files
        ):
            raise TypeError("expected a list of nonempty, NUL-free literal paths")
        return list(args.files)
    if not isinstance(args.files_from, str) or not args.files_from:
        raise TypeError("expected a filename or -")
    data = (
        sys.stdin.buffer.read()
        if args.files_from == "-"
        else Path(args.files_from).read_bytes()
    )
    text = data.decode("utf-8", errors="surrogateescape")
    # Unicode line separators and surrounding spaces are filename data.
    return [decode_git_path(line) for line in re.split(r"\r?\n", text) if line]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("files", nargs="*", help="changed file paths")
    ap.add_argument(
        "--files-from", help="read changed paths from FILE (or - for stdin)"
    )
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[2]))
    ap.add_argument(
        "--emit-matrix",
        action="store_true",
        help="emit a per-domain GitHub Actions matrix (matrix=<json>) instead "
        "of the flat xdist/seq target lists",
    )
    a = ap.parse_args(argv)
    changed = _read_changed(a)
    fast = is_fast_gate()
    if a.emit_matrix:
        matrix = to_matrix(changed, Path(a.root), fast=fast)
        print(f"scope={matrix['scope']}")
        print(f"matrix={json.dumps({'include': matrix['include']})}")
        return 0
    result = (select_fast if fast else select)(changed, Path(a.root))
    print(f"scope={result['scope']}")
    print(f"xdist_targets={' '.join(result['xdist'])}")
    print(f"seq_targets={' '.join(result['seq'])}")
    return 0


if __name__ == "__main__":
    # Redirected stdout can use a legacy code page even when the console uses UTF-8.
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace", newline="\n")
    raise SystemExit(main())
