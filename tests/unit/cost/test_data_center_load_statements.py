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


def test_basis_evidence_after_the_draft(campuses):
    # Each value is the announced quantity, including floors and ceilings.
    # Generation includes private power systems with several energy sources.
    changes = {
        "IT": {
            "google_visakhapatnam_ai_hub": "1000",
            "tecfusions_keystone_connect_pa": "3000",
            "firmus_dayone_batam": "360",
        },
        "facility": {
            "brookfield_strangnas_sweden": "750",
            "meta_sturgeon": "1000",
            "sk_aws_ulsan": "100",
            "prometheus_evanston_wy": "1250",
        },
        "generation": {
            "crusoe_tallgrass_cheyenne": "1800",
            "fermi_project_matador": "17000",
            "homer_city_energy_campus": "4400",
            "gw_ranch_pecos": "7650",
            "wonder_valley_alberta": "7500",
            "wonder_valley_utah": "7500",
            "joule_millard_ut": "4000",
            "cloudburst_san_marcos_tx": "1200",
            "nexus_hubbard_tx": "612.93",
        },
    }
    evidence = [
        s
        for s in _read("megaprojects_data_center_campuses_sources.csv")
        if s["ACCESS_RESULT"] == "opened"
        and s["ACCESSED_DATE"] == "2026-12-20"
        and s["QUOTE"]
        and s["URL"].startswith("https://")
    ]
    for basis, sites in changes.items():
        for site, mw in sites.items():
            row = campuses[site]
            assert (row["CAPACITY_BASIS"], row["PLANNED_CAPACITY_MW"]) == (basis, mw)
            assert row["IT_MW"] == (mw if basis == "IT" else "")
            assert any(
                s["CAMPUS_ID"] == site and "CAPACITY_BASIS" in s["SUPPORTS"].split(";")
                for s in evidence
            ), site

    # Kenilworth was reviewed in the draft. Keep its original evidence date.
    unresolved = {
        site
        for site, row in campuses.items()
        if row["CAPACITY_BASIS"] == "unspecified" and site != "coreweave_kenilworth_nj"
    }
    assert len(unresolved) == 25  # 38 less 15 classified, plus Jamnagar and Olkaria
    for site in unresolved:
        assert "not established" in campuses[site]["NOTES"]
        assert any(
            s["CAMPUS_ID"] == site and "PLANNED_CAPACITY_MW" in s["SUPPORTS"].split(";")
            for s in evidence
        ), site


def test_every_stated_site_capacity_has_an_opened_source_for_its_scope(campuses):
    quoted = set()
    checked_dec_20 = set()
    for s in _read("megaprojects_data_center_campuses_sources.csv"):
        if s["ACCESS_RESULT"] == "opened" and s["QUOTE"] and s["ACCESSED_DATE"]:
            fields = s["SUPPORTS"].split(";")
            quoted.update((s["CAMPUS_ID"], field) for field in fields)
            if s["ACCESSED_DATE"] == "2026-12-20" and "PLANNED_CAPACITY_MW" in fields:
                checked_dec_20.add(s["CAMPUS_ID"])
    sites = {
        site: row["CAPACITY_BASIS"]
        for site, row in campuses.items()
        if row["RECORD_TYPE"] == "campus" and row["PLANNED_CAPACITY_MW"]
    }
    assert len(sites) == 85  # 82 plus Jamnagar, Olkaria and Hubbard
    assert len(checked_dec_20.intersection(sites)) == 75  # Ten sites in the draft
    for site, basis in sites.items():
        assert (site, "PLANNED_CAPACITY_MW") in quoted
        if basis != "unspecified":
            assert (site, "CAPACITY_BASIS") in quoted
