from runpy import run_path

import pytest

from worldenergydata.testing.cleanup.consolidate_tests import (
    TestConsolidator as Consolidator,
)


@pytest.mark.parametrize(
    "excel_type",
    [
        "field_economics",
        "npv_accuracy",
        "field_comparison",
        "excel_aligned_npv",
    ],
)
def test_generated_excel_rejects_unprocessed_input(excel_type, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Consolidator(tmp_path).write_consolidated_tests(tmp_path)
    check = run_path(str(tmp_path / "test_consolidated_excel.py"))[
        "test_excel_data_extraction"
    ]
    with pytest.raises(pytest.fail.Exception, match="Missing"):
        check(excel_type)

    reports = tmp_path / "data" / "reports"
    reports.mkdir(parents=True)
    (reports / f"{excel_type}.xlsx").touch()
    with pytest.raises(pytest.fail.Exception, match="not implemented"):
        check(excel_type)
