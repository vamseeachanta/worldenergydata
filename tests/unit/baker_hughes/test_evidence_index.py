"""Keep the #1336 test evidence index in the pack equal to the test files.

The index lists test definitions, not source qualification. Counts are read
from each file's syntax tree, so a parametrised test counts once.
"""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PACK = (
    ROOT
    / "packages/worldenergydata-baker_hughes/src/worldenergydata/baker_hughes"
    / "docs/agent-pack.md"
)
HEADING = "## 18. Test evidence index (#1336)"
ROW = re.compile(r"^\| `(tests/[^`]+\.py)` \| (\d+) \|", re.MULTILINE)
NODE = re.compile(r"`(tests/[^`:]+\.py)::(\w+)::(\w+)`")


def _section():
    pack = PACK.read_text("utf-8")
    assert HEADING in pack
    body = pack.split(HEADING, 1)[1]
    return body.split("\n## ", 1)[0]


def _test_files():
    files = {ROOT / "tests/test_baker_hughes_loader.py"}
    files.update((ROOT / "tests/unit/baker_hughes").glob("test_*.py"))
    return {path.relative_to(ROOT).as_posix(): path for path in files}


def _definitions(path):
    tree = ast.parse(path.read_bytes())
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name.startswith("test")
    ]


def test_index_lists_every_test_file_with_its_definition_count():
    section = _section()
    listed = {path: int(count) for path, count in ROW.findall(section)}
    files = _test_files()
    assert listed.keys() == files.keys()
    actual = {name: len(_definitions(path)) for name, path in files.items()}
    assert listed == actual
    total = sum(actual.values())
    assert f"{total} test definitions in {len(files)} files" in " ".join(
        section.split()
    )


def test_regression_examples_name_existing_tests():
    nodes = NODE.findall(_section())
    assert len(nodes) == 3
    for path, cls, name in nodes:
        tree = ast.parse((ROOT / path).read_bytes())
        owner = next(
            n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls
        )
        assert name in {n.name for n in owner.body if isinstance(n, ast.FunctionDef)}
