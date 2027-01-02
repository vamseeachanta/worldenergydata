"""Contracts for the curated offshore wind farm foundation dataset."""

import csv
import io
from pathlib import Path

import pytest
import yaml

from worldenergydata.wind import (
    load_offshore_foundations,
    summarize_offshore_foundations,
)
from worldenergydata.wind.offshore_foundations import (
    FARM_FIELDS,
    FOUNDATION_TYPES,
    INSTALLATION_METHODS,
    SOURCE_FIELDS,
)

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data" / "modules" / "wind" / "offshore_foundations"
FARMS = DATA / "offshore_wind_farm_foundations.csv"
SOURCES = DATA / "sources.csv"


@pytest.fixture(scope="module")
def raw():
    return FARMS.read_bytes(), SOURCES.read_bytes()


@pytest.fixture(scope="module")
def data(raw):
    return load_offshore_foundations(*raw)


def encode(fields, *rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def source_row(**changes):
    row = dict(
        source_id="src-a",
        title="Synthetic page",
        publisher="Example",
        url="https://example.org/a",
        accessed="2026-12-16",
    )
    row.update(changes)
    return row


def farm_row(**changes):
    row = dict.fromkeys(FARM_FIELDS, "")
    row.update(
        farm_id="synthetic-farm",
        farm="Synthetic Farm",
        country="Nowhere",
        commissioning_year="2015",
        capacity_mw="100",
        turbine_count="25",
        water_depth_min_m="10",
        water_depth_max_m="20",
        foundation_type="monopile",
        pile_diameter_m="6.5",
        installation_method="driven",
        field_sources=(
            "commissioning_year:src-a;capacity_mw:src-a;turbine_count:src-a;"
            "water_depth_min_m:src-a;water_depth_max_m:src-a;"
            "foundation_type:src-a;pile_diameter_m:src-a;installation_method:src-a"
        ),
    )
    row.update(changes)
    return row


def load(*farms, sources=None):
    return load_offshore_foundations(
        encode(FARM_FIELDS, *farms),
        encode(SOURCE_FIELDS, *(sources or [source_row()])),
    )


# Published dataset


def test_dataset_loads_with_broad_coverage(data):
    assert len(data.farms) >= 80
    assert len({f.country for f in data.farms}) >= 10
    assert any(f.foundation_type.startswith("floating_") for f in data.farms)


def test_unique_ids_and_every_row_sourced(data):
    ids = [f.farm_id for f in data.farms]
    assert len(ids) == len(set(ids))
    known = {s.source_id for s in data.sources}
    for farm in data.farms:
        assert farm.field_sources, farm.farm_id
        assert farm.sources_for("foundation_type"), farm.farm_id
        assert {sid for _, sid in farm.field_sources} <= known


def test_enumerations_and_ranges(data):
    for f in data.farms:
        assert f.foundation_type in FOUNDATION_TYPES
        assert f.installation_method is None or f.installation_method in (
            INSTALLATION_METHODS
        )
        assert 1991 <= f.commissioning_year <= 2026
        for depth in (f.water_depth_min_m, f.water_depth_max_m):
            assert depth is None or 0 <= depth <= 300
        assert f.pile_diameter_m is None or 0.5 <= f.pile_diameter_m <= 15
        if f.anchor_type:
            assert f.foundation_type.startswith("floating_")


def test_text_has_no_dashes_or_forbidden_word(raw):
    for blob in raw:
        text = blob.decode("utf-8")
        assert "\u2013" not in text and "\u2014" not in text
        assert " we " not in f" {text.lower()} "


def test_sources_are_cited_and_dated(data):
    cited = {sid for f in data.farms for _, sid in f.field_sources}
    assert cited == {s.source_id for s in data.sources}
    for source in data.sources:
        assert source.url.startswith(("https://", "http://"))


def test_schema_yaml_matches_columns():
    schema = yaml.safe_load((DATA / "schema.yaml").read_text())
    tables = {t["name"]: t for t in schema["datasets"]}
    assert [c["name"] for c in tables[FARMS.name]["columns"]] == list(FARM_FIELDS)
    assert [c["name"] for c in tables[SOURCES.name]["columns"]] == list(SOURCE_FIELDS)


def test_foundation_catalog_matches_files(raw, data):
    catalog = yaml.safe_load((ROOT / "data/catalog.yaml").read_text(encoding="utf-8"))
    schema = yaml.safe_load((DATA.parent / "schema.yaml").read_text(encoding="utf-8"))
    for module in (catalog["modules"]["wind"], schema):
        tables = {t["name"]: t for t in module["datasets"]}
        for path, content, records in (
            (FARMS, raw[0], data.farms),
            (SOURCES, raw[1], data.sources),
        ):
            table = tables[path.name]
            assert ROOT / table["path"] == path
            assert table["row_count"] == len(records)
            assert table["size_bytes"] == len(content.replace(b"\r\n", b"\n"))


def test_summary_counts(data):
    summary = summarize_offshore_foundations(data)
    total = len(data.farms)
    assert summary["rows"]["total"] == total
    assert sum(summary["by_foundation_type"].values()) == total
    assert sum(summary["by_country"].values()) == total
    assert summary["field_coverage"]["commissioning_year"] == total
    assert all(0 <= n <= total for n in summary["field_coverage"].values())


# Loader contracts on synthetic input


def test_synthetic_record_round_trip():
    data = load(farm_row())
    (farm,) = data.farms
    assert farm.pile_diameter_m == 6.5
    assert farm.turbine_count == 25
    assert farm.pile_length_m is None
    assert farm.sources_for("pile_diameter_m") == ("src-a",)


@pytest.mark.parametrize(
    "changes",
    [
        {"farm_id": "Bad Id"},
        {"foundation_type": "pontoon"},
        {"installation_method": "hammered"},
        {"commissioning_year": "1985"},
        {"water_depth_max_m": "350"},
        {"water_depth_min_m": "30"},
        {"pile_diameter_m": "16"},
        {"pile_diameter_m": "-6"},
        {"capacity_mw": "nan"},
        {"anchor_type": "suction anchors"},
        {"field_sources": ""},
        {"field_sources": "capacity_mw:src-zz"},
        {"soil_summary": "sand"},
        {"pile_length_m": "", "field_sources": "pile_length_m:src-a"},
    ],
)
def test_rejects_bad_records(changes):
    with pytest.raises(ValueError):
        load(farm_row(**changes))


def test_rejects_duplicate_ids_and_bad_sources():
    with pytest.raises(ValueError, match="duplicate farm_id"):
        load(farm_row(), farm_row())
    with pytest.raises(ValueError, match="duplicate source_id"):
        load(farm_row(), sources=[source_row(), source_row()])
    with pytest.raises(ValueError, match="invalid url"):
        load(farm_row(), sources=[source_row(url="example.org")])
    with pytest.raises(ValueError, match="accessed"):
        load(farm_row(), sources=[source_row(accessed="16/12/2026")])


def test_rejects_bad_headers_and_empty_input():
    with pytest.raises(ValueError, match="header"):
        load_offshore_foundations(
            encode(FARM_FIELDS[:-1], {}), encode(SOURCE_FIELDS, source_row())
        )
    with pytest.raises(ValueError, match="no records"):
        load()
    with pytest.raises(ValueError, match="malformed"):
        load_offshore_foundations(
            ",".join(FARM_FIELDS).encode() + b'\n"unterminated',
            encode(SOURCE_FIELDS, source_row()),
        )


def test_anchored_floating_requires_floating_or_mixed_foundation():
    with pytest.raises(ValueError, match="anchored_floating"):
        load(farm_row(installation_method="anchored_floating"))
    load(farm_row(foundation_type="mixed", installation_method="anchored_floating"))


def test_whitespace_does_not_split_countries_or_inflate_coverage():
    data = load(
        farm_row(country="UK"),
        farm_row(farm_id="second", country="UK ", soil_summary="  ", notes=" "),
    )
    summary = summarize_offshore_foundations(data)
    assert summary["by_country"] == {"UK": 2}
    assert summary["field_coverage"]["soil_summary"] == 0
    assert summary["field_coverage"]["notes"] == 0


def test_citation_for_whitespace_only_soil_is_rejected():
    row = farm_row(soil_summary=" ")
    row["field_sources"] += ";soil_summary:src-a"
    with pytest.raises(ValueError, match="source cited for empty soil_summary"):
        load(row)
