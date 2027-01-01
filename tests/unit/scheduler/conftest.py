"""Filesystem fixtures for scheduler routing tests."""

from pathlib import Path

import pytest


@pytest.fixture
def external_storage(tmp_path, monkeypatch):
    """Keep the fixture's own checkouts visible even when pytest runs under Git."""
    exists = Path.exists
    ancestors = set(tmp_path.parents)
    monkeypatch.setattr(
        Path,
        "exists",
        lambda p: False if p.name == ".git" and p.parent in ancestors else exists(p),
    )
    return tmp_path
