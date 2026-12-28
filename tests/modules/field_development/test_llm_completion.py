# ABOUTME: Tests for LLM concept-completion gate + repair loop (issue #577).
# ABOUTME: Uses a fake injected client — no network / API key needed.
"""Tests for ``worldenergydata.field_development.llm_completion``.

The Anthropic client is dependency-injected, so these exercise the schema/sanity
gate and the repair loop deterministically with canned FieldConcept outputs.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from worldenergydata.field_development import (
    CompletionResult,
    ConceptType,
    FieldConcept,
    complete_concept,
)
from worldenergydata.field_development.enums import TreeType


class _FakeMessages:
    """Returns the next canned FieldConcept on each .parse() call."""

    def __init__(self, outputs):
        self._outputs = list(outputs)
        self.calls = []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(parsed_output=self._outputs.pop(0))


class _FakeClient:
    def __init__(self, outputs):
        self.messages = _FakeMessages(outputs)


def _clean():
    return FieldConcept(
        name="Demo",
        concept_type=ConceptType.SPAR,
        tree_type=TreeType.DRY,
        water_depth_m=2000.0,
    )


def _bad_tieback():
    # subsea_tieback with no distance → tieback_missing_distance violation
    return FieldConcept(name="Demo", concept_type=ConceptType.SUBSEA_TIEBACK)


# --------------------------------------------------------------------------- #
def test_clean_concept_first_try():
    client = _FakeClient([_clean()])
    result = complete_concept("a deepwater spar field", client=client)
    assert isinstance(result, CompletionResult)
    assert result.ok is True
    assert result.repairs_used == 0
    assert len(client.messages.calls) == 1


def test_wet_tree_spar_needs_no_repair():
    concept = FieldConcept(
        name="Perdido",
        concept_type=ConceptType.SPAR,
        tree_type=TreeType.WET,
        water_depth_m=2450,
    )
    client = _FakeClient([concept])
    result = complete_concept("Wet-tree spar", client=client, max_repairs=0)
    assert result.ok and result.concept == concept
    assert "TLP/Spar = dry" not in client.messages.calls[0]["system"]


def test_wet_tree_tlp_needs_no_repair():
    # BSEE Hurricane Lili report, §4.1.1 and Fig. 23. 3,300 ft × 0.3048 m/ft.
    concept = FieldConcept(
        name="Allegheny", concept_type="tlp", tree_type="wet", water_depth_m=1005.84
    )
    client = _FakeClient([concept])
    result = complete_concept(
        "Wet-tree TLP", client=client, max_repairs=np.int32(0), max_tokens=np.int32(512)
    )
    assert result.ok and result.concept == concept and result.repairs_used == 0
    request = client.messages.calls[0]
    assert (
        "TLPs, spars and semisub_fps concepts may use wet or dry trees"
        in request["system"]
    )
    assert "tlp ~300–1580 m" in request["system"]
    assert type(request["max_tokens"]) is int


def test_dry_tree_semisub_needs_no_repair():
    # DNV GL feasibility study in Offshore, 8,000 ft × 0.3048 m/ft.
    concept = FieldConcept(
        name="DTS",
        concept_type="semisub_fps",
        tree_type="dry",
        water_depth_m=2438.4,
        num_wells=np.int32(2),
        num_trees=np.int32(2),
    )
    client = _FakeClient([concept, concept])
    result = complete_concept("Dry-tree semisubmersible", client=client, max_repairs=1)
    assert result.ok and result.concept == concept
    assert result.repairs_used == 0
    assert len(client.messages.calls) == 1


@pytest.mark.parametrize("argument", ["max_repairs", "max_tokens"])
@pytest.mark.parametrize(
    "value",
    [
        True,
        np.bool_(True),
        np.ma.masked,
        np.nan,
        None,
        np.timedelta64(1, "ns"),
        np.datetime64("2025-01-01"),
        1j,
        "one",
        1.5,
    ],
)
def test_invalid_completion_limits_rejected_before_call(argument, value):
    client = _FakeClient([_clean()])
    with pytest.raises(ValueError, match=argument):
        complete_concept("a tieback", client=client, **{argument: value})
    assert not client.messages.calls


@pytest.mark.parametrize(
    "argument, value", [("brief", " "), ("model", ""), ("max_tokens", 0)]
)
def test_invalid_completion_request(argument, value):
    client = _FakeClient([_clean()])
    with pytest.raises(ValueError, match=argument):
        complete_concept(client=client, **{"brief": "a tieback", argument: value})
    assert not client.messages.calls


def test_invalid_client_rejected():
    with pytest.raises(ValueError, match="client"):
        complete_concept("a tieback", client=np.bool_(True))


def test_negative_budget_rejected_before_call():
    client = _FakeClient([])
    with pytest.raises(ValueError, match="max_repairs"):
        complete_concept("a tieback", client=client, max_repairs=-1)
    assert not client.messages.calls


def test_missing_parsed_concept_fails_completion():
    client = _FakeClient([_bad_tieback(), None])
    result = complete_concept("a tieback", client=client)
    assert not result.ok and result.concept is None
    assert result.repairs_used == 1
    assert [v.code for v in result.violations] == ["missing_parsed_output"]


def test_repairs_then_succeeds():
    client = _FakeClient([_bad_tieback(), _clean()])
    result = complete_concept("a tieback", client=client, max_repairs=2)
    assert result.ok is True
    assert result.repairs_used == 1
    assert len(client.messages.calls) == 2


def test_repair_message_carries_violation():
    client = _FakeClient([_bad_tieback(), _clean()])
    complete_concept("a tieback", client=client)
    # The 2nd call's last user message should reference the violation.
    second_msgs = client.messages.calls[1]["messages"]
    last_user = second_msgs[-1]["content"]
    assert "tieback_missing_distance" in last_user


def test_exhausts_repairs_returns_violations():
    # Always invalid → never clears the gate.
    client = _FakeClient([_bad_tieback(), _bad_tieback(), _bad_tieback()])
    result = complete_concept("a tieback", client=client, max_repairs=2)
    assert result.ok is False
    assert any(v.code == "tieback_missing_distance" for v in result.violations)
    assert result.repairs_used == 2
    assert len(client.messages.calls) == 3  # initial + 2 repairs


def test_uses_structured_output_and_model():
    client = _FakeClient([_clean()])
    complete_concept("x", client=client, model="claude-opus-4-8")
    kw = client.messages.calls[0]
    assert kw["model"] == "claude-opus-4-8"
    assert kw["output_format"] is FieldConcept  # schema gate
    assert kw["thinking"] == {"type": "adaptive"}


def test_missing_anthropic_raises_helpful_error(monkeypatch):
    # With no client and anthropic unimportable, raise a clear error.
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *a, **k):
        if name == "anthropic":
            raise ImportError("no anthropic")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(RuntimeError, match="anthropic"):
        complete_concept("x")  # client=None → tries to construct default
