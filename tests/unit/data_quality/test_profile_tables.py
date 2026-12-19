"""The table profiler counts what it says it counts."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts/validation/profile_tables.py"


@pytest.fixture(scope="module")
def profiler():
    spec = importlib.util.spec_from_file_location("profile_tables", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_counts_blanks_repeats_and_outliers(profiler, tmp_path):
    path = tmp_path / "t.csv"
    rows = ["1,a,", "2,b,", "3,c,", "4,d,", "4,d,", "900,e,"]
    path.write_text("n,name,empty\n" + "\n".join(rows) + "\n", encoding="utf-8")
    result = profiler.profile(path)
    assert (result["rows"], result["columns"]) == (6, 3)
    assert result["blank_pct"] == 33.3
    assert result["empty_columns"] == 1
    assert result["repeated_rows"] == 1
    assert result["outlier_cells"] == 1
    assert result["problem"] == ""


def test_reports_lfs_pointers_and_unreadable_files(profiler, tmp_path):
    pointer = tmp_path / "p.csv"
    pointer.write_text(
        "version https://git-lfs.github.com/spec/v1\noid sha256:0\n", encoding="utf-8"
    )
    assert "LFS" in profiler.profile(pointer)["problem"]
    broken = tmp_path / "b.csv"
    broken.write_text("a,b\n1,2\n1,2,3\n", encoding="utf-8")
    assert "ParserError" in profiler.profile(broken)["problem"]


def test_header_only_table_is_not_a_problem(profiler, tmp_path):
    path = tmp_path / "h.csv"
    path.write_text("a,b\n", encoding="utf-8")
    result = profiler.profile(path)
    assert (result["rows"], result["problem"]) == (0, "")
