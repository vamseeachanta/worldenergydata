"""Calibration mechanics use synthetic inputs; the private benchmark is unavailable."""

from dataclasses import replace

import numpy as np
import pytest

from worldenergydata.field_development import (
    ConceptType,
    FieldConcept,
    backtest_fields,
    compare_enrichment,
    concept_recall,
    recommend,
)
from worldenergydata.private_data import PrivateDataMissing


@pytest.mark.parametrize("enrich", [False, True])
def test_default_private_benchmark_is_unavailable(enrich, missing_private_data):
    with pytest.raises(PrivateDataMissing):
        backtest_fields(enrich=enrich)


def test_comparison_requires_available_benchmark(missing_private_data):
    with pytest.raises(PrivateDataMissing):
        compare_enrichment()


def test_shallow_synthetic_sample_backtests_to_fixed_jacket():
    sample = [
        FieldConcept(
            name=f"Synthetic shelf {i}",
            water_depth_m=d,
            concept_type=ConceptType.FIXED_JACKET,
        )
        for i, d in enumerate([60, 90, 120, 200, 250])
    ]
    report = backtest_fields(sample, k=1)
    assert report.n == 5
    assert report.top1_acc >= 0.8
    assert sum(report.confusion.values()) == report.n
    assert concept_recall(report)["fixed_jacket"][1] == 5


def test_unknown_truth_or_depth_is_not_scored():
    fields = [
        FieldConcept(name="Synthetic unknown truth", water_depth_m=100),
        FieldConcept(name="Synthetic unknown depth", concept_type=ConceptType.SPAR),
    ]
    report = backtest_fields(fields)
    assert report.n == 0
    assert report.confusion == {}
    assert report.top1_acc == report.topk_acc == 0


def test_recommendation_is_invariant_to_input_label():
    base = FieldConcept(
        name="Synthetic probe", water_depth_m=1500, recoverable_reserves_mmboe=120
    )
    blind = [r.concept_type for r in recommend(base)]
    for label in (ConceptType.SPAR, ConceptType.FPSO, ConceptType.SUBSEA_TIEBACK):
        labeled = base.model_copy(
            update={"concept_type": label, "operator": "Synthetic"}
        )
        assert [r.concept_type for r in recommend(labeled)] == blind


def test_comparison_holds_truth_fixed_without_satellite_features(monkeypatch):
    from tests.modules.field_development.test_host_enrichment import _registry
    from worldenergydata.field_development import calibration, host_enrichment

    satellite = FieldConcept(
        name="Synthetic Satellite",
        region="Gulf of Mexico",
        water_depth_m=1000,
        concept_type=ConceptType.SPAR,
    )
    monkeypatch.setattr(calibration, "load_subseaiq_fields", lambda **kw: [satellite])
    monkeypatch.setattr(host_enrichment, "load_host_registry", _registry)
    unlocated = satellite.model_copy(update={"region": None})
    assert host_enrichment.correct_satellite_labels([unlocated]) == [unlocated]
    reports = compare_enrichment()
    for report in [*reports.values(), backtest_fields([satellite], enrich=True)]:
        assert concept_recall(report) == {"subsea_tieback": (0, 1)}
        assert report.topk == 0
    measured = satellite.model_copy(
        update={"distance_to_host_km": 20.0, "host_spare_capacity": True}
    )
    comparison = compare_enrichment(fields=[measured])
    assert comparison["baseline"].topk == 0
    assert comparison["enriched"].top1 == 1


@pytest.mark.parametrize(
    "country,block,actual,prediction",
    [
        ("US", "AC903", "subsea_tieback", "tlp"),
        (" us ", "Alaminos Canyon 0903", "subsea_tieback", "tlp"),
        ("US", None, "tlp", "tlp"),  # Missing BLOCK column despite a Y flag.
        ("US", "", "tlp", "tlp"),
        ("US", "NaN", "tlp", "tlp"),
        ("US", "XX903", "tlp", "tlp"),
        ("US", "Alaminos Canyon 903?", "tlp", "tlp"),
        ("Angola", "AC903", "tlp", "fpso"),
    ],
)
def test_default_calibration_uses_catalog_block(
    tmp_path, monkeypatch, country, block, actual, prediction
):
    from tests.modules.field_development.test_host_enrichment import _registry
    from worldenergydata.field_development import host_enrichment, load_subseaiq_fields

    curated = tmp_path / "curated"
    curated.mkdir()
    header = "FIELD_ID,FIELD_NAME,COUNTRY,WATER_DEPTH_M,RESERVE_TYPE,US_GOM_FLAG"
    row = f"1,Synthetic Satellite,{country},1000,Oil,Y"
    if block is not None:
        header += ",BLOCK"
        row += f",{block}"
    (curated / "fields.csv").write_text(f"{header}\n{row}\n")
    (curated / "production_facilities.csv").write_text("FACILITY_ID,HOST_TYPE\n1,TLP\n")
    monkeypatch.setenv("WORLDENERGYDATA_OFFSHORE_ASSETS_DIR", str(tmp_path))
    monkeypatch.setattr(host_enrichment, "load_host_registry", _registry)

    # The matched portfolio reads the raw country and uses its own matched code.
    assert load_subseaiq_fields()[0].region == country
    comparison = compare_enrichment()
    for report in (backtest_fields(), comparison["baseline"], comparison["enriched"]):
        assert report.confusion == {(actual, prediction): 1}
        assert report.n == 1 and report.top1 == int(actual == prediction)
        if actual == "subsea_tieback":
            assert report.topk == 0


@pytest.mark.parametrize("entry", ["compare", "default", "explicit"])
def test_same_name_in_another_basin_preserves_fpso(monkeypatch, entry):
    from tests.modules.field_development.test_host_enrichment import _registry
    from worldenergydata.field_development import calibration, host_enrichment
    from worldenergydata.field_development.enums import FluidType

    field = FieldConcept(
        name="Synthetic Satellite",
        region="Angola",
        fluid_type=FluidType.OIL,
        water_depth_m=np.int32(1000),
        concept_type=ConceptType.FPSO,
        distance_to_host_km=np.int32(20),
        host_spare_capacity=True,
    )
    monkeypatch.setattr(host_enrichment, "load_host_registry", _registry)
    if entry == "compare":
        reports = compare_enrichment(fields=[field])
        assert reports["baseline"].confusion == {("fpso", "fpso"): 1}
        assert reports["baseline"].top1_acc == 1
        measured = reports["enriched"]
    elif entry == "default":
        monkeypatch.setattr(calibration, "load_subseaiq_fields", lambda **kw: [field])
        measured = backtest_fields()
    else:
        measured = backtest_fields([field], enrich=True)
    assert measured.confusion == {("fpso", "subsea_tieback"): 1}
    assert measured.top1_acc == 0


@pytest.mark.parametrize("location", ["Nigeria", " ", None, np.nan, np.ma.masked])
def test_registry_needs_compatible_location(location):
    from tests.modules.field_development.test_host_enrichment import _registry
    from worldenergydata.field_development import correct_satellite_labels

    field = FieldConcept(
        name="Synthetic Satellite", region="Angola", concept_type=ConceptType.FPSO
    )
    other = replace(_registry()[1], general_location=location)
    assert correct_satellite_labels([field], [other]) == [field]
    local = replace(other, general_location=" ANGOLA ")
    corrected = correct_satellite_labels([field], [other, local])
    assert corrected[0].concept_type == ConceptType.SUBSEA_TIEBACK


@pytest.mark.parametrize("missing", ["unknown", "NaN", "N/A", "???"])
def test_matching_placeholders_are_not_geographic_evidence(missing):
    from tests.modules.field_development.test_host_enrichment import _registry
    from worldenergydata.field_development import correct_satellite_labels

    field = FieldConcept(
        name="Synthetic Satellite", region=missing, concept_type=ConceptType.FPSO
    )
    host = replace(_registry()[1], general_location=missing)
    assert correct_satellite_labels([field], [host]) == [field]


@pytest.mark.parametrize("location", ["Unknown region", "Not available", "123?!"])
def test_unrecognized_location_cannot_turn_a_miss_into_a_hit(monkeypatch, location):
    from tests.modules.field_development.test_host_enrichment import _registry
    from worldenergydata.field_development import calibration, host_enrichment
    from worldenergydata.field_development.enums import FluidType

    host = replace(_registry()[1], general_location=location)
    field = FieldConcept(
        name="Synthetic Satellite",
        region=location,
        fluid_type=FluidType.OIL,
        water_depth_m=np.int32(1000),
        concept_type=ConceptType.FPSO,
        distance_to_host_km=np.int32(20),
        host_spare_capacity=True,
    )
    monkeypatch.setattr(host_enrichment, "load_host_registry", lambda: [host])
    monkeypatch.setattr(calibration, "load_subseaiq_fields", lambda **kw: [field])
    reports = compare_enrichment(fields=[field])
    for report in (reports["enriched"], backtest_fields()):
        assert report.confusion == {("fpso", "subsea_tieback"): 1}
        assert report.top1 == 0 and report.n == 1
    assert reports["baseline"].confusion == {("fpso", "tlp"): 1}


@pytest.mark.parametrize("unknown", [float("nan"), float("inf")])
def test_nonfinite_measurements_are_missing(unknown):
    jacket = FieldConcept(
        name="Shelf", water_depth_m=100, concept_type=ConceptType.FIXED_JACKET
    )
    report = backtest_fields(
        [jacket, jacket.model_copy(update={"water_depth_m": unknown})]
    )
    assert report.n == report.top1 == report.topk == 1


def test_nan_distance_does_not_qualify_a_tieback():
    tieback = FieldConcept(
        name="Satellite",
        water_depth_m=1000,
        concept_type=ConceptType.SUBSEA_TIEBACK,
        distance_to_host_km=float("nan"),
    )
    assert backtest_fields([tieback]).topk == 0


@pytest.mark.parametrize("k", [-1, None, True, 0, 1.5])
def test_invalid_cutoff_refused(k):
    field = FieldConcept(name="Shelf", water_depth_m=100, concept_type=ConceptType.FPSO)
    with pytest.raises(ValueError, match="positive integer"):
        backtest_fields([field], k=k)


def test_documented_regional_affinity_changes_top_pick():
    from worldenergydata.field_development import calibration
    from worldenergydata.field_development.enums import FluidType

    field = FieldConcept(
        name="Synthetic",
        water_depth_m=1000,
        fluid_type=FluidType.OIL,
        concept_type=ConceptType.FPSO,
    )
    assert backtest_fields([field]).top1 == 0
    assert backtest_fields([field.model_copy(update={"region": "Angola"})]).top1 == 1
    assert "region" in calibration.__doc__.lower()
