"""Contracts for the marine safety compatibility enrollment (#2454).

The package-local map lists the three method families of the compatibility
pack (section 3): legacy import dispatch, wildcard export and explicit export.
Every row is a delegating helper, not an incident calculation, so no family is
counted. Line numbers and file digests describe the recorded revision and are
not compared with the current files.
"""

import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = "src/worldenergydata/modules/marine_safety"
CANONICAL = "packages/worldenergydata-marine_safety/src/worldenergydata/marine_safety"
MAP = ROOT / PACKAGE / "docs/implementation-map.json"


def definitions(path):
    """Qualified function and class names, without importing the module."""
    found = set()

    def visit(node, prefix=""):
        for child in ast.iter_child_nodes(node):
            name = prefix
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = f"{prefix}.{child.name}" if prefix else child.name
                found.add(name)
            visit(child, name)

    visit(ast.parse((ROOT / path).read_text()))
    return found


def declared_all(path):
    for node in ast.parse((ROOT / path).read_text()).body:
        if isinstance(node, ast.Assign) and any(
            getattr(target, "id", None) == "__all__" for target in node.targets
        ):
            return ast.literal_eval(node.value)
    return None


def load():
    return json.loads(MAP.read_text())


def rows(inventory):
    return [
        row for family in inventory["families"] for row in family["implementations"]
    ]


def test_three_families_of_the_pack_are_enrolled_and_not_counted():
    inventory = load()
    assert inventory["status"] == "pending_review"
    assert re.fullmatch(r"[0-9a-f]{40}", inventory["revision"])
    assert [family["id"] for family in inventory["families"]] == [
        "legacy-import-dispatch",
        "wildcard-export",
        "explicit-export",
    ]
    for family in inventory["families"]:
        assert family["counted"] is False
        assert family["qualification"] == "NOT_EVALUATED"
        assert family["implementations"]
    assert inventory["external_map"]["in_package_rows"] == 0


def test_every_compatibility_file_is_an_export_row():
    """A file added to the package must be reviewed in the map."""
    inventory = load()
    exports = {
        row["path"]
        for family in inventory["families"]
        if family["id"] in {"wildcard-export", "explicit-export"}
        for row in family["implementations"]
    }
    files = {str(p.relative_to(ROOT)) for p in (ROOT / PACKAGE).rglob("*.py")}
    assert exports == files


def test_rows_are_delegating_helpers_that_resolve():
    for row in rows(load()):
        path = row["path"]
        assert (ROOT / path).is_file(), path
        assert row["relation"] in {"delegates", "helper"}
        assert row["basis"]
        if row["relation"] == "delegates":
            assert row["targets"], path
        if row["symbol"] is None:
            # A module row: the file defines nothing of its own, so it cannot
            # hold a second incident calculation.
            assert row["kind"] == "module"
            assert definitions(path) == set(), path
        else:
            assert row["symbol"] in definitions(path), (path, row["symbol"])


def test_dispatch_rows_live_in_the_shared_helpers():
    family = next(f for f in load()["families"] if f["id"] == "legacy-import-dispatch")
    paths = {row["path"] for row in family["implementations"]}
    assert paths == {
        "src/worldenergydata/_compat.py",
        "src/worldenergydata/modules/__init__.py",
    }


def test_export_rows_name_their_canonical_target_and_declared_names():
    inventory = load()
    for family in inventory["families"]:
        if family["id"] == "legacy-import-dispatch":
            continue
        for row in family["implementations"]:
            relative = Path(row["path"]).relative_to(PACKAGE)
            assert row["targets"] == [f"{CANONICAL}/{relative.as_posix()}"]
            assert (ROOT / row["targets"][0]).is_file()
            assert row.get("exports") == declared_all(row["path"])
