"""Repository code paths named in repaired documentation pages exist (issue #2765)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CODE_PATH = re.compile(
    r"`((?:src|tests|scripts|config|examples|notebooks|packages)/[A-Za-z0-9_./-]+)`"
)

# Pages whose stale code paths have been repaired; add a page once its paths are fixed.
REPAIRED = [
    "docs/data/bsee-source-catalog.md",
    "docs/data/DATA_INVENTORY_ANALYSIS.md",
    "docs/data/DATA_MAP.md",
    "docs/data/TWO_TIER_DATA.md",
    "docs/data-sources/DATA_ACQUISITION_GUIDE.md",
    "docs/data-sources/DOWNLOAD_INSTRUCTIONS.md",
    "docs/data-sources/bsee/data/local_field_development_sources.md",
    "docs/hse/URL_REFRESH_INTEGRATION.md",
    "docs/knowledge-base/bsee/data-sources/raw-data-downloads.md",
    "docs/modules/bsee/well-path-3d-plotly.md",
    "docs/modules/bsee/well-path-3d-threejs.md",
    "docs/modules/marine_safety/incident_cause_research.md",
]


@pytest.mark.parametrize("name", REPAIRED)
def test_code_paths_exist(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    missing = sorted({p for p in CODE_PATH.findall(text) if not (ROOT / p).exists()})
    assert missing == [], f"{name}: {missing}"
