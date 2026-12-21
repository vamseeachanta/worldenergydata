"""The wheel-excludes check flags a shipped excluded path and passes a clean wheel."""

import importlib.util
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location(
    "check_wheel_excludes", ROOT / "scripts/ci/check_wheel_excludes.py"
)
check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)

WHEEL = "worldenergydata_marine_safety-0.1.0-py3-none-any.whl"


def _wheel(tmp_path, names, filename=WHEEL):
    path = tmp_path / filename
    with ZipFile(path, "w") as wheel:
        for name in names:
            wheel.writestr(name, "x")
    return path


def test_clean_wheel_passes(tmp_path):
    path = _wheel(
        tmp_path,
        [
            "worldenergydata/marine_safety/__init__.py",
            "worldenergydata/marine_safety/README.md",
        ],
    )

    assert check.check_wheel(path) == []
    assert check.main([str(path)]) == 0


def test_shipped_assessment_document_fails(tmp_path, capsys):
    path = _wheel(
        tmp_path,
        [
            "worldenergydata/marine_safety/README.md",
            "worldenergydata/marine_safety/docs/agent-pack.md",
        ],
    )

    [message] = check.check_wheel(path)
    assert "worldenergydata/marine_safety/docs/agent-pack.md" in message
    assert "#2446" in message
    assert check.main([str(path)]) == 1


def test_other_wheels_are_not_checked(tmp_path):
    other = _wheel(
        tmp_path,
        ["worldenergydata/bsee/docs/x.md"],
        "worldenergydata_bsee-0.1.0-py3-none-any.whl",
    )

    assert check.check_wheel(other) == []


def test_a_missing_marine_safety_wheel_fails(tmp_path):
    other = _wheel(
        tmp_path,
        ["worldenergydata/bsee/x.py"],
        "worldenergydata_bsee-0.1.0-py3-none-any.whl",
    )

    assert check.main([str(other)]) == 1
