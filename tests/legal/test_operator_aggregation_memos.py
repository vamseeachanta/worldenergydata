"""Issue 420 acceptance item: the committed HSE memos pass the checker.

Each memo is copied alone into a temporary report directory and scanned with the
operator list in ``data/modules/bsee/`` and this repository's
``.legal-deny-list.yaml``. The shared workspace list is kept outside this
repository, so CI scans with the local half of the union only; the run with the
shared list is recorded in ``data/modules/bsee/operator-aggregation-denylist.md``.

A positive control on the same path shows that the scan can fail: a copy of the
memo with one listed operator name appended is blocked.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CHECKER = ROOT / "scripts/legal/check-operator-aggregation.sh"
LOCAL_LIST = ROOT / ".legal-deny-list.yaml"

MEMOS = {
    "drilling": ROOT / "reports/hse/drilling-hse-patterns-2026-10-22.md",
    # Phase 0 exploration report; the Phase 1A pattern memo it defers is not written.
    "phase-0": ROOT / "reports/hse/intervention-hse-patterns-2026-05-18.md",
    "phase-1b": ROOT / "docs/analysis/bsee/intervention-hse-phase1b.md",
}


def scan(report_dir):
    env = {
        key: value for key, value in os.environ.items() if not key.startswith("GIT_")
    }
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [
            "bash",
            str(CHECKER),
            "--reports",
            str(report_dir),
            "--workspace-denylist",
            str(LOCAL_LIST),
        ],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
    )


@pytest.mark.parametrize("memo", sorted(MEMOS))
def test_memo_has_no_blocking_match(tmp_path, memo):
    shutil.copy2(MEMOS[memo], tmp_path / MEMOS[memo].name)
    result = scan(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Scanned 1 report files; no blocking matches" in result.stdout


@pytest.mark.parametrize("memo", sorted(MEMOS))
def test_memo_with_listed_operator_is_blocked(tmp_path, memo):
    text = MEMOS[memo].read_text(encoding="utf-8")
    copy = tmp_path / MEMOS[memo].name
    copy.write_text(text + "\nShell Offshore Inc.\n", encoding="utf-8", newline="\n")
    result = scan(tmp_path)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "BLOCK" in result.stdout


def test_whole_hse_report_directory_has_no_blocking_match():
    reports = ROOT / "reports/hse"
    count = sum(path.is_file() for path in reports.rglob("*"))
    result = scan(reports)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"Scanned {count} report files; no blocking matches" in result.stdout


def test_wrk013_operator_tables_keep_their_counts():
    """The two rankings use neutral labels in rank order; the INC counts are unchanged."""
    lines = (
        (ROOT / "reports/hse/wrk013_hse_mishap_analysis.md")
        .read_text(encoding="utf-8")
        .splitlines()
    )
    start = lines.index("| Operator | INCs |")
    assert lines[start + 2 : start + 5] == [
        "| A | 9,490 |",
        "| B | 5,755 |",
        "| C | 4,607 |",
    ]
    start = lines.index("| Rank | Operator | INCs | Interpretation |")
    assert [line.split(" | ")[:3] for line in lines[start + 2 : start + 5]] == [
        ["| 1", "A", "9,490"],
        ["| 2", "B", "5,755"],
        ["| 3", "C", "4,607"],
    ]
