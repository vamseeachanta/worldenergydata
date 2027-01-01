"""Offline checks against the public BSEE samples in reservoirs.yml."""

from pathlib import Path

import pytest
import yaml

from worldenergydata.common.fields_registry import load_fields
from worldenergydata.field_development import FieldConcept, FluidType
from worldenergydata.lower_tertiary.reservoir_concepts import load_reservoir_concepts

SNAPSHOT = (
    Path(__file__).resolve().parents[3]
    / "config/analysis/lower_tertiary/reservoirs.yml"
)


@pytest.fixture(scope="module")
def projects():
    return load_reservoir_concepts()


def test_every_registered_project_has_traceable_samples(projects):
    assert set(projects) == set(load_fields().all_ids())
    for samples in projects.values():
        for code, concept in samples.items():
            assert isinstance(concept, FieldConcept)
            assert concept.fluid_type is FluidType.OIL
            assert concept.hpht is None
            assert concept.water_depth_m is None
            assert code in concept.data_source
            assert "2026-12-26" in concept.data_source
            assert (
                FieldConcept.model_validate_json(concept.model_dump_json()) == concept
            )


def test_source_archives_and_coverage(projects):
    data = yaml.safe_load(SNAPSHOT.read_text())
    assert data["licence"] and data["terms"].startswith("https://")
    for source in data["sources"].values():
        assert source["url"].startswith("https://www.data.bsee.gov/")
        assert source["definitions"].startswith("https://")
        assert len(bytes.fromhex(source["sha256"])) == 32
    samples = [c for fields in projects.values() for c in fields.values()]
    assert len(samples) == 13
    assert sum(c.api_gravity is not None for c in samples) == 10
    assert sum(c.reservoir_temperature_f is not None for c in samples) == 10
    assert sum(c.reservoir_depth_tvd_m is not None for c in samples) == 2
    assert sum(c.reservoir_pressure_psi is not None for c in samples) == 2


def test_big_foot_a004_is_a_dated_in_interval_survey(projects):
    c = projects["big_foot"]["WR029"]
    # BOEM-0140 items 18 and 19, API 608124006001, 9 Aug 2022.
    assert c.reservoir_depth_tvd_m == pytest.approx((21877 - 226) * 0.3048)
    assert c.reservoir_pressure_psi == 8189  # wellhead shut-in was 587
    assert c.reservoir_temperature_f == 185
    assert c.api_gravity == 26  # Atlas M6
    assert (c.geological_era, c.play_group) == ("Oligocene", "Lower Tertiary")
    assert "608124006001" in c.data_source
    assert "2022-08-09" in c.data_source
    assert "419991" in c.data_source


def test_component_fields_are_never_blended(projects):
    pair = projects["jack_st_malo"]
    assert set(pair) == {"WR678", "WR759"}
    assert pair["WR678"].api_gravity == 30
    assert pair["WR759"].api_gravity == 23
    assert pair["WR678"].reservoir_temperature_f == 255
    assert pair["WR759"].reservoir_temperature_f == 228
    assert pair["WR678"].name != pair["WR759"].name
    cascade = projects["cascade_chinook"]["WR206"]
    assert cascade.geological_era == "Eocene"  # first well wins a tied vote
    assert cascade.reservoir_depth_tvd_m == pytest.approx((25408 - 82) * 0.3048)
    assert cascade.reservoir_pressure_psi == 15394
    assert cascade.reservoir_temperature_f == 247
    assert projects["cascade_chinook"]["WR469"].reservoir_pressure_psi is None


def test_unreferenced_atlas_and_equipment_values_do_not_fill_measurements(projects):
    c = projects["anchor"]["GC807"]
    assert c.reservoir_pressure_psi is None
    assert c.reservoir_depth_tvd_m is None
    assert c.reservoir_temperature_f == 247
    assert c.api_gravity == 23
    assert c.geological_era == "Eocene"
    assert "unknown" in c.data_source


def test_oil_interval_alone_supplies_no_numeric_measurements(projects):
    c = projects["tiber"]["KC102"]
    assert c.reservoir_depth_tvd_m is None
    assert c.reservoir_pressure_psi is None
    assert c.reservoir_temperature_f is None
    assert c.api_gravity is None
    assert "EOR" in c.data_source


def test_missing_paleo_wells_leave_context_unknown(tmp_path):
    data = yaml.safe_load(SNAPSHOT.read_text())
    data["samples"][0]["paleo_well_eras"] = {}
    path = tmp_path / "samples.yml"
    path.write_text(yaml.safe_dump(data))
    c = load_reservoir_concepts(path)["big_foot"]["WR029"]
    assert c.geological_era is None
    assert c.play_group is None
    assert c.reservoir_pressure_psi == 8189


@pytest.mark.parametrize(
    "change",
    [
        {"lease": "G00000"},
        {"component": "St. Malo"},
        {"field_code": "WR678"},
        {"paleo_well_eras": {"608124002000": "unclassified"}},
        {"survey": {"BHTST_TVD": 0}},
        {"survey": {"BHTST_TVD": 21943}},
        {"survey": {"RKB_ELEVATION": None}},
        {"survey": {"BHTST_TEMP": 999}},
        {"survey": {"BHTST_SI_PRSS": 587}},
    ],
)
def test_bad_identity_or_survey_fails_closed(change, tmp_path):
    data = yaml.safe_load(SNAPSHOT.read_text())
    row = data["samples"][0]
    if "survey" in change:
        row["survey"].update(change["survey"])
    else:
        row.update(change)
    path = tmp_path / "samples.yml"
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError):
        load_reservoir_concepts(path)
