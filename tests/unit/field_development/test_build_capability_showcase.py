"""The showcase script stops when an exemplar has no as-built concept."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from worldenergydata.field_development.enums import ConceptType
from worldenergydata.field_development.models import FieldConcept
from worldenergydata.private_data import PrivateDataMissing

SCRIPT = (
    Path(__file__).resolve().parents[3]
    / "scripts/field_development/build_capability_showcase.py"
)


def _builder():
    spec = importlib.util.spec_from_file_location("showcase_builder", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _field(name, region, concept=None):
    return FieldConcept(
        name=name, region=region, water_depth_m=1000.0, concept_type=concept
    )


EX = [{"area": "Brazil", "field_name": "Lula", "blurb": "matches"}]


def test_public_run_stops_without_writing(monkeypatch, tmp_path):
    builder = _builder()
    for name in (
        "WORLDENERGYDATA_OFFSHORE_ASSETS_DIR",
        "WORLDENERGYDATA_PRIVATE_DATA_DIR",
    ):
        monkeypatch.delenv(name, raising=False)
    out = tmp_path / "index.html"
    monkeypatch.setattr(builder, "_OUT", out)
    with pytest.raises(PrivateDataMissing):
        builder.main()
    assert not out.exists()


@pytest.mark.parametrize(
    "fields",
    [
        [],
        [_field("Lula", "Brazil")],
        [_field("Lula", "Brazil", ConceptType.FPSO), _field("Lula", "Brazil")],
        [_field("Lula", "Angola", ConceptType.FPSO)],
    ],
)
def test_exemplar_without_single_as_built_field_stops(fields):
    with pytest.raises(PrivateDataMissing, match="Lula"):
        _builder().require_as_built(EX, fields)


def test_exemplar_with_as_built_concept_passes():
    _builder().require_as_built(
        EX, [_field("lula ", "Brazil", ConceptType.FPSO), _field("X", "Brazil")]
    )


@pytest.mark.parametrize(
    "value",
    [
        None,
        float("nan"),
        "",
        "  ",
        True,
        3,
        b"Lula",
    ],
)
def test_malformed_exemplar_text_is_refused(value):
    bad = [{"area": "Brazil", "field_name": value, "blurb": "x"}]
    with pytest.raises(ValueError, match="nonblank"):
        _builder().require_as_built(bad, [])
    bad = [{"area": value, "field_name": "Lula", "blurb": "x"}]
    with pytest.raises(ValueError, match="nonblank"):
        _builder().require_as_built(bad, [])


@pytest.mark.parametrize("fields", [None, ({},), [{"name": "Lula"}], "Lula"])
def test_malformed_fields_are_refused(fields):
    with pytest.raises(ValueError):
        _builder().require_as_built(EX, fields)


def test_missing_exemplar_keys_are_refused():
    with pytest.raises(ValueError):
        _builder().require_as_built([{"blurb": "x"}], [])
