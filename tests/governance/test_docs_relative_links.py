"""Relative links in repaired documentation pages resolve to files (issue #2765)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")

# Pages whose broken links have been repaired; add a page once its links are fixed.
REPAIRED = [
    "docs/research/docs/research/fdas-integration-index.md",
    "docs/data-sources/README.md",
    "docs/knowledge-base/bsee/README.md",
    "docs/knowledge-base/bsee/data-dictionaries/index.md",
    "docs/knowledge-base/bsee/data-dictionaries/leasing/lease-fields.md",
    "docs/knowledge-base/bsee/data-dictionaries/pipelines/location-fields.md",
    "docs/knowledge-base/bsee/data-dictionaries/platforms/structure-fields.md",
    "docs/knowledge-base/bsee/data-dictionaries/production/production-fields.md",
    "docs/knowledge-base/bsee/data-sources/raw-data-downloads.md",
    "docs/knowledge-base/bsee/gis-catalog/index.md",
    "docs/knowledge-base/bsee/integration/codebase-mapping.md",
    "docs/knowledge-base/bsee/query-interfaces/index.md",
    "docs/knowledge-base/bsee/query-interfaces/pipeline-query.md",
    "docs/knowledge-base/bsee/query-interfaces/platform-query.md",
    "docs/knowledge-base/bsee/regions/alaska.md",
    "docs/data/DATA_MAP.md",
    "docs/data/LOCAL_DATA_PATTERN.md",
    "docs/data-sources/equipment/x_tree/x_tree.md",
    "docs/modules/bsee/data-refresh-architecture/README.md",
    "docs/modules/marine_safety/LLM_INTEGRATION_GUIDE.md",
    "docs/modules/marine_safety/cause_mapping_reference.md",
    "docs/reference/index.md",
    "docs/reference/petroleum-domain/petrophysics-fundamentals.md",
    "docs/reference/petroleum-domain/reserves-classification.md",
    "docs/reference/petroleum-domain/well-performance-ipr.md",
    "docs/user-guide/index.md",
    "docs/analysis-guides/index.md",
    "docs/examples/index.md",
]


def _relative_targets(page):
    for target in LINK.findall(page.read_text(encoding="utf-8")):
        if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith(("#", "/")):
            continue
        yield target.split("#", 1)[0]


@pytest.mark.parametrize("name", REPAIRED)
def test_relative_links_resolve(name):
    page = ROOT / name
    broken = [
        t
        for t in _relative_targets(page)
        if "\\" in t or not (page.parent / t).exists()
    ]
    assert broken == [], f"{name}: {broken}"
