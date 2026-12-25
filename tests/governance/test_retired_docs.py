"""Docs retired whole by the doc audit stay retired (issue #2765).

A retired doc is a dated record whose code paths mostly no longer exist; git history keeps it.
"""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

# docs/modules/fdas/DEPLOYMENT-CHECKLIST.md: 22 of its 29 code paths were stale (doc_audit, 25 Dec 2026),
# and it named a private source path.
RETIRED = ["docs/modules/fdas/DEPLOYMENT-CHECKLIST.md"]


@pytest.mark.parametrize("name", RETIRED)
def test_retired_doc_is_absent(name):
    assert not (
        ROOT / name
    ).exists(), f"{name} was retired; restore it only with its code paths repaired"
