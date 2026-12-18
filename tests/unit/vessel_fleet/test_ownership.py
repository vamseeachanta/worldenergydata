"""Rig owners follow closed company deals, with every deal sourced."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
import yaml

from worldenergydata.vessel_fleet import ownership, selection

CURATED = Path(ownership.__file__).resolve().parent / "_data" / "curated"


@pytest.fixture(scope="module")
def fleet():
    return selection.load_spec_fleet()


def _event(**changes):
    event = {
        "id": "deal",
        "closed": "2026-01-01",
        "from_owner": ["Old"],
        "to_owner": "New",
        "rigs": ["RIG 1"],
        "source_url": "https://example.com/deal",
    }
    event.update(changes)
    return {"schema_version": 1, "events": [event]}


def test_transocean_matches_the_fleet_it_reported_at_closing(fleet):
    # Closing release, 1 December 2026: 68 units, of which 33 drillships,
    # 7 harsh-environment semisubmersibles and 28 jackups.
    owned = fleet[fleet["OWNER"] == "Transocean Ltd."]
    assert len(owned) == 68
    assert owned["RIG_TYPE"].value_counts().to_dict() == {
        "drillship": 33,
        "jack_up": 28,
        "semi_submersible": 7,
    }


def test_rigs_sold_before_closing_did_not_move(fleet):
    left = fleet[fleet["OWNER"] == "Valaris Limited"]
    assert set(left["VESSEL_NAME"]) == {
        "VALARIS 104",
        "VALARIS 109",
        "VALARIS 111",
        "VALARIS MS-1",
    }


def test_spec_sheet_owner_is_kept(fleet):
    assert (fleet["SPEC_SHEET_OWNER"] == "Valaris Limited").sum() == 45
    assert (fleet["SPEC_SHEET_OWNER"] == "Shelf Drilling Ltd").sum() == 31
    assert "Shelf Drilling Ltd" not in set(fleet["OWNER"])


def test_owner_on_an_earlier_date():
    assert (
        ownership.current_owner("VALARIS DS-8", "Valaris Limited", "2026-11-30")
        == "Valaris Limited"
    )
    assert (
        ownership.current_owner("valaris ds-8", "Valaris Limited", "2026-12-01")
        == "Transocean Ltd."
    )


def test_unknown_rig_or_blank_owner_is_never_assigned():
    frame = pd.DataFrame(
        {
            "VESSEL_NAME": ["VALARIS 999", "VALARIS DS-8", "NOBLE RESOLVE"],
            "OWNER": ["Valaris Limited", None, "Noble Corporation plc"],
        }
    )
    result = ownership.apply_ownership(frame)
    assert result["OWNER"].tolist() == [
        "Valaris Limited",
        None,
        "Ocean Oilfield Drilling",
    ]
    assert frame.loc[2, "OWNER"] == "Noble Corporation plc"


def test_curated_table_is_up_to_date():
    frame = pd.read_parquet(CURATED / "drilling_rigs.parquet")
    pd.testing.assert_frame_equal(ownership.apply_ownership(frame), frame)
    exported = pd.read_csv(CURATED / "drilling_rigs.csv", usecols=["OWNER"])
    assert exported["OWNER"].fillna("").tolist() == frame["OWNER"].fillna("").tolist()


@pytest.mark.parametrize(
    "changes",
    [
        {"source_url": "http://example.com"},
        {"source_url": None},
        {"rigs": []},
        {"all_rigs": True},
        {"closed": "soon"},
        {"to_owner": ""},
        {"not_transferred": {"rig 1": "sold"}},
    ],
)
def test_bad_events_are_rejected(tmp_path, changes):
    path = tmp_path / "events.yml"
    path.write_text(yaml.safe_dump(_event(**changes)), encoding="utf-8")
    with pytest.raises(ValueError):
        ownership.load_ownership_events(path)
