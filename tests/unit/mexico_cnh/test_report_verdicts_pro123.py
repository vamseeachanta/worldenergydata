"""PRO-123: the Mexico production PASS states how many volumes are blank."""

from openpyxl import load_workbook

from worldenergydata.mexico_cnh.bulk import load_production_workbook
from worldenergydata.mexico_cnh.chain import run_chain

from .test_bulk_production import workbook


def test_production_pass_reason_counts_blank_volumes(tmp_path):
    from datetime import datetime

    path = workbook(tmp_path / "blank.xlsx")
    book = load_workbook(path)
    book["Aceite y condensado"].append(
        [datetime(2024, 3, 1), "Basin", "Terrestre", "EXAMPLE", "OP", 1, None, 0]
    )
    book["Gas Natural"].append(
        [datetime(2024, 3, 1), "Basin", "Terrestre", "EXAMPLE", "OP", 2, None]
    )
    book.save(path)
    book.close()
    result = run_chain(load_production_workbook(path))
    assert result.checks["production"] == "PASS"
    # Main: "missing values are retained." with no count of blank volumes.
    assert "2 field-month records; blank volumes not established: 1 oil" in result.html


def test_production_reason_without_blanks(tmp_path):
    result = run_chain(load_production_workbook(workbook(tmp_path / "s.xlsx")))
    assert "1 field-month records; no blank oil or gas volumes" in result.html
