"""Which marked tests each kind of run skips (PR gate, full default run, nightly)."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]


def _load_root_conftest():
    spec = importlib.util.spec_from_file_location(
        "_fast_gate_root_conftest", REPO_ROOT / "tests/conftest.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Item:
    """The parts of a pytest item that the collection hook reads."""

    def __init__(self, name, *markers):
        self.keywords = set(markers)
        self.nodeid = f"tests/unit/fake/test_fake.py::{name}"
        self.markers = [getattr(pytest.mark, marker) for marker in markers]

    def get_closest_marker(self, name):
        for mark in reversed(self.markers):
            if mark.name == name:
                return mark
        return None

    def add_marker(self, mark):
        self.markers.append(mark)

    def skip_reason(self):
        mark = self.get_closest_marker("skip")
        return mark.kwargs.get("reason") if mark else None


def _collect(monkeypatch, fast_gate=False, nightly=False):
    conftest = _load_root_conftest()
    monkeypatch.setattr(conftest, "_load_quarantine", lambda: {})
    monkeypatch.setattr(conftest, "_tests_needing_absent_workbooks", frozenset)
    for name, on in (("WED_FAST_GATE", fast_gate), ("WED_NIGHTLY", nightly)):
        if on:
            monkeypatch.setenv(name, "1")
        else:
            monkeypatch.delenv(name, raising=False)
    items = {
        "plain": _Item("test_plain"),
        "network": _Item("test_network", "network"),
        "slow": _Item("test_slow", "nightly_only"),
        "currency": _Item("test_currency", "artifact_currency"),
        "over_one_second": _Item("test_over_one_second", "slow"),
    }
    # A nested conftest receives *all* items when its directory is collected.
    from tests.unit.marine_safety.analysis import conftest as marine

    marine.pytest_collection_modifyitems(
        config=SimpleNamespace(getoption=lambda option: False),
        items=list(items.values()),
    )
    conftest.pytest_collection_modifyitems(config=None, items=list(items.values()))
    return {name: item.skip_reason() for name, item in items.items()}


def test_fast_gate_checks_currency_and_skips_network_and_nightly_tests(monkeypatch):
    reasons = _collect(monkeypatch, fast_gate=True)
    assert reasons["plain"] is None
    assert "network test" in reasons["network"]
    assert "slow test" in reasons["slow"]
    assert reasons["currency"] is None
    assert reasons["over_one_second"] is None


def test_full_default_run_skips_slow_nightly_and_network_tests(monkeypatch):
    reasons = _collect(monkeypatch)
    assert reasons["plain"] is None
    assert reasons["currency"] is None
    assert "network test" in reasons["network"]
    assert "slow test" in reasons["slow"]
    assert "over 1 s" in reasons["over_one_second"]


def test_nightly_run_keeps_every_test(monkeypatch):
    assert set(_collect(monkeypatch, nightly=True).values()) == {None}


def test_fast_gate_wins_over_nightly(monkeypatch):
    assert _collect(monkeypatch, fast_gate=True, nightly=True) == _collect(
        monkeypatch, fast_gate=True
    )
