"""Public checks of the Big Foot builder's producer guard (no private data).

Kept from the removed tests/unit/cost/test_big_foot_cost_outputs.py, whose other
tests need the private workbooks.
"""

from __future__ import annotations

import importlib
import importlib.util
import inspect
from pathlib import Path
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[3]
BUILDER_PATH = ROOT / "scripts/cost/build_big_foot_cost_map.py"


def _builder():
    spec = importlib.util.spec_from_file_location("big_foot_builder", BUILDER_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_production_has_no_attestation_bypass_and_normalizes_git_errors(
    monkeypatch,
) -> None:
    builder = _builder()
    parameters = inspect.signature(builder.build_outputs).parameters
    assert "producer_executable_attestation" not in parameters
    module = importlib.import_module("worldenergydata.cost.timeseries.evidence_pack")
    monkeypatch.setattr(module.subprocess, "run", Mock(side_effect=OSError))
    with pytest.raises(ValueError, match="producer commit must exist"):
        builder.validate_producer(ROOT, "0" * 40, {})
