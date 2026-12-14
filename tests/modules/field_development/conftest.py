import pytest


@pytest.fixture
def missing_private_data(tmp_path, monkeypatch):
    """Exercise unavailable-data behavior even on a machine with the catalog."""
    monkeypatch.setenv("WORLDENERGYDATA_OFFSHORE_ASSETS_DIR", str(tmp_path / "absent"))
