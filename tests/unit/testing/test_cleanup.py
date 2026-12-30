"""Exercise cleanup only on disposable test modules."""

import subprocess
import sys
from datetime import datetime, timedelta

import numpy as np
import pytest

from worldenergydata.testing.cleanup.consolidate_tests import (
    TestConsolidator as Consolidator,
)
from worldenergydata.testing.cleanup.test_analyzer import TestAnalyzer as Analyzer
from worldenergydata.testing.cleanup.test_analyzer import TestCleaner as Cleaner
from worldenergydata.testing.cleanup.test_analyzer import analyze_and_cleanup


def test_cleanup_keeps_active_tests_regardless_of_name(tmp_path):
    source = tmp_path / "test_extra.py"
    original = (
        "def test_water_temperature(): assert False\n"
        "def test_seabed_temperature_floors_in_deep_water(): pass\n"
        "def test_seabed_temperature_warmer_in_shallow_water(): pass\n"
        "def test_sea_surface_temp(): pass\n"
        "def test_render_template(): pass\n"
        "def test_routes_legacy(): pass\n"
        "def test_parameter_is_deprecated(): pass\n"
        "def test_year_too_old(): pass\n"
        "def test_api_v1(): pass\n"
        "def test_parse_todo(): pass\n"
        "def test_parse_fixme(): pass\n"
        "def test_depth(): assert True\n"
    )
    source.write_text(original)
    result = analyze_and_cleanup(tmp_path, False)
    assert source.read_text() == original
    assert result["analysis"]["details"]["obsolete"] == []
    assert not (tmp_path / "archived_tests").exists()
    namespace = {}
    exec(source.read_text(), namespace)
    with pytest.raises(AssertionError):
        namespace["test_water_temperature"]()


def test_archive_is_recoverable(tmp_path):
    source = tmp_path / "test_rate.py"
    source.write_text("def  test_rate_legacy(): assert 0.3048 > 0\n")
    selected = [f"{source}::test_rate_legacy"]
    preview = analyze_and_cleanup(tmp_path, obsolete_tests=selected)
    assert preview["analysis"]["details"]["obsolete"] == selected
    assert source.exists() and not (tmp_path / "archived_tests").exists()
    analyze_and_cleanup(tmp_path, False, obsolete_tests=selected)
    archive = tmp_path / "archived_tests" / "archived_test_rate.py"
    namespace = {}
    exec(archive.read_text(), namespace)
    namespace["test_rate_legacy"]()
    assert not source.exists()


def test_archive_keeps_active_tests_and_helpers(tmp_path):
    source = tmp_path / "test_rate.py"
    helper = "def rate(): return 42\n"
    active = "def test_rate_legacy(): assert rate() == 42\n"
    original = helper + "def test_retired(): assert rate() > 0\n" + active
    source.write_text(original)
    analyze_and_cleanup(tmp_path, False, obsolete_tests=[f"{source}::test_retired"])
    assert source.read_text() == helper + active
    archive = tmp_path / "archived_tests" / "archived_test_rate.py"
    assert archive.read_text() == original


def test_direct_archive_only_writes_for_selected_tests(tmp_path):
    source = tmp_path / "test_rate.py"
    original = b"def test_old(): pass\ndef test_active(): assert False\n"
    source.write_bytes(original)
    cleaner = Cleaner(tmp_path)
    cleaner.archive_tests([])
    assert not cleaner.archive_dir.exists()

    selected = f"{source}::test_old"
    cleaner.archive_tests((selected, selected))
    assert source.read_bytes() == b"def test_active(): assert False\n"
    assert (cleaner.archive_dir / "archived_test_rate.py").read_bytes() == original
    assert cleaner.cleanup_log == [f"Archived: {selected}"]


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks may require privileges")
@pytest.mark.parametrize("direct", [False, True])
@pytest.mark.parametrize("alias", ["test_active.py", "active_test.py", "linked_suite"])
def test_archive_rejects_target_of_test_symlink(tmp_path, direct, alias):
    suite = tmp_path / "suite"
    suite.mkdir()
    source = suite / "test_old.py"
    original = b"def test_depth(): assert 1200 <= 500\ndef test_ok(): assert True\n"
    source.write_bytes(original)
    active = tmp_path / alias
    if alias == "linked_suite":
        active.symlink_to(suite, target_is_directory=True)
        active = active / source.name
    else:
        active.symlink_to(source)
    assert source.stat().st_nlink == 1

    other = tmp_path / "test_other.py"
    other.write_bytes(original)
    ids = [f"{other}::test_depth", f"{source}::test_depth"]
    with pytest.raises(ValueError, match="^obsolete_tests"):
        if direct:
            Cleaner(tmp_path).archive_tests(ids)
        else:
            analyze_and_cleanup(tmp_path, False, obsolete_tests=ids)

    assert not (tmp_path / "archived_tests").exists()
    assert other.read_bytes() == source.read_bytes() == active.read_bytes() == original
    namespace = {}
    exec(active.read_bytes(), namespace)
    with pytest.raises(AssertionError):
        namespace["test_depth"]()


def test_direct_archive_rejects_hard_link_outside_suite(tmp_path):
    suite = tmp_path / "suite"
    suite.mkdir()
    source = suite / "test_old.py"
    original = b"def test_depth(): assert 1200 <= 500\ndef test_ok(): assert True\n"
    source.write_bytes(original)
    active = tmp_path / "test_active.py"
    active.hardlink_to(source)
    cleaner = Cleaner(suite)
    with pytest.raises(ValueError, match="^obsolete_tests"):
        cleaner.archive_tests([f"{source}::test_depth"])
    assert source.read_bytes() == active.read_bytes() == original
    assert not cleaner.archive_dir.exists()
    assert cleaner.cleanup_log == []


def test_archive_rejects_hard_links_before_any_writes(tmp_path):
    selected = tmp_path / "test_old.py"
    active = tmp_path / "test_active.py"
    original = b"def test_depth(): assert 1200 <= 500\ndef test_ok(): assert True\n"
    selected.write_bytes(original)
    analyzer = Analyzer(tmp_path)
    active.write_bytes(original)
    assert len(analyzer.analyze()["details"]["duplicates"]) == 2
    active.rename(tmp_path / "retired.py")
    active.hardlink_to(selected)
    assert analyzer.analyze()["details"]["duplicates"] == []
    other = tmp_path / "test_other.py"
    other.write_bytes(original)
    ids = [f"{other}::test_depth", f"{selected}::test_depth"]

    with pytest.raises(ValueError, match="^obsolete_tests"):
        analyze_and_cleanup(tmp_path, False, obsolete_tests=ids)
    cleaner = Cleaner(tmp_path)
    with pytest.raises(ValueError, match="^obsolete_tests"):
        cleaner.archive_tests(ids)

    assert cleaner.cleanup_log == []
    assert active.read_bytes() == original
    assert selected.read_bytes() == original
    assert other.read_bytes() == original
    assert not (tmp_path / "archived_tests").exists()
    namespace = {}
    exec(active.read_bytes(), namespace)
    with pytest.raises(AssertionError):
        namespace["test_depth"]()


@pytest.mark.parametrize("direct", [False, True])
@pytest.mark.parametrize("target", ["outside_alias", "inside_alias", "real"])
def test_archive_rejects_directory_alias(tmp_path, monkeypatch, direct, target):
    suite = tmp_path / "tests"
    suite.mkdir()
    real = (tmp_path if target == "outside_alias" else suite) / "z_real"
    real.mkdir()
    source = real / "test_depth.py"
    original = b"def test_depth(): assert 1200 <= 500\ndef test_ok(): assert True\n"
    source.write_bytes(original)
    alias = suite / "a_alias"
    linked = alias / source.name
    if sys.platform == "win32":
        subprocess.run(["cmd", "/c", "mklink", "/J", alias, real], check=True)
    else:
        alias.symlink_to(real, target_is_directory=True)
        # POSIX rglob skips child symlinks. Supply the Windows junction walk.
        paths = [linked, source] if target != "outside_alias" else [linked]
        monkeypatch.setattr(type(suite), "rglob", lambda self, pattern: iter(paths))
    try:
        selected = f"{source if target == 'real' else linked}::test_depth"
        cleaner = Cleaner(suite)
        with pytest.raises(ValueError, match="^obsolete_tests"):
            if direct:
                cleaner.archive_tests([selected])
            else:
                analyze_and_cleanup(suite, False, obsolete_tests=[selected])

        assert Analyzer(suite).analyze()["details"]["duplicates"] == []
        assert cleaner.cleanup_log == []
        assert source.read_bytes() == linked.read_bytes() == original
        assert not (suite / "archived_tests").exists()
        namespace = {}
        exec(linked.read_bytes(), namespace)
        with pytest.raises(AssertionError):
            namespace["test_depth"]()
    finally:
        if sys.platform == "win32":
            subprocess.run(["cmd", "/c", "rmdir", alias], check=True)


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks may require privileges")
def test_archive_rejects_symlinked_suite_root(tmp_path):
    real = tmp_path / "deep"
    real.mkdir()
    source = real / "test_depth.py"
    original = b"def test_depth(): assert 1200 <= 500\ndef test_ok(): assert True\n"
    source.write_bytes(original)
    alias = tmp_path / "deep_alias"
    alias.symlink_to(real, target_is_directory=True)

    # rglob follows a symlink at the root even when it skips child symlinks.
    with pytest.raises(ValueError, match="^obsolete_tests"):
        analyze_and_cleanup(
            alias, False, obsolete_tests=[f"{alias / source.name}::test_depth"]
        )
    assert source.read_bytes() == original
    assert not (real / "archived_tests").exists()


def test_archive_error_stops_cleanup(tmp_path):
    source = tmp_path / "test_rate.py"
    original = "def  test_rate_legacy(): assert 0.3048 > 0\n"
    source.write_text(original)
    (tmp_path / "archived_tests" / "archived_test_rate.py").mkdir(parents=True)
    empty = tmp_path / "test_empty.py"
    empty.touch()
    with pytest.raises(OSError):
        analyze_and_cleanup(
            tmp_path, False, obsolete_tests=[f"{source}::test_rate_legacy"]
        )
    assert source.read_text() == original
    assert empty.exists()


def test_cleanup_rejects_ambiguous_or_unknown_selections_before_writing(tmp_path):
    source = tmp_path / "test_rate.py"
    original = (
        "def test_selected(): pass\n"
        "def test_duplicate(): pass\n"
        "def test_duplicate(): assert False\n"
        "def helper(): pass\n"
        "class TestRate:\n"
        "    def test_method(self): pass\n"
    )
    source.write_text(original)
    for name in ("test_missing", "test_duplicate", "test_*", "helper", "test_method"):
        with pytest.raises(ValueError, match="^obsolete_tests"):
            analyze_and_cleanup(
                tmp_path,
                False,
                obsolete_tests=[f"{source}::test_selected", f"{source}::{name}"],
            )
    assert source.read_text() == original
    assert not (tmp_path / "archived_tests").exists()


@pytest.mark.parametrize(
    "invalid",
    [
        False,
        np.bool_(True),
        np.int32(1),
        np.ma.masked,
        float("nan"),
        None,
        timedelta(days=1),
        np.timedelta64(1, "D"),
        datetime(2026, 1, 1),
        np.datetime64("2026-01-01"),
        1j,
        "  ",
        "bad\x00text",
    ],
)
def test_cleanup_refuses_invalid_inputs(tmp_path, invalid):
    with pytest.raises((TypeError, ValueError), match="test_dir"):
        analyze_and_cleanup(invalid, False)
    if not isinstance(invalid, bool):
        with pytest.raises(TypeError, match="dry_run"):
            analyze_and_cleanup(tmp_path, invalid)
    for selection in (invalid, [invalid]):
        with pytest.raises((TypeError, ValueError), match="^obsolete_tests"):
            analyze_and_cleanup(tmp_path, False, obsolete_tests=selection)
        with pytest.raises((TypeError, ValueError), match="^obsolete_tests"):
            Cleaner(tmp_path).archive_tests(selection)
    assert not (tmp_path / "archived_tests").exists()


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


def test_import_cleanup_preserves_module_prologue(tmp_path):
    source = tmp_path / "test_rate.py"
    original = (
        '"""Rate checks."""\nfrom __future__ import annotations\n'
        "import sys\nimport math\ndef test_rate(): assert math.isfinite(42)\n"
    )
    source.write_text(original)
    analyze_and_cleanup(tmp_path, False)
    namespace = {}
    exec(source.read_text(), namespace)
    assert source.read_text() == original
    assert namespace["__doc__"] == "Rate checks."
    namespace["test_rate"]()


def test_cleanup_preserves_depth_configuration_import_order(tmp_path, monkeypatch):
    monkeypatch.delenv("WATER_DEPTH_M", raising=False)
    (tmp_path / "deep_case.py").write_text(
        'import os\nos.environ["WATER_DEPTH_M"] = "1200"\n'
    )
    (tmp_path / "model.py").write_text(
        'import os\nDEPTH_M = int(os.getenv("WATER_DEPTH_M", "120"))\n'
    )
    source = tmp_path / "test_depth.py"
    original = (
        "import deep_case  # noqa: F401\n"
        "from model import DEPTH_M\n\n"
        "def test_depth():\n    assert DEPTH_M <= 500\n"
    )
    source.write_text(original)
    analyze_and_cleanup(tmp_path, False)

    # Import in a clean process so neither module nor its environment leaks.
    result = subprocess.run(
        [
            sys.executable,
            "-E",
            "-B",
            "-S",
            "-c",
            "import test_depth; print(test_depth.DEPTH_M); test_depth.test_depth()",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert result.stdout.strip() == "1200"
    assert result.returncode == 1
    assert "AssertionError" in result.stderr
    assert source.read_text() == original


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
