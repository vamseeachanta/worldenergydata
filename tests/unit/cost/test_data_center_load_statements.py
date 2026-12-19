"""Capacity basis of the campuses: quoted statements and the rows they support."""

import csv
from datetime import date

import pytest

from worldenergydata.cost import megaprojects as mp


def _read(name):
    path = mp.curated_dir() / name
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


@pytest.fixture(scope="module")
def campuses():
    return {r["CAMPUS_ID"]: r for r in _read("megaprojects_data_center_campuses.csv")}


@pytest.fixture(scope="module")
def statements():
    return _read("data_center_load_statements.csv")


def test_statement_table_shape(statements, campuses):
    assert list(statements[0]) == [
        "CAMPUS_ID",
        "BASIS",
        "MW",
        "SCOPE",
        "COVERS",
        "QUOTE",
        "URL",
        "PUBLISHER",
        "PUBLISHED_DATE",
        "ACCESSED_DATE",
        "NOTE",
    ]
    assert len(statements) == 10
    for s in statements:
        assert s["CAMPUS_ID"] in campuses
        assert s["BASIS"] in {"IT", "facility", "compute"}
        assert s["COVERS"] in {"part", "whole", "withdrawn"}
        assert s["URL"].startswith("https://") and s["PUBLISHER"] and s["QUOTE"]
        assert float(s["MW"]) > 0 and s["NOTE"]
        date.fromisoformat(s["ACCESSED_DATE"])


def test_statement_never_sets_the_it_load_of_a_campus(statements, campuses):
    for s in statements:
        row = campuses[s["CAMPUS_ID"]]
        if s["BASIS"] == "IT":
            assert row["IT_MW"] == "", s["CAMPUS_ID"]


@pytest.mark.parametrize(
    "campus, mw, basis",
    [
        ("vantage_nv1", "224", "IT"),
        ("nextdc_s7_openai_sydney", "550", "IT"),
        ("tract_buckeye_az", "1800", "facility"),
        ("aws_northern_indiana_15bn", "2400", "facility"),
        ("nebius_independence_mo", "1200", "facility"),
        ("nebius_schuylkill_pa", "1200", "facility"),
        ("project_sail_coweta_ga", "900", "facility"),
        ("softbank_tomakomai", "300", "facility"),
        ("stargate_norway_narvik", "230", "facility"),
        ("nscale_loughton", "90", "facility"),
        ("coreweave_kenilworth_nj", "40", "unspecified"),
    ],
)
def test_changed_rows_have_a_quoted_source(campuses, campus, mw, basis):
    row = campuses[campus]
    assert (row["PLANNED_CAPACITY_MW"], row["CAPACITY_BASIS"]) == (mw, basis)
    assert row["IT_MW"] == (mw if basis == "IT" else "")
    needed = "PLANNED_CAPACITY_MW" if basis == "unspecified" else "CAPACITY_BASIS"
    assert any(
        s["CAMPUS_ID"] == campus and needed in s["SUPPORTS"].split(";") and s["QUOTE"]
        for s in _read("megaprojects_data_center_campuses_sources.csv")
    )


def test_kenilworth_cost_per_mw_by_hand(campuses):
    # USD 1,760 million for the building with a planned 40 MW load: 1760 / 40 = 44.
    assert campuses["coreweave_kenilworth_nj"]["COST_PER_MW_MM"] == "44.00"
