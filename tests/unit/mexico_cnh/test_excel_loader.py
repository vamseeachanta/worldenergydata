"""Header mapping contract of the Excel loader (#1282), on synthetic workbooks."""

import pandas as pd
import pytest

from worldenergydata.mexico_cnh.data.loaders.excel_loader import CNHExcelLoader


@pytest.fixture
def workbook(tmp_path):
    def write(columns):
        path = tmp_path / "report.xlsx"
        pd.DataFrame(columns).to_excel(path, index=False)
        return path

    return write


@pytest.mark.parametrize(
    "header",
    [
        "Producción Petróleo",
        "PRODUCCIÓN  PETRÓLEO ",
        # The same word with a combining accent, as some exports store it.
        "Produccio\u0301n Petro\u0301leo",
        "produccion_petroleo",
        "Producción-Petróleo",
    ],
)
def test_accented_header_is_mapped_and_numeric(workbook, header):
    path = workbook({header: ["12.5", "7"], "Año": [2024, 2024]})
    df = CNHExcelLoader().parse_production_report(path)
    assert list(df.columns) == ["oil_production", "year"]
    assert df["oil_production"].tolist() == [12.5, 7.0]


def test_well_report_maps_accented_headers(workbook):
    path = workbook(
        {"Número Pozo": ["17"], "Formación": ["Synthetic"], "Profundidad": ["3000"]}
    )
    df = CNHExcelLoader().parse_well_report(path)
    assert list(df.columns) == ["well_number", "formation", "depth"]
    assert df["depth"].tolist() == [3000]


@pytest.mark.parametrize("parser", ["parse_production_report", "parse_well_report"])
def test_unrecognised_report_raises_and_names_the_headers(workbook, parser):
    path = workbook({"Volumen Total": ["1"], "Fecha": ["2024-01-01"]})
    with pytest.raises(ValueError, match="volumen_total"):
        getattr(CNHExcelLoader(), parser)(path)
