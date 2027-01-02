"""Offline contract tests for dated, reported metocean field points (issue #2569)."""

import copy

import pytest

from worldenergydata.metocean.reported_field_points import (
    PUBLISHED,
    REPORTED,
    UNKNOWN,
    hmax_over_hs,
    load_field_points,
    quantity,
    validate_field_points,
)


@pytest.fixture(scope="module")
def data():
    return load_field_points()


def _demosath(data):
    return next(r for r in data["field_points"] if r["id"].startswith("demosath_"))


def test_packaged_file_validates(data):
    assert data["schema_version"] == 1
    assert set(data["allowed_status"]) == {PUBLISHED, REPORTED}
    validate_field_points(data)


def test_every_row_has_source_url_and_retrieval_date(data):
    for row in data["field_points"]:
        assert row["source_url"].startswith("https://")
        assert row["source_publisher"]
        assert row["source_licence"]
        assert len(row["retrieval_date"]) == 10  # ISO date


def test_status_is_published_or_reported_not_verified(data):
    for row in data["field_points"]:
        assert row["status"] in {PUBLISHED, REPORTED}
        for item in row["quantities"]:
            assert item["status"] in {PUBLISHED, REPORTED}
            assert item["unit"]


def test_demosath_storm_values_are_reported_not_verified(data):
    row = _demosath(data)
    assert row["date"] == "2026-12-20"
    assert row["retrieval_date"] == "2026-12-21"
    # No primary source found yet: nothing may be presented as verified.
    assert row["status"] == REPORTED
    assert row["primary_source_search"]["outcome"].startswith("no primary source")
    assert all(item["status"] == REPORTED for item in row["quantities"])
    assert quantity(row, "Hmax")["value"] == 13.75
    assert quantity(row, "Hs")["value"] == 8.28
    assert quantity(row, "U_peak") == {
        "name": "peak_wind_speed",
        "symbol": "U_peak",
        "value": 130.0,
        "unit": "km/h",
        "status": REPORTED,
    }


def test_diane_sources_do_not_verify_demosath_measurements(data):
    row = _demosath(data)
    sources = {s["url"]: s for s in row["primary_source_search"]["checked"]}
    regional = sources[
        "https://www.aemet.es/es/conocermas/borrascas/2026-2027/estudios_e_impactos/diane"
    ]
    assert regional["publisher"] == "AEMET"
    assert regional["scope"] == "regional observations"
    assert "Bilbao-Vizcaya" in regional["finding"]
    assert "Matxitxako" in regional["finding"]

    article = sources[
        "https://www.windtech-international.com/product-news/"
        "demosath-platform-withstands-13-75-metre-waves-during-storm-diane"
    ]
    assert article["scope"] == "secondary report"
    for source in (regional, article):
        assert source["retrieval_date"] == "2026-12-30"
        assert source["source_licence"]
        assert source["url"] != row["source_url"]
    assert row["status"] == REPORTED


def test_diane_site_and_model_sources_remain_separate_from_measurements(data):
    """Check the packaged field points with dated DemoSATH search records."""
    validate_field_points(data)
    row = _demosath(data)
    checked = row["primary_source_search"]["checked"]
    sources = {source["url"]: source for source in checked}
    project = sources["https://saitec-offshore.com/en/demosath-project.html"]
    guide = sources[
        "https://renaqua.ihcantabria.com/wp-content/uploads/2020/01/"
        "UserInterfaces_RENAQUA.pdf"
    ]
    model = sources[
        "https://data.marine.copernicus.eu/product/"
        "IBI_ANALYSISFORECAST_WAV_005_005/services"
    ]
    assert project["scope"] == "site description"
    assert project["source_licence"] == UNKNOWN
    assert guide["publisher"] == "IHCantabria"
    assert guide["scope"] == "site instrument guide"
    assert guide["source_licence"] == UNKNOWN
    assert "WAVESCAN buoy" in guide["finding"]
    assert "coastal anemometer" in guide["finding"]
    assert "predates Diane" in guide["finding"]
    assert guide["finding"].startswith("Assumed, not read:")
    assert "User Requirements (15th January 2020, p. 9)" in guide["finding"]
    assert model["scope"] == "regional wave analysis"
    assert model["dataset_id"] == "cmems_mod_ibi_wav_anfc_0.027deg_PT1H-i"
    assert (
        model["source_licence"]
        == "Copernicus Marine Service licence (terms unconfirmed)"
    )
    for source in (project, guide, model):
        assert source["retrieval_date"] == "2027-01-01"
        assert source["url"] != row["source_url"]
    assert row["status"] == REPORTED
    assert row["wave_measurement_location"] == UNKNOWN


def test_unknown_metadata_is_marked_unknown(data):
    row = _demosath(data)
    for key in (
        "wind_averaging_period",
        "wind_height",
        "wave_record_length",
        "wave_measurement_location",
        "latitude_deg",
        "longitude_deg",
    ):
        assert row[key] == UNKNOWN


def test_hmax_over_hs_is_computed_and_stated(data):
    row = _demosath(data)
    assert hmax_over_hs(row) == 1.66
    assert row["hmax_over_hs_stated"] == 1.66


@pytest.mark.parametrize(
    "mutate, message",
    [
        (lambda r: r.update(source_url=""), "source_url"),
        (lambda r: r.update(retrieval_date=""), "retrieval_date"),
        (lambda r: r.update(status="verified"), "bad status"),
        (lambda r: r.update(wave_record_length=""), "wave_record_length"),
        (lambda r: r["quantities"][0].update(status=PUBLISHED), "published quantity"),
        (lambda r: r.update(status=PUBLISHED), "primary source"),
        (lambda r: r.update(hmax_over_hs_stated=1.5), "Hmax/Hs"),
    ],
)
def test_validator_rejects_bad_rows(data, mutate, message):
    bad = copy.deepcopy(data)
    mutate(_demosath(bad))
    with pytest.raises(ValueError, match=message):
        validate_field_points(bad)
