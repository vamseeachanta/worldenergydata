"""Mechanical evidence checks for the drilling knowledge pack.

The pack states that its source digests and line ranges describe an earlier
revision. These checks cover what stays true as the code changes: the pack and
the map name the same revision, and every cited file and test exists.
"""

import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = ROOT / "packages/worldenergydata-drilling/src/worldenergydata/drilling"
PACK = PACKAGE / "docs/agent-pack.md"


# Tests the pack reports on at its recorded revision; #1345 replaced them with
# the TestBreakEven cases that the pack's revision 4 rows cite.
REPLACED_TESTS = {
    "TestBreakEven::test_break_even_at_1_is_no_savings",
    "TestBreakEven::test_break_even_increases_with_higher_mob_cost",
    "TestBreakEven::test_break_even_positive_integer",
}


def test_pack_source_pin_and_digests():
    """Pack and map share one revision; five well-formed digests are retained."""
    text = PACK.read_text()
    inventory = json.loads((PACKAGE / "docs/implementation-map.json").read_text())
    assert f'| Code revision | `{inventory["revision"]}` |' in text
    assert inventory["detector_revision"] in text
    table = text.split("### C1 pinned source digests\n", 1)[1].split("### ", 1)[0]
    digests = re.findall(r"\| `([^`]+\.py)` \| `([0-9a-f]{64})` \|", table)
    assert len(digests) == 5  # Package source manifest: two exports plus three modules.
    for path, _ in digests:
        assert (PACKAGE / path).is_file()


def test_pack_source_ranges_and_regression_nodes_resolve():
    """Every source citation names a real file; each test node exists."""
    text = PACK.read_text()
    ranges = re.findall(r"\[([^\s\[\]]+):L(\d+)-L(\d+)\]", text)
    assert ranges
    for path, first, last in ranges:
        assert (ROOT / path).is_file(), path
        assert 1 <= int(first) <= int(last), (path, first, last)
    nodes = re.findall(r"(tests/[\w./-]+\.py)::([\w:]+)", text)
    assert nodes
    for path, name in nodes:
        assert (ROOT / path).is_file(), path
        if name in REPLACED_TESTS:
            continue
        definitions = ast.parse((ROOT / path).read_text()).body
        for component in name.split("::"):
            definition = next(
                n
                for n in definitions
                if isinstance(n, (ast.FunctionDef, ast.ClassDef))
                and n.name == component
            )
            if isinstance(definition, ast.ClassDef):
                definitions = definition.body


def test_pack_distinguishes_rounding_from_no_break_even():
    text = PACK.read_text()
    example = text.split("For example, `break_even_n_wells", 1)[1].split("\n\n", 1)[0]
    rows = re.findall(r"^\| (?:C9|50) \|.*", text, re.M)
    assert len(rows) == 2
    for passage in (example, *rows):
        assert "CPython 3.11" in passage and "21" in passage
        assert "CPython 3.12 raises `NoBreakEvenError`" in passage
    assert re.search(r"^\| C7 \|.*`NoBreakEvenError`", text, re.M)


def test_pack_inventory_and_detector_failure_rows():
    """Six proposed families are distinct from the unchanged external inventory."""
    text = PACK.read_text()
    assert "6 families; 10 implementation/API rows; 0 counted families" in text
    assert "0 external in-package rows" in text
    failures = text.split("## 6. Known failure modes and pitfalls", 1)[1].split(
        "## 7.", 1
    )[0]
    covered = set(range(1, 17)) | {44, 45}
    for line in failures.splitlines():
        match = re.match(r"\| (\d+) \|", line)
        if match and int(match.group(1)) in covered:
            assert "tests/unit/drilling/test_" in line
            assert "no detection check exists" not in line
    assert (
        "Independent physical duration-law qualification remains outside scope" in text
    )


def test_revision_history_keeps_three_columns_and_issue_dates():
    """A failure-row update must not overwrite numbered revision-history rows."""
    from datetime import date

    history = PACK.read_text().split("### Revision history", 1)[1].split("## 1.", 1)[0]
    rows = [line for line in history.splitlines() if re.match(r"\| [0-9]", line)]
    assert rows
    for row in rows:
        cells = [cell.strip() for cell in row.strip("|").split("|")]
        assert len(cells) == 3
        date.fromisoformat(cells[1])
