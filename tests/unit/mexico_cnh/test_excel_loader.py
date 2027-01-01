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


# Unreadable numbers must raise, not turn into NaN that every total skips (#2511).
@pytest.mark.parametrize("bad", ["1,234", "unknown", "12.5 bbl", "inf", "-"])
def test_production_report_refuses_unreadable_volume(workbook, bad):
    path = workbook({"Producción Petróleo": [100.0, bad, 7.0]})
    with pytest.raises(ValueError, match="oil_production has 1 unreadable"):
        CNHExcelLoader().parse_production_report(path)


def test_production_report_keeps_blank_volume_missing(workbook):
    path = workbook({"Producción Gas": [1.5, None, 2], "Pozo": ["A", "B", "C"]})
    df = CNHExcelLoader().parse_production_report(path)
    assert df["gas_production"].iloc[[0, 2]].tolist() == [1.5, 2.0]
    assert pd.isna(df["gas_production"].iloc[1])
    assert len(df) == 3


def test_production_report_fully_blank_column_stays_float(workbook):
    path = workbook({"Producción Agua": [None, None], "Pozo": ["A", "B"]})
    df = CNHExcelLoader().parse_production_report(path)
    assert df["water_production"].dtype == "float64"
    assert df["water_production"].isna().all()


@pytest.mark.parametrize(
    "column,mapped", [("Latitud", "latitude"), ("Profundidad Total", "total_depth")]
)
def test_well_report_refuses_unreadable_coordinate_or_depth(workbook, column, mapped):
    path = workbook({"Pozo": ["A", "B"], column: ["19.5", "3 000 m"]})
    with pytest.raises(ValueError, match=f"{mapped} has 1 unreadable"):
        CNHExcelLoader().parse_well_report(path)


def test_well_report_reads_numpy_int32_depth(workbook):
    path = workbook({"Pozo": ["A"], "Profundidad": pd.array([3000], dtype="int32")})
    df = CNHExcelLoader().parse_well_report(path)
    assert df["depth"].tolist() == [3000.0]
