"""Static dependency examples with expected closure calculated by hand."""

import importlib.util
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


def load(name):
    spec = importlib.util.spec_from_file_location(name, REPO / f"scripts/ci/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def member(root, name, text, leaf="api.py"):
    file = root / f"packages/worldenergydata-{name}/src/worldenergydata/{name}/{leaf}"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8", newline="\n")
    return file.relative_to(root).as_posix()


def test_three_package_chain(tmp_path):
    """alpha imports beta; beta imports gamma: gamma has beta, then alpha as dependents."""
    member(tmp_path, "alpha", "import worldenergydata.beta.api\n")
    member(tmp_path, "beta", "from worldenergydata import gamma\n")
    member(tmp_path, "gamma", "raise RuntimeError('must never execute')\n")
    closure = load("package_closure")
    graph = closure.scan(tmp_path)
    assert graph["imports"] == {
        "worldenergydata-alpha": ["worldenergydata-beta"],
        "worldenergydata-beta": ["worldenergydata-gamma"],
        "worldenergydata-gamma": [],
    }
    assert closure.dependents("worldenergydata-gamma", graph["imports"]) == [
        "worldenergydata-alpha",
        "worldenergydata-beta",
    ]
    assert closure.report(graph)["packages"]["worldenergydata-gamma"] == {
        "direct": ["worldenergydata-beta"],
        "transitive": ["worldenergydata-alpha", "worldenergydata-beta"],
    }


def test_relative_cycle_and_optional_imports(tmp_path):
    """alpha's relative self-import adds no edge; alpha <-> beta includes each other once."""
    member(
        tmp_path,
        "alpha",
        "from . import helper\nif False:\n    import worldenergydata.beta.api\n",
    )
    member(tmp_path, "alpha", "", "helper.py")
    member(tmp_path, "beta", "from worldenergydata.alpha import api\n")
    closure = load("package_closure")
    graph = closure.scan(tmp_path)
    assert closure.dependents("worldenergydata-alpha", graph["imports"]) == [
        "worldenergydata-beta"
    ]
    assert graph["imports"]["worldenergydata-alpha"] == ["worldenergydata-beta"]
    assert graph["not_evaluated"] == []


def test_parent_relative_imports_in_init_and_source(tmp_path):
    """By hand: both ..beta imports resolve to worldenergydata.beta; external json has no edge."""
    member(tmp_path, "alpha", "from ..beta import api\nimport json\n")
    member(tmp_path, "alpha", "from ..beta.api import value\n", "__init__.py")
    member(tmp_path, "beta", "value = None\n")
    graph = load("package_closure").scan(tmp_path)
    assert graph["imports"] == {
        "worldenergydata-alpha": ["worldenergydata-beta"],
        "worldenergydata-beta": [],
    }


def test_selector_gap_diagnostic_has_hand_calculated_targets(tmp_path):
    """The deliberately direct-only fast selector omits alpha from beta changes."""
    from types import SimpleNamespace

    member(tmp_path, "alpha", "import worldenergydata.beta.api\n")
    changed = member(tmp_path, "beta", "")
    for name in ("alpha", "beta"):
        path = tmp_path / f"tests/unit/{name}/test_api.py"
        path.parent.mkdir(parents=True)
        path.write_text("", encoding="utf-8", newline="\n")
    closure = load("package_closure")
    selector = load("audit_selector_reach").load_selector()
    assert closure.selector_gaps(
        tmp_path, closure.scan(tmp_path), SimpleNamespace(select=selector.select_fast)
    ) == [
        {
            "path": changed,
            "missing_targets": ["tests/unit/alpha"],
            "dependents_without_test_home": [],
        }
    ]


def test_parse_errors_are_reported_without_source_text(tmp_path):
    """Malformed code makes the inventory incomplete, rather than disappearing as a leaf."""
    path = member(tmp_path, "alpha", "def broken(\n")
    graph = load("package_closure").scan(tmp_path)
    assert graph["not_evaluated"] == [
        {"path": path, "line": 1, "reason": "SyntaxError"}
    ]


def test_unknown_package_rejected(tmp_path):
    """An absent distribution is a caller error; it is not an import-free member."""
    member(tmp_path, "alpha", "")
    closure = load("package_closure")
    with pytest.raises(KeyError):
        closure.dependents("missing", closure.scan(tmp_path)["imports"])


def test_selector_includes_importing_packages(tmp_path):
    """By hand gamma <- beta <- alpha requires all three homes, or full scope."""
    member(tmp_path, "alpha", "import worldenergydata.beta.api\n")
    member(tmp_path, "beta", "import worldenergydata.gamma.api\n")
    changed = member(tmp_path, "gamma", "")
    for name in ("alpha", "beta", "gamma"):
        path = tmp_path / f"tests/unit/{name}/test_api.py"
        path.parent.mkdir(parents=True)
        path.write_text("", encoding="utf-8", newline="\n")
    closure = load("package_closure")
    audit = load("audit_selector_reach")
    selected = audit.load_selector().select([changed], tmp_path)
    graph = closure.scan(tmp_path)
    dependents = closure.dependents("worldenergydata-gamma", graph["imports"])
    required = [f"tests/unit/{p.removeprefix('worldenergydata-')}" for p in dependents]
    assert selected["scope"] == "full" or set(required) <= set(
        selected["xdist"] + selected["seq"]
    )


@pytest.mark.slow
def test_current_tree_dependency_inventory_has_no_parse_errors(shared_selector_scan):
    """Every real workspace member is parsed without silently dropping invalid source."""
    assert shared_selector_scan(REPO)["not_evaluated"] == []


@pytest.mark.slow
def test_current_selector_dependency_closure(
    tmp_path, monkeypatch, shared_selector_scan
):
    """Every syntactic reverse importer needs a test home covered by the selected targets."""
    import json

    closure = load("package_closure")
    snapshot = tmp_path / "import-map.json"
    snapshot.write_text(
        json.dumps(shared_selector_scan(REPO)), encoding="utf-8", newline="\n"
    )
    graph = json.loads(snapshot.read_text(encoding="utf-8"))
    selector = load("audit_selector_reach").load_selector()
    # Reuse this immutable real-source snapshot for every source-only diff.
    # Separate tests exercise scan failures and fresh scans of changed trees.
    import package_closure

    monkeypatch.setattr(package_closure, "scan", lambda root: graph)
    assert closure.selector_gaps(REPO, graph, selector) == []


def test_closure_cli(tmp_path, capsys):
    """The two-member edge yields alpha as beta's direct and transitive dependent."""
    import json

    member(tmp_path, "alpha", "import worldenergydata.beta\n")
    member(tmp_path, "beta", "")
    closure = load("package_closure")
    assert closure.main(["--root", str(tmp_path)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["packages"]["worldenergydata-beta"]["transitive"] == [
        "worldenergydata-alpha"
    ]


def test_checkout_graph_shared_between_workers_but_not_mutable(tmp_path):
    """The second reader sees the first scan, before any caller's edits."""
    import os

    from tests.helpers.selector_graph import checkout_graph

    def scan(root):
        assert root == REPO
        return {"imports": {"alpha": ["beta"]}}

    def unexpected_scan(root):
        pytest.fail("worker parsed the same checkout twice")

    first = checkout_graph(scan, tmp_path)
    first["imports"]["alpha"].clear()
    # Other platforms use a fresh per-process scan without a file lock.
    next_scan = unexpected_scan if os.name == "posix" else scan
    assert checkout_graph(next_scan, tmp_path) == {"imports": {"alpha": ["beta"]}}


def test_selector_fixture_reuses_scan_across_test_directories(
    pytestconfig, tmp_path_factory, shared_selector_scan
):
    """CI and workflow conftests can both register the fixture in one worker."""
    from contextlib import contextmanager

    import package_closure

    from tests.helpers import selector_graph

    second_registration = contextmanager(
        selector_graph.shared_selector_scan.__wrapped__
    )
    with second_registration(pytestconfig, tmp_path_factory) as second_scan:
        assert second_scan is shared_selector_scan
        assert package_closure.scan is shared_selector_scan
    assert package_closure.scan is shared_selector_scan
