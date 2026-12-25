"""The agent pack's sweep-table rows for landman.py point at the right lines.

The table cites lines "relative to the header package at the sweep pin", so
each row is read against that commit's landman.py: a collection-failure row
must land on the ``except`` inside ``_collect_data``, an ownership-search row
on the ``except`` inside ``search_ownership``. The pin must be in the clone;
a shallow clone without it skips with that reason.
"""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = "packages/worldenergydata-landman/src/worldenergydata/landman"
PACK = ROOT / PACKAGE / "docs" / "agent-pack.md"
SWEEP_PIN = "595fb57534f15435a5a051ccd103bb4fb9164bb5"

# Row symptom text -> function whose ``except Exception`` the row describes.
ROWS = {
    "a collection failure stays as text under `<type>_error`": "_collect_data",
    "Unexpected ownership-search exceptions": "search_ownership",
}


def _pinned_source() -> list:
    try:
        out = subprocess.run(
            ["git", "show", f"{SWEEP_PIN}:{PACKAGE}/landman.py"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        pytest.skip(f"sweep pin {SWEEP_PIN[:9]} is not in this clone")
    return out.stdout.splitlines()


def _enclosing_function(lines: list, number: int) -> str:
    for line in reversed(lines[:number]):
        found = re.match(r"\s*def (\w+)\(", line)
        if found:
            return found.group(1)
    return ""


@pytest.mark.parametrize("symptom", sorted(ROWS))
def test_sweep_row_cites_the_except_line_at_the_pin(symptom):
    rows = [
        line
        for line in PACK.read_text(encoding="utf-8").splitlines()
        if line.startswith("| `landman.py:") and symptom in line
    ]
    assert len(rows) == 1, rows
    number = int(re.match(r"\| `landman\.py:(\d+)`", rows[0]).group(1))
    lines = _pinned_source()
    assert 1 <= number <= len(lines)
    assert lines[number - 1].strip() == "except Exception as e:", lines[number - 1]
    assert _enclosing_function(lines, number) == ROWS[symptom]
