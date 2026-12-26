"""Repository code paths named in repaired documentation pages exist (issue #2765)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CODE_PATH = re.compile(
    r"`(?:[a-z]+ )?((?:src|tests|scripts|config|examples|notebooks|packages|docs|\.github)/[A-Za-z0-9_./-]+)(?::[0-9]+(?:-[0-9]+)?|::?[A-Za-z_][A-Za-z0-9_.]*)?`"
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
    "docs/INSTALLATION_LLM.md",
    "docs/data/rig-fleet-website-validation.md",
    "docs/guides/QUICK_START.md",
    "docs/guides/user_prompt.md",
    "docs/knowledge-base/bsee/integration/codebase-mapping.md",
    "docs/modules/bsee/well_data_verification/troubleshooting.md",
    "docs/modules/cost/ANNUAL_DISCLOSURES.md",
    "docs/modules/data_sodir/cross_regional_tutorial.md",
    "docs/modules/repository-architecture.md",
]


def _missing(text, root):
    return sorted({p for p in CODE_PATH.findall(text) if not (root / p).exists()})


def test_repaired_names_are_unique_doc_pages():
    # Domain of test_code_paths_exist(name): a plain str naming a unique .md page under docs/.
    assert all(type(n) is str for n in REPAIRED)
    assert len(set(REPAIRED)) == len(REPAIRED)
    assert all(n.startswith("docs/") and n.endswith(".md") for n in REPAIRED)


@pytest.mark.parametrize(
    "ref",
    [
        "`src/x/gone.py`",
        "`src/x/gone.py:12`",
        "`src/x/gone.py:12-14`",
        "`src/x/gone.py:func`",
        "`src/x/gone.py::Cls`",
        "`src/x/gone.py:Cls.method`",
    ],
)
def test_stale_path_with_suffix_is_caught(tmp_path, ref):
    assert _missing(f"See {ref} here.", tmp_path) == ["src/x/gone.py"]


def test_existing_path_with_name_suffix_passes(tmp_path):
    (tmp_path / "src/x").mkdir(parents=True)
    (tmp_path / "src/x/here.py").write_text("", encoding="utf-8")
    assert _missing("`src/x/here.py:func` and `src/x/here.py::Cls`", tmp_path) == []


@pytest.mark.parametrize("name", REPAIRED)
def test_code_paths_exist(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    missing = _missing(text, ROOT)
    assert missing == [], f"{name}: {missing}"
