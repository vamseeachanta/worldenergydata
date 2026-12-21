"""Tests for curated CSV loading and Pydantic validation."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from worldenergydata.subsea.models.mooring import (
    MooringComponentSpec,
    load_mooring_components,
)
from worldenergydata.subsea.models.rigid_jumper import (
    RigidJumperSpec,
    load_rigid_jumpers,
)

DATA_DIR = (
    Path(__file__).resolve().parents[3] / "data" / "modules" / "subsea" / "curated"
)
CURATED_JUMPER_CSV = DATA_DIR / "rigid_jumper_specs.csv"
CURATED_MOORING_CSV = DATA_DIR / "mooring_components.csv"

# Test values only, not catalog data. The curated jumper table is header-only
# (#2343: no public source), and the curated mooring table holds chain only, so
# the loaders are also exercised on these. Jumper yield pressure:
# 2 x 52,000 x 0.5 / 6.625 = 7,849 psi, above the 5,000 psi rating.
JUMPER_TEST_ROWS = (
    "TEST-RJ-1,TestCo,6.625,0.5,20.0,X-52,5000,2.0,flanged,test fixture,not real\n"
)
MOORING_TEST_ROWS = (
    "COMPONENT_ID,COMPONENT_TYPE,MANUFACTURER,SIZE_MM,MBL_KN,WEIGHT_KG_PER_M,"
    "MATERIAL,GRADE,DATA_SOURCE,NOTES\n"
    "TEST-MC-1,chain,TestCo,84,1000,100.0,steel,R3,test fixture,not real\n"
    "TEST-MC-2,wire_rope,TestCo,76,1000,25.0,steel,,test fixture,not real\n"
)


@pytest.fixture
def RIGID_JUMPER_CSV(tmp_path):
    path = tmp_path / "rigid_jumper_specs.csv"
    path.write_text(
        CURATED_JUMPER_CSV.read_text(encoding="utf-8") + JUMPER_TEST_ROWS,
        encoding="utf-8",
    )
    return path


@pytest.fixture
def MOORING_CSV(tmp_path):
    path = tmp_path / "mooring_components.csv"
    path.write_text(MOORING_TEST_ROWS, encoding="utf-8")
    return path


def test_curated_tables_load_after_2343():
    assert load_rigid_jumpers(CURATED_JUMPER_CSV) == []
    chains = {c.component_id: c for c in load_mooring_components(CURATED_MOORING_CSV)}
    assert len(chains) == 360
    studless = chains["MC-CH-R4-SL-84"]
    assert (studless.mbl_kn, studless.proof_load_kn) == (7208, 5051)
    assert studless.link_type == "studless"
    assert studless.manufacturer is None and studless.weight_kg_per_m is None
    assert chains["MC-CH-R4-ST-84"].weight_kg_per_m == 154.5


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"link_type": "stud"}, "link_type must be one of"),
        ({"proof_load_kn": 0}, "positive and finite"),
        ({"proof_load_kn": float("nan")}, "positive and finite"),
        ({"proof_load_kn": 1000}, "below the break load"),
    ],
)
def test_chain_fields_reject_impossible_values(changes, message):
    base = {
        "component_id": "TEST",
        "component_type": "chain",
        "size_mm": 84,
        "mbl_kn": 1000,
        "data_source": "test",
    }
    assert MooringComponentSpec(**base, proof_load_kn=999).proof_load_kn == 999
    with pytest.raises(ValidationError, match=message):
        MooringComponentSpec(**base, **changes)


class TestRigidJumperLoading:
    """Tests for rigid jumper CSV loading and validation."""

    def test_load_rigid_jumpers_returns_list(self, RIGID_JUMPER_CSV):
        result = load_rigid_jumpers(RIGID_JUMPER_CSV)
        assert isinstance(result, list)
        assert len(result) >= 1

    def test_all_entries_are_rigid_jumper_spec(self, RIGID_JUMPER_CSV):
        result = load_rigid_jumpers(RIGID_JUMPER_CSV)
        for entry in result:
            assert isinstance(entry, RigidJumperSpec)

    def test_rigid_jumper_required_fields_present(self, RIGID_JUMPER_CSV):
        result = load_rigid_jumpers(RIGID_JUMPER_CSV)
        for entry in result:
            assert entry.component_id
            assert entry.manufacturer
            assert entry.od_in > 0
            assert entry.data_source

    def test_negative_od_raises_validation_error(self):
        with pytest.raises(ValidationError, match="OD must be positive"):
            RigidJumperSpec(
                component_id="BAD-1",
                manufacturer="Test",
                od_in=-1.0,
                wall_thickness_in=0.5,
                length_ft=20.0,
                material_grade="X-52",
                pressure_rating_psi=5000,
                data_source="test",
            )

    def test_zero_od_raises_validation_error(self):
        with pytest.raises(ValidationError, match="OD must be positive"):
            RigidJumperSpec(
                component_id="BAD-2",
                manufacturer="Test",
                od_in=0.0,
                wall_thickness_in=0.5,
                length_ft=20.0,
                material_grade="X-52",
                pressure_rating_psi=5000,
                data_source="test",
            )


class TestMooringLoading:
    """Tests for mooring component CSV loading and validation."""

    def test_load_mooring_components_returns_list(self, MOORING_CSV):
        result = load_mooring_components(MOORING_CSV)
        assert isinstance(result, list)
        assert len(result) >= 1

    def test_all_entries_are_mooring_spec(self, MOORING_CSV):
        result = load_mooring_components(MOORING_CSV)
        for entry in result:
            assert isinstance(entry, MooringComponentSpec)

    def test_mooring_required_fields_present(self, MOORING_CSV):
        result = load_mooring_components(MOORING_CSV)
        for entry in result:
            assert entry.component_id
            assert entry.component_type
            assert entry.manufacturer
            assert entry.mbl_kn > 0
            assert entry.data_source

    def test_invalid_component_type_raises_validation_error(self):
        with pytest.raises(ValidationError, match="component_type must be one of"):
            MooringComponentSpec(
                component_id="BAD-1",
                component_type="invalid_type",
                manufacturer="Test",
                size_mm=84.0,
                mbl_kn=5000,
                data_source="test",
            )

    def test_all_csv_rows_load_without_error(self, RIGID_JUMPER_CSV, MOORING_CSV):
        """Full coverage: every row in both CSVs validates successfully."""
        jumpers = load_rigid_jumpers(RIGID_JUMPER_CSV)
        moorings = load_mooring_components(MOORING_CSV)
        assert len(jumpers) > 0
        assert len(moorings) > 0
