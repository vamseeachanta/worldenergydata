"""Optional metocean-api adapter: NORA3 and NorKyst800 only (#1315).

The backend is LGPL and optional. Offline tests replace it with a stub
module; the two ``network`` tests fetch one small sample per dataset.
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import os
import subprocess
import sys
import types

import numpy as np
import pandas as pd
import pytest

from worldenergydata.metocean.clients import metocean_api_adapter as adapter
from worldenergydata.metocean.exceptions import ValidationError


class _StubSeries:
    calls: list[dict] = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.data = None

    def import_data(self, save_csv=True, save_nc=False, use_cache=False):
        self.calls.append(dict(self.kwargs, cwd=os.getcwd(), save_csv=save_csv))
        index = pd.to_datetime(["2020-01-01T00:00", "2020-01-01T01:00"])
        self.data = pd.DataFrame({"hs": [1.5, 1.75]}, index=index)


@pytest.fixture
def stub_backend(monkeypatch):
    _StubSeries.calls = []
    ts = types.ModuleType("metocean_api.ts")
    ts.TimeSeries = _StubSeries
    monkeypatch.setitem(sys.modules, "metocean_api", types.ModuleType("metocean_api"))
    monkeypatch.setitem(sys.modules, "metocean_api.ts", ts)
    return _StubSeries.calls


def _fetch(tmp_path, **overrides):
    kwargs = dict(
        dataset="NORA3",
        lat=60.0,
        lon=4.0,
        start="2020-01-01",
        end="2020-01-01",
        variables=["hs"],
        cache_dir=tmp_path,
    )
    kwargs.update(overrides)
    return adapter.fetch_hindcast(**kwargs)


@pytest.mark.slow
def test_core_imports_without_the_extra():
    code = (
        "import sys; sys.modules['metocean_api'] = None\n"
        "import worldenergydata.metocean\n"
        "import worldenergydata.metocean.clients.metocean_api_adapter\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True)
    assert result.returncode == 0, result.stderr.decode()


def test_cache_miss_without_extra_names_the_extra(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "metocean_api", None)
    with pytest.raises(ImportError, match=r"worldenergydata-metocean\[metocean-api\]"):
        _fetch(tmp_path)


@pytest.mark.parametrize(
    ("dataset", "product"), [("NORA3", "NORA3_wave_sub"), ("NorKyst800", "NORKYST800")]
)
def test_dataset_maps_to_product_and_caches(tmp_path, stub_backend, dataset, product):
    first = _fetch(tmp_path, dataset=dataset, lat=np.float32(60.0), lon=np.int32(4))
    assert stub_backend[0]["product"] == product
    assert stub_backend[0]["lat"] == 60.0 and stub_backend[0]["lon"] == 4.0
    assert stub_backend[0]["variable"] == ["hs"]
    assert stub_backend[0]["start_time"] == stub_backend[0]["end_time"] == "2020-01-01"
    assert "depth" not in stub_backend[0]
    assert stub_backend[0]["save_csv"] is False
    assert stub_backend[0]["cwd"] == str(tmp_path.resolve())
    assert os.getcwd() != str(tmp_path.resolve())
    second = _fetch(tmp_path, dataset=dataset, lat=60.0, lon=4.0)
    assert len(stub_backend) == 1  # served from the cache
    pd.testing.assert_frame_equal(first, second, check_freq=False)
    assert second["hs"].tolist() == [1.5, 1.75]


def test_cache_hit_needs_no_backend(tmp_path, stub_backend, monkeypatch):
    _fetch(tmp_path)
    monkeypatch.setitem(sys.modules, "metocean_api", None)
    assert len(_fetch(tmp_path)) == 2


@pytest.mark.parametrize(
    "bad",
    [
        {"dataset": "NORA3_wave"},
        {"dataset": "ERA5"},
        {"dataset": None},
        {"lat": True},
        {"lon": np.bool_(False)},
        {"lat": float("nan")},
        {"lon": float("inf")},
        {"lat": None},
        {"lat": 1 + 2j},
        {"lat": "60"},
        {"lat": np.ma.masked},
        {"lat": dt.timedelta(1)},
        {"lat": np.timedelta64(60, "ns")},
        {"lon": np.timedelta64(4, "D")},
        {"lat": np.datetime64("2020-01-01")},
        {"lon": dt.datetime(2020, 1, 1)},
        {"lat": 91.0},
        {"lon": -181},
        {"start": dt.datetime(2020, 1, 1)},
        {"start": "not a date"},
        {"start": "2020-01-01T00:00"},
        {"end": "2020-13-01"},
        {"end": None},
        {"end": True},
        {"start": "2020-01-02", "end": "2020-01-01"},
        {"variables": []},
        {"variables": "hs"},
        {"variables": ["hs", ""]},
        {"variables": [True]},
        {"variables": [None]},
        {"depth": [0.0]},  # no depth selection is offered
        {"cache_dir": None},
    ],
)
def test_refuses_unsupported_input_before_any_fetch(tmp_path, stub_backend, bad):
    with pytest.raises((ValueError, TypeError, ValidationError)):
        _fetch(tmp_path, **bad)
    assert stub_backend == []


def test_empty_backend_result_is_refused_and_not_cached(tmp_path, stub_backend):
    original = _StubSeries.import_data

    def empty(self, **kwargs):
        self.data = pd.DataFrame()

    _StubSeries.import_data = empty
    try:
        with pytest.raises(ValueError, match="no data"):
            _fetch(tmp_path)
    finally:
        _StubSeries.import_data = original
    assert list(tmp_path.glob("*.csv")) == []


def _serve(days, hours=24, tz=None):
    """Stub import_data that returns hourly rows for the given days only."""

    def import_data(self, **kwargs):
        self.calls.append(dict(self.kwargs, cwd=os.getcwd()))
        index = pd.DatetimeIndex(
            [t for d in days for t in pd.date_range(d, periods=hours, freq="h")]
        )
        if tz is not None:
            index = index.tz_localize(tz)
        self.data = pd.DataFrame({"u_0.0m": np.arange(len(index), dtype=float)}, index)

    return import_data


def test_incomplete_legacy_cache_is_refetched(tmp_path, stub_backend, monkeypatch):
    days = ["2018-01-01", "2018-01-02", "2018-01-03"]
    request = dict(dataset="NorKyst800", start=days[0], end=days[-1], variables=["u"])
    monkeypatch.setattr(_StubSeries, "import_data", _serve(days))
    full = _fetch(tmp_path, **request)
    # Reproduce the CSV left by an older adapter after a one-day outage.
    path = next(tmp_path.glob("*.csv"))
    full.drop(full.loc[days[1]].index).to_csv(path)

    refreshed = _fetch(tmp_path, **request)
    assert len(refreshed) == 72
    pd.testing.assert_frame_equal(refreshed, full)
    pd.testing.assert_frame_equal(_fetch(tmp_path, **request), full)
    assert len(stub_backend) == 2


def test_missing_day_is_refused_and_not_cached(tmp_path, stub_backend, monkeypatch):
    # NorKyst800 in metocean-api 1.1.14 skips a day it cannot open and goes on.
    kwargs = dict(dataset="NorKyst800", start="2018-01-01", end="2018-01-03")
    monkeypatch.setattr(
        _StubSeries, "import_data", _serve(["2018-01-01", "2018-01-03"])
    )
    with pytest.raises(ValueError, match="2018-01-02"):
        _fetch(tmp_path, variables=["u"], **kwargs)
    assert list(tmp_path.glob("*.csv")) == []
    # After the outage the same request reaches the backend again: 3 x 24 = 72.
    monkeypatch.setattr(
        _StubSeries, "import_data", _serve(["2018-01-01", "2018-01-02", "2018-01-03"])
    )
    full = _fetch(tmp_path, variables=["u"], **kwargs)
    assert len(full) == 72 and len(stub_backend) == 2
    assert len(list(tmp_path.glob("*.csv"))) == 1


@pytest.mark.parametrize(
    "days",
    [
        ["2018-01-02", "2018-01-03"],  # first day missing
        ["2018-01-01", "2018-01-02"],  # last day missing
        ["2017-12-31", "2018-01-04"],  # only days outside the request
    ],
)
def test_missing_first_or_last_day_is_refused(
    tmp_path, stub_backend, monkeypatch, days
):
    monkeypatch.setattr(_StubSeries, "import_data", _serve(days))
    with pytest.raises(ValueError, match="missing"):
        _fetch(tmp_path, dataset="NorKyst800", start="2018-01-01", end="2018-01-03")
    assert list(tmp_path.glob("*.csv")) == []


def test_nat_rows_do_not_count_as_a_served_day(tmp_path, stub_backend, monkeypatch):
    def import_data(self, **kwargs):
        index = pd.DatetimeIndex(["2018-01-01T00:00", pd.NaT, "2018-01-03T00:00"])
        self.data = pd.DataFrame({"u_0.0m": [0.1, np.nan, np.nan]}, index=index)

    monkeypatch.setattr(_StubSeries, "import_data", import_data)
    with pytest.raises(ValueError, match="1 requested day.*missing: 2018-01-02;"):
        _fetch(tmp_path, dataset="NorKyst800", start="2018-01-01", end="2018-01-03")
    assert list(tmp_path.glob("*.csv")) == []


def test_utc_aware_index_covering_every_day_is_accepted(
    tmp_path, stub_backend, monkeypatch
):
    monkeypatch.setattr(
        _StubSeries, "import_data", _serve(["2020-01-31", "2020-02-01"], tz="UTC")
    )
    data = _fetch(tmp_path, start="2020-01-31", end="2020-02-01")
    assert len(data) == 48  # 2 days x 24 hourly steps


_HAVE_BACKEND = importlib.util.find_spec("metocean_api") is not None


@pytest.mark.network
@pytest.mark.nightly_only
@pytest.mark.skipif(not _HAVE_BACKEND, reason="metocean-api extra not installed")
@pytest.mark.parametrize(
    ("dataset", "variables", "lat", "lon", "day"),
    [
        ("NORA3", ["hs"], 60.0, 4.0, "2020-01-01"),
        ("NorKyst800", ["temperature"], 60.0, 4.0, "2018-01-01"),
    ],
)
def test_network_small_cached_sample(tmp_path, dataset, variables, lat, lon, day):
    kwargs = dict(
        dataset=dataset,
        lat=lat,
        lon=lon,
        start=day,
        end=day,
        variables=variables,
        cache_dir=tmp_path,
    )
    first = adapter.fetch_hindcast(**kwargs)
    assert not first.empty
    assert len(list(tmp_path.glob("*.csv"))) == 1
    pd.testing.assert_frame_equal(
        first, adapter.fetch_hindcast(**kwargs), check_freq=False
    )


def test_skill_example_uses_the_adapter_datasets_only():
    import re
    from pathlib import Path

    skill = Path(__file__).resolve().parents[3] / (
        ".claude/skills/metocean-data-fetcher/SKILL.md"
    )
    text = skill.read_text(encoding="utf-8")
    assert "from metocean_api" not in text
    named = set(re.findall(r'fetch_hindcast\(\s*"(\w+)"', text))
    assert named == set(adapter.DATASETS)
