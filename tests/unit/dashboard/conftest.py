"""Dashboard tests run without the BSEE/FieldEcon data files, so they opt in to
the labelled synthetic sample data explicitly. Tests of the strict default
remove the setting with ``monkeypatch.delenv``."""

import pytest


@pytest.fixture(autouse=True)
def _dashboard_synthetic_opt_in(monkeypatch):
    from worldenergydata.dashboard.data_loader import SYNTHETIC_ENV_VAR

    monkeypatch.setenv(SYNTHETIC_ENV_VAR, "1")
