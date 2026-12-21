"""Known values must survive export, merging, matching and mapping."""

from datetime import datetime

import pytest

from worldenergydata.lng_terminals.collectors.gie_collector import GIECollector
from worldenergydata.lng_terminals.constants import (
    PipelineType,
    TerminalFunction,
    TerminalStatus,
    TerminalType,
)
from worldenergydata.lng_terminals.models.design import PipelineSpec, ProcessEquipment
from worldenergydata.lng_terminals.models.terminal import LNGTerminal
from worldenergydata.lng_terminals.processors.deduplicator import Deduplicator
from worldenergydata.lng_terminals.processors.enricher import Enricher
from worldenergydata.lng_terminals.reports.terminal_map import TerminalMap


def _terminal(name="Example Bay LNG", **fields):
    values = {
        "terminal_name": name,
        "country": "GBR",
        "terminal_type": TerminalType.ONSHORE_IMPORT,
        "function": TerminalFunction.IMPORT,
        "status": TerminalStatus.OPERATIONAL,
        "last_updated": datetime(2026, 1, 1),
        **fields,
    }
    return LNGTerminal(**values)


@pytest.mark.parametrize(("count", "groups"), [(0, 8), (3, 8), (8, 8), (9, 9)])
def test_flat_export_keeps_every_pipeline(count, groups):
    kind = next(iter(PipelineType))
    pipelines = [
        PipelineSpec(pipeline_type=kind, length_km=float(n + 1)) for n in range(count)
    ]
    flat = _terminal(pipelines=pipelines).to_flat_dict()
    lengths = [
        value
        for key, value in flat.items()
        if key.startswith("pipeline_") and key.endswith("_length_km")
    ]
    assert len(lengths) == groups
    assert [x for x in lengths if x is not None] == [p.length_km for p in pipelines]


@pytest.mark.parametrize(
    ("source", "trains"),
    [("ferc", 4), ("unknown", 3)],  # higher and lower priority than the base
)
def test_partial_sub_model_keeps_known_fields(source, trains):
    base = _terminal(
        process_equipment=ProcessEquipment(
            number_of_trains=3, capacity_per_train_mtpa=5.0
        )
    )
    new = _terminal(
        process_equipment=ProcessEquipment(number_of_trains=4, compressor_type="axial")
    )
    merged = Enricher().enrich([base], [new], source)[0].process_equipment
    assert merged.number_of_trains == trains
    assert merged.capacity_per_train_mtpa == 5.0  # absent from the new record
    assert merged.compressor_type == "axial"  # absent from the base record


def test_merged_aliases_keep_their_order():
    base = _terminal(aliases=["Delta", "Alpha"])
    new = _terminal(aliases=["Alpha", "Charlie", "Bravo"])
    merged = Enricher().enrich([base], [new], "unknown")[0]
    assert merged.aliases == ["Delta", "Alpha", "Charlie", "Bravo"]


def test_map_keeps_zero_coordinates():
    on_meridian = _terminal(latitude=51.4, longitude=0.0)
    unknown = _terminal("Other LNG", latitude=51.4)
    assert TerminalMap([on_meridian, unknown]).terminals == [on_meridian]


@pytest.mark.parametrize(
    ("lat", "lng", "expected"),
    [
        ("51.4", "0", (51.4, 0.0)),
        ("0", "0", (None, None)),
        ("nan", "1.5", (None, 1.5)),
    ],
)
def test_gie_keeps_a_position_on_the_prime_meridian(lat, lng, expected):
    with GIECollector() as collector:
        terminal = collector._parse_record(
            {"name": "Example Bay", "country": "GB", "lat": lat, "lng": lng}
        )
    assert (terminal.latitude, terminal.longitude) == expected


def test_proximity_check_works_on_the_prime_meridian():
    a = _terminal("Grain Harbour North", latitude=51.4, longitude=0.0)
    b = _terminal("Grain Harbour Nord", latitude=51.4, longitude=0.001)
    matcher = Deduplicator()
    matcher._threshold = 1.0  # leave only the proximity rule
    assert matcher._is_duplicate(a, b)


def test_generic_name_is_not_merged_by_alias():
    generic = _terminal("LNG Terminal", country="USA")
    known = _terminal("Cameron LNG", country="USA")
    assert len(Deduplicator().deduplicate([generic, known])) == 2
