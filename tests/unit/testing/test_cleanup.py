"""Exercise cleanup only on disposable test modules."""

import pytest

from worldenergydata.testing.cleanup.consolidate_tests import (
    TestConsolidator as Consolidator,
)
from worldenergydata.testing.cleanup.test_analyzer import analyze_and_cleanup


def test_archive_is_recoverable(tmp_path):
    source = tmp_path / "test_rate.py"
    source.write_text("def  test_rate_legacy(): assert 0.3048 > 0\n")
    analyze_and_cleanup(tmp_path, False)
    archive = tmp_path / "archived_tests" / "archived_test_rate.py"
    namespace = {}
    exec(archive.read_text(), namespace)
    namespace["test_rate_legacy"]()
    assert not source.exists()


def test_archive_keeps_active_tests_and_helpers(tmp_path):
    source = tmp_path / "test_rate.py"
    helper = "def rate(): return 42\n"
    active = "def test_current(): assert rate() == 42\n"
    original = helper + "def test_rate_legacy(): assert rate() > 0\n" + active
    source.write_text(original)
    analyze_and_cleanup(tmp_path, False)
    assert source.read_text() == helper + active
    archive = tmp_path / "archived_tests" / "archived_test_rate.py"
    assert archive.read_text() == original


def test_archive_error_stops_cleanup(tmp_path):
    source = tmp_path / "test_rate.py"
    original = "def  test_rate_legacy(): assert 0.3048 > 0\n"
    source.write_text(original)
    (tmp_path / "archived_tests" / "archived_test_rate.py").mkdir(parents=True)
    empty = tmp_path / "test_empty.py"
    empty.touch()
    with pytest.raises(OSError):
        analyze_and_cleanup(tmp_path, False)
    assert source.read_text() == original
    assert empty.exists()


def test_preserve_helper_and_remove_empty_file(tmp_path):
    helper = tmp_path / "test_support.py"
    helper.write_text("def barrels(): return 42\n")
    empty = tmp_path / "test_empty.py"
    empty.touch()
    analyze_and_cleanup(tmp_path, False)
    namespace = {}
    exec(helper.read_text(), namespace)
    assert namespace["barrels"]() == 42
    assert not empty.exists()


def test_preserve_existing_suite(tmp_path):
    target = tmp_path / "test_consolidated_application.py"
    original = 'def test_production(): assert False, "bad production"\n'
    target.write_text(original)
    with pytest.raises(FileExistsError, match=target.name):
        Consolidator(tmp_path).write_consolidated_tests(tmp_path)
    assert target.read_text() == original


def test_refuse_to_discard_assertions(tmp_path):
    source = tmp_path / "test_rate.py"
    source.write_text(
        "def test_rate_1(): assert -1 >= 0\ndef test_rate_2(): assert 1 >= 0\n"
    )
    with pytest.raises(NotImplementedError):
        Consolidator(tmp_path).consolidate_similar_tests(
            [f"{source}::test_rate_1", f"{source}::test_rate_2"]
        )


@pytest.mark.parametrize(
    "filename, function",
    [
        ("test_consolidated_application.py", "test_field_application"),
        ("test_consolidated_excel.py", "test_excel_data_extraction"),
    ],
)
def test_generated_cases_require_data(tmp_path, monkeypatch, filename, function):
    monkeypatch.chdir(tmp_path)
    Consolidator(tmp_path).write_consolidated_tests(tmp_path)
    namespace = {"__name__": "generated"}
    exec((tmp_path / filename).read_text(), namespace)
    case = namespace[function]
    for value in case.pytestmark[0].args[1]:
        with pytest.raises(pytest.fail.Exception, match="Missing"):
            case(value)
        if function == "test_field_application":
            (tmp_path / "data" / "bsee" / value).mkdir(parents=True)
        else:
            reports = tmp_path / "data" / "reports"
            reports.mkdir(parents=True, exist_ok=True)
            (reports / f"{value}.xlsx").touch()
        with pytest.raises(pytest.fail.Exception, match="not implemented"):
            case(value)


def test_import_cleanup_preserves_module_prologue(tmp_path):
    source = tmp_path / "test_rate.py"
    source.write_text(
        '"""Rate checks."""\nfrom __future__ import annotations\n'
        "import sys\nimport math\ndef test_rate(): assert math.isfinite(42)\n"
    )
    analyze_and_cleanup(tmp_path, False)
    namespace = {}
    exec(source.read_text(), namespace)
    assert "import math\nimport sys" in source.read_text()
    assert namespace["__doc__"] == "Rate checks."
    namespace["test_rate"]()


@pytest.mark.parametrize("directory", ["", "   "])
def test_blank_directory_cannot_target_working_tree(tmp_path, monkeypatch, directory):
    monkeypatch.chdir(tmp_path)
    other = tmp_path / "unrelated"
    other.mkdir()
    source = other / "test_settings.py"
    source.write_text("RATE = 45\n")
    with pytest.raises(ValueError):
        analyze_and_cleanup(directory, False)
    assert source.read_text() == "RATE = 45\n"


@pytest.mark.parametrize("flag", [None, 0, "false"])
def test_cleanup_requires_boolean(tmp_path, flag):
    source = tmp_path / "test_support.py"
    source.write_text("RATE = 42\n")
    with pytest.raises(TypeError):
        analyze_and_cleanup(tmp_path, flag)
    assert source.read_text() == "RATE = 42\n"
