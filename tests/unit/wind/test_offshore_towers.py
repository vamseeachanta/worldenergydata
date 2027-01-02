"""Project sheet values are per turbine, separate from the foundation."""

import json
from pathlib import Path

import pytest
import yaml

from worldenergydata import wind

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data/modules/wind/offshore_foundations"


@pytest.fixture(scope="module")
def foundations():
    return wind.load_offshore_foundations(
        (DATA / "offshore_wind_farm_foundations.csv").read_bytes(),
        (DATA / "sources.csv").read_bytes(),
    )


def test_mass_units_agree_with_catalog_generator():
    from scripts.generate_catalog import _infer_unit

    catalog = yaml.safe_load((ROOT / "data/catalog.yaml").read_text())
    for schema in (
        catalog["modules"]["wind"],
        yaml.safe_load((DATA.parent / "schema.yaml").read_text()),
        yaml.safe_load((DATA / "schema.yaml").read_text()),
    ):
        columns = schema["datasets"][0]["columns"]
        mass = next(c for c in columns if c["name"] == "pile_or_foundation_mass_t")
        assert mass["unit"] == _infer_unit(mass["name"]) == "tonnes"


def test_published_towers_match_project_sheets(foundations):
    towers = wind.load_offshore_towers((DATA / "towers.json").read_bytes(), foundations)
    by_id = {t.farm_id: t for t in towers}
    # Ørsted project sheets, page 2, technical key data.
    anholt = by_id["anholt"]
    assert (anholt.tower_mass_t, anholt.hub_height_m) == (200, 81.6)
    assert anholt.tower_height_m is None
    horns = by_id["horns-rev-2"]
    assert (horns.tower_mass_t, horns.tower_height_m, horns.hub_height_m) == (
        92,
        68,
        68,
    )
    assert all(t.source_url.startswith("https://orsted.com/") for t in towers)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("farm_id", "unknown-farm"),
        ("tower_mass_t", -1),
        ("tower_mass_t", True),
        ("tower_height_m", 0),
        ("hub_height_m", "81.6"),
        ("source_url", ""),
        ("accessed", "invalid"),
    ],
)
def test_invalid_tower_rejected(foundations, field, value):
    rows = json.loads((DATA / "towers.json").read_bytes())
    rows[0][field] = value
    with pytest.raises(ValueError, match=field):
        wind.load_offshore_towers(json.dumps(rows).encode(), foundations)


def test_duplicate_farm_rejected(foundations):
    rows = json.loads((DATA / "towers.json").read_bytes())
    with pytest.raises(ValueError, match="duplicate"):
        wind.load_offshore_towers(json.dumps(rows * 2).encode(), foundations)


@pytest.mark.parametrize("source", [b"[]", b"{}", b"[{}]"])
def test_empty_or_incomplete_tower_data_rejected(foundations, source):
    with pytest.raises(ValueError):
        wind.load_offshore_towers(source, foundations)


def test_duplicate_mass_key_rejected(foundations):
    row = json.loads((DATA / "towers.json").read_bytes())[0]
    row["tower_mass_t"] = 200
    source = json.dumps([row]).encode().replace(b"}", b', "tower_mass_t": 20}')
    with pytest.raises(ValueError, match="duplicate.*tower_mass_t"):
        wind.load_offshore_towers(source, foundations)
