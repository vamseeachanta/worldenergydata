"""Executable documentation contracts for issue #1351 (2026), defects 1–5."""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
COMPAT = ROOT / "src/worldenergydata/modules/marine_safety/docs"
CANONICAL = (
    ROOT
    / "packages/worldenergydata-marine_safety/src/worldenergydata/marine_safety/docs"
)


# Issues filed from each draft on 19 December 2026. Canonical draft 9 was
# already finished (#1239), so it has none.
CANONICAL_ISSUES = {n: 2444 + n for n in range(1, 9)}
COMPAT_ISSUES = {1: 2453, 4: 2454}


@pytest.mark.parametrize(
    ("docs", "issues"), [(CANONICAL, CANONICAL_ISSUES), (COMPAT, COMPAT_ISSUES)]
)
def test_every_draft_names_its_issue_and_the_pack_uses_it(docs, issues):
    """Defects 1-2: no reference may point at a draft that was never filed."""
    pack = (docs / "agent-pack.md").read_text(encoding="utf-8")
    assert not re.search(r"issue pending|unfiled|draft \d", pack, re.IGNORECASE)
    drafts = (docs / "ISSUES_DRAFT.md").read_text(encoding="utf-8")
    filed = re.findall(r"^## Draft (\d+):.*\n\nFiled as #(\d+)", drafts, re.MULTILINE)
    assert {int(n): int(issue) for n, issue in filed} == issues
    for issue in issues.values():
        assert f"#{issue}" in pack


def test_expected_failures_name_filed_issues():
    """Each expected failure belongs to the issue for its test file."""
    entries = json.loads(
        (ROOT / "tests/unit/marine_safety/baseline_failures.json").read_text(
            encoding="utf-8"
        )
    )
    expected = {
        "test_uscg_scraper.py": CANONICAL_ISSUES[3],
        "test_validators.py": CANONICAL_ISSUES[4],
        "test_correlation.py": CANONICAL_ISSUES[5],
        "test_cause_statistics.py": CANONICAL_ISSUES[8],
    }
    found = {(Path(e["nodeid"].split("::")[0]).name, e["issue"]) for e in entries}
    # Entries leave the file as their issues are fixed (#2447, #2449 and #2452
    # in PR #2468), so the check is that every entry left names the right issue.
    assert found <= set(expected.items())


def test_gate_c3_has_baseline_verdict_and_is_counted():
    """Defect 3: the audit's excluded-file count and collection error remain FAIL.

    Source: issue #1351, defect 3 (2026): 52 omitted files and one collection
    error at the historical pin. Gate total is independently counted from rows.
    """
    pack = (COMPAT / "agent-pack.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| (C\d+) \|.*$", pack, re.MULTILINE)
    c3 = next(line for line in pack.splitlines() if line.startswith("| C3 |"))
    assert "baseline FAIL" in c3
    assert "52" in c3 and "1 collection error" in c3 and "#1239" in c3
    total = re.search(r"total = (\d+)\.", pack)
    assert total and int(total.group(1)) == len(rows)
    assert "C3 included" in pack


def test_c4_counts_only_legacy_examples():
    """Defect 4: R3's canonical import cannot count toward compatibility C4."""
    pack = (COMPAT / "agent-pack.md").read_text(encoding="utf-8")
    c4 = next(line for line in pack.splitlines() if line.startswith("| C4 |"))
    assert "R1 and R2" in c4
    assert "R3" not in c4
    assert "2 PASS" in c4  # Source: the two legacy-path nodes in pack section 4.
    assert "canonical-only" in pack


def test_identity_example_cites_executable_evidence():
    """Defect 5: every inventoried suffix has measured identity and warning data."""
    pack = (COMPAT / "agent-pack.md").read_text(encoding="utf-8")
    # The suffix inventory is the application contract in pack sections 2 and 5.
    for suffix in (
        "(empty)",
        ".analysis",
        ".analysis.incidents",
        ".importers",
        ".processors",
    ):
        assert f"| `{suffix}` | True | DeprecationWarning |" in pack
    assert "test_marine_safety_redirect_identity_and_warning" in pack
    assert "Before: 4/56" in pack  # Source: collection regression's recorded red run.
    assert "After: 56/56" in pack  # Source: the independent disk/pytest set comparison.
