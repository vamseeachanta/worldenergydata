"""Repository code paths named in repaired documentation pages exist (issue #2765)."""

import datetime
import re
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
# A backticked span on one line; fenced blocks are not checked.
CODE_SPAN = re.compile(r"`([^`\n]+)`")
# Every repository path inside a span, after any command words or flags; a
# ``:12``, ``:12-14``, ``:func`` or ``::Cls`` suffix stops the path.
CODE_PATH = re.compile(
    r"(?<![\w./-])((?:src|tests|scripts|config|examples|notebooks|packages|docs|\.github)/[A-Za-z0-9_./-]+)"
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
    # Domain: text is exactly a str (a str subclass such as np.str_, bytes,
    # None, bool, NaN, NumPy scalars, timedelta, datetime, complex and masked
    # entries are refused) that encodes as UTF-8; root is a pathlib.Path.
    if type(text) is not str:
        raise TypeError(f"text must be str, not {type(text).__name__}")
    text.encode("utf-8")  # UnicodeEncodeError (a ValueError) on lone surrogates
    if not isinstance(root, Path):
        raise TypeError(f"root must be a Path, not {type(root).__name__}")
    paths = {p for span in CODE_SPAN.findall(text) for p in CODE_PATH.findall(span)}
    return sorted(p for p in paths if not (root / p).exists())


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
        "`pytest src/x/gone.py`",
        "`python -m pytest src/x/gone.py`",
        "`uv run pytest src/x/gone.py`",
        "`pytest -q src/x/gone.py`",
        "`python3 src/x/gone.py --format json`",
    ],
)
def test_stale_path_with_suffix_is_caught(tmp_path, ref):
    assert _missing(f"See {ref} here.", tmp_path) == ["src/x/gone.py"]


def test_every_path_in_a_span_is_checked(tmp_path):
    (tmp_path / "tests/unit").mkdir(parents=True)
    (tmp_path / "tests/unit/here.py").write_text("", encoding="utf-8")
    text = "Run `pytest tests/unit/GONE_a.py tests/modules/GONE_b.py:3` now."
    assert _missing(text, tmp_path) == [
        "tests/modules/GONE_b.py",
        "tests/unit/GONE_a.py",
    ]
    assert _missing("`pytest tests/unit/here.py tests/gone.py`", tmp_path) == [
        "tests/gone.py"
    ]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "no code here",
        "`tests/`",
        "https://example.org/src/x/gone.py",
        "`https://example.org/src/x/gone.py`",
        "```bash\nls src/x/gone.py\n```",
    ],
)
def test_text_without_a_checked_path_gives_nothing(tmp_path, text):
    assert _missing(text, tmp_path) == []


@pytest.mark.parametrize(
    "text",
    [
        None,
        True,
        np.bool_(True),
        float("nan"),
        np.nan,
        np.int64(3),
        np.timedelta64(1, "D"),
        np.datetime64("2026-12-26"),
        datetime.timedelta(days=1),
        datetime.datetime(2026, 12, 26),
        1 + 2j,
        np.ma.masked,
        np.str_("`src/x/gone.py`"),
        b"`src/x/gone.py`",
        "`src/x/gone.py` \ud800",
    ],
)
def test_text_outside_the_domain_is_refused(tmp_path, text):
    with pytest.raises((TypeError, ValueError)):
        _missing(text, tmp_path)


@pytest.mark.parametrize(
    "root", [None, "docs", True, np.bool_(False), float("nan"), np.int64(1)]
)
def test_root_outside_the_domain_is_refused(root):
    with pytest.raises(TypeError):
        _missing("`src/x/gone.py`", root)


def test_existing_path_with_name_suffix_passes(tmp_path):
    (tmp_path / "src/x").mkdir(parents=True)
    (tmp_path / "src/x/here.py").write_text("", encoding="utf-8")
    assert _missing("`src/x/here.py:func` and `src/x/here.py::Cls`", tmp_path) == []


@pytest.mark.parametrize("name", REPAIRED)
def test_code_paths_exist(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    missing = _missing(text, ROOT)
    assert missing == [], f"{name}: {missing}"


def _llm_extra():
    import tomllib

    extras = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    names = extras["project"]["optional-dependencies"]["llm"]
    return [re.split(r"[\s<>=!~;\[]", n, maxsplit=1)[0] for n in names]


def test_llm_install_check_imports_every_llm_extra_package():
    # The page's verify step must fail when the [llm] extra is not installed:
    # a stubbed unit test passes without it, so the step must import each package.
    text = (ROOT / "docs/INSTALLATION_LLM.md").read_text(encoding="utf-8")
    steps = [line for line in text.splitlines() if "to verify installation" in line]
    assert steps, "INSTALLATION_LLM.md has no 'verify installation' step"
    for step in steps:
        assert "pytest" not in step, step
        imported = set(
            re.findall(r"import ([\w, ]+)", step)[0].replace(" ", "").split(",")
        )
        assert set(_llm_extra()) <= imported, step


def test_bsee_catalog_gives_49_as_fixed_without_a_stale_line():
    # #49 closed on 2026-12-18 (fixed by #1226 and #1366); well_api12.py:511
    # is inside prepare_completion_data, not the 'Total Depth Date' reads.
    text = (ROOT / "docs/data/bsee-source-catalog.md").read_text(encoding="utf-8")
    assert not re.search(r"well_api12\.py:\d", text)
    bullet = text[text.index("- **#49") :].split("\n- ", 1)[0]
    assert "#1226" in bullet and "#1366" in bullet, bullet
    assert "Left for" not in bullet, bullet
