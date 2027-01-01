"""Repository code paths named in repaired documentation pages exist (issue #2765)."""

import ast
import datetime
import re
import shlex
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
# A backticked span on one line. A fenced block is not read as a whole, but a
# backticked span on one of its lines is checked like any other span.
CODE_SPAN = re.compile(r"`([^`\n]+)`")
# Every repository path inside a span, after any command words or flags; a
# ``:12``, ``:12-14``, ``:func`` or ``::Cls`` suffix stops the path. A leading
# ``./`` (``./scripts/run.sh``) is accepted and dropped; ``../`` is not a root path.
CODE_PATH = re.compile(
    r"(?<![\w./-])(?:\./)?"
    r"((?:src|tests|scripts|config|examples|notebooks|packages|docs|\.github)"
    r"/[A-Za-z0-9_./-]+)"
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


def test_dot_slash_path_is_checked(tmp_path):
    # Issue #2839 read, point 1: `./scripts/x.sh` was skipped by the lookbehind.
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/here.sh").write_text("", encoding="utf-8")
    assert _missing("Execute `./scripts/does-not-exist-2839.sh`", tmp_path) == [
        "scripts/does-not-exist-2839.sh"
    ]
    assert _missing("`./scripts/here.sh` and `./tests/gone.py`", tmp_path) == [
        "tests/gone.py"
    ]
    assert _missing("Execute `./scripts/here.sh --all`", tmp_path) == []
    # ../ is relative to the page, not the repository root, and .x/ is not ./
    assert _missing("`../scripts/gone.sh` `x./scripts/gone.sh`", tmp_path) == []


def test_user_prompt_page_with_a_broken_dot_slash_path_fails():
    page = (ROOT / "docs/guides/user_prompt.md").read_text(encoding="utf-8")
    assert "`./scripts/run_all_analyses.sh`" in page
    broken = page.replace(
        "`./scripts/run_all_analyses.sh`", "`./scripts/does-not-exist-2839.sh`"
    )
    assert _missing(broken, ROOT) == ["scripts/does-not-exist-2839.sh"]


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
    try:
        import tomllib
    except ModuleNotFoundError:  # Python 3.10: tomli is in uv.lock for < 3.11
        import tomli as tomllib

    extras = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    names = extras["project"]["optional-dependencies"]["llm"]
    return [re.split(r"[\s<>=!~;\[]", n, maxsplit=1)[0] for n in names]


def _imported_modules(command):
    # Domain: command is exactly a str (np.str_, bytes, None, bool, NaN, NumPy
    # scalars, timedelta, datetime, complex and masked entries are refused with
    # TypeError) holding one ``python``/``python3`` ``-c`` command whose code
    # parses as Python; anything else is malformed text (ValueError). Returns
    # the top-level package of every import statement the code runs
    # unconditionally: commented-out imports and imports nested under
    # if/try/def/class are not counted.
    if type(command) is not str:
        raise TypeError(f"command must be str, not {type(command).__name__}")
    try:
        words = shlex.split(command)
    except ValueError as exc:
        raise ValueError(f"malformed command: {command!r}") from exc
    if len(words) != 3 or words[0] not in ("python", "python3") or words[1] != "-c":
        raise ValueError(f"not a single python -c command: {command!r}")
    try:
        tree = ast.parse(words[2])
    except SyntaxError as exc:
        raise ValueError(f"python -c code does not parse: {words[2]!r}") from exc
    names = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


def _verify_commands(text):
    # Every backticked span on the page's 'to verify installation' lines.
    steps = [line for line in text.splitlines() if "to verify installation" in line]
    assert steps, "INSTALLATION_LLM.md has no 'verify installation' step"
    for step in steps:
        assert "pytest" not in step, step
    return [s for step in steps for s in CODE_SPAN.findall(step) if "python" in s]


LLM_PAGE = "docs/INSTALLATION_LLM.md"


def test_pytest_cannot_verify_installation_alongside_valid_imports():
    text = (ROOT / LLM_PAGE).read_text(encoding="utf-8")
    with pytest.raises(AssertionError, match="pytest"):
        _verify_commands(text + "\nRun `pytest tests/unit` to verify installation")


def test_llm_install_check_imports_every_llm_extra_package():
    # The page's verify step must fail when the [llm] extra is not installed:
    # a stubbed unit test passes without it, so the step must import each package.
    commands = _verify_commands((ROOT / LLM_PAGE).read_text(encoding="utf-8"))
    assert commands, "no python command on the verify step"
    for command in commands:
        assert set(_llm_extra()) <= _imported_modules(command), command


@pytest.mark.parametrize(
    "command",
    [
        'python -c "# import transformers, torch, sentencepiece, accelerate; '
        'from transformers import pipeline"',
        'python -c "pass  # import transformers, torch, sentencepiece, accelerate"',
        'python -c "if False: import transformers, torch, sentencepiece, accelerate"',
        "python -c \"print('import transformers, torch, sentencepiece, accelerate')\"",
        'python -c "import transformers, torch, sentencepiece"',
    ],
)
def test_a_disabled_or_partial_import_command_is_caught(command):
    assert not set(_llm_extra()) <= _imported_modules(command)


def test_imported_modules_reads_executable_imports():
    got = _imported_modules(
        'python3 -c "import a.b, c; from d.e import f; from . import g; x = 1"'
    )
    assert got == {"a", "c", "d"}
    assert _imported_modules('python -c ""') == set()


@pytest.mark.parametrize(
    "command",
    [
        None,
        True,
        np.bool_(True),
        float("nan"),
        np.int64(3),
        np.timedelta64(1, "D"),
        np.datetime64("2026-12-26"),
        datetime.timedelta(days=1),
        datetime.datetime(2026, 12, 26),
        1 + 2j,
        np.ma.masked,
        np.str_('python -c "import torch"'),
        b'python -c "import torch"',
    ],
)
def test_imported_modules_refuses_a_non_str(command):
    with pytest.raises(TypeError):
        _imported_modules(command)


@pytest.mark.parametrize(
    "command",
    [
        "",
        "import torch",
        'python -c "import torch',
        'python -c "import (torch"',
        'pytest -c "import torch"',
        'python -c "import torch" extra',
        'python -m "import torch"',
    ],
)
def test_imported_modules_refuses_malformed_text(command):
    with pytest.raises(ValueError):
        _imported_modules(command)


CATALOG = "docs/data/bsee-source-catalog.md"
ISSUE_49 = "https://github.com/vamseeachanta/worldenergydata/issues/49"
FIXED_BY = re.compile(
    r"It was fixed by \[#1226\]\(https://github\.com/vamseeachanta/worldenergydata/pull/1226\)"
    r" and \[#1366\]\(https://github\.com/vamseeachanta/worldenergydata/pull/1366\)"
)
CLOSED = re.compile(
    r"closed on 18 Dec 2026 \(UTC\) by a comment naming both "
    r"\(\[closing comment\]\(" + re.escape(ISSUE_49) + r"#issuecomment-7847369089\)\)"
)


def _check_49_bullet(text):
    # #49 closed 2026-12-18T16:56:59Z with the comment "Done on main in #1226
    # and #1366"; both PRs change the 'Total Depth Date' reads in well_api12.py.
    # well_api12.py:511 is inside prepare_completion_data, so no line number.
    assert not re.search(r"well_api12\.py:\d", text)
    bullet = text[text.index("- **#49") :].split("\n- ", 1)[0]
    flat = " ".join(bullet.split())
    assert FIXED_BY.search(flat), bullet
    assert CLOSED.search(flat), bullet
    for stale in ("Left for", "still broken", "not fixed", "unfixed"):
        assert stale not in flat, bullet


def test_bsee_catalog_gives_49_as_fixed_with_its_records():
    _check_49_bullet((ROOT / CATALOG).read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "old, new",
    [
        ("It was fixed by", "It is still broken after"),
        ("It was fixed by", "It was not fixed by"),
        ("18 Dec 2026", "18 Nov 2026"),
        ("pull/1366", "pull/1367"),
        ("#issuecomment-7847369089", ""),
    ],
)
def test_a_changed_49_bullet_is_caught(old, new):
    text = (ROOT / CATALOG).read_text(encoding="utf-8")
    assert old in text
    with pytest.raises(AssertionError):
        _check_49_bullet(text.replace(old, new))
