"""Offline tests for worldenergydata.metocean.open_catalogue (no network)."""

import gzip
import json
from urllib.parse import unquote

import pandas as pd
import pytest

from worldenergydata.metocean import open_catalogue as oc
from worldenergydata.metocean.source_register import load_register


class FakeResponse:
    def __init__(self, content=b"", text=None, status=200):
        self.content = content
        self.text = text if text is not None else content.decode("utf-8", "replace")
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeHttp:
    def __init__(self, response):
        self.response = response
        self.urls = []

    def get(self, url):
        self.urls.append(url)
        return self.response


STDMET = """#YY  MM DD hh mm WDIR WSPD GST  WVHT   DPD   APD MWD   PRES  ATMP  WTMP  DEWP  VIS PTDY  TIDE
#yr  mo dy hr mn degT m/s  m/s     m   sec   sec degT   hPa  degC  degC  degC  nmi  hPa    ft
2023 01 01 00 00 150  5.0  6.0  1.20  7.00  5.10 140 1015.0  22.0  24.0  18.0 99.0 99.00 99.00
2023 01 01 01 00 150  5.0  6.0 99.00 99.00 99.00 999 1015.0  22.0  24.0  18.0 99.0 99.00 99.00
2023 02 01 00 00 150  5.0  6.0  0.80  6.00  4.00 140 1015.0  22.0  24.0  18.0 99.0 99.00 99.00
"""


def test_every_source_is_complete_and_unique():
    ids = [s.id for s in oc.SOURCES]
    assert len(ids) == len(set(ids))
    for s in oc.SOURCES:
        assert s.kind in oc.KINDS, s.id
        assert s.access in oc.ACCESS, s.id
        for url in (s.licence_url, s.docs_url):
            assert url.startswith("https://"), s.id
        assert s.licence and s.period and s.coverage and s.example, s.id
        if s.access == "free_account":
            assert s.credentials_env, s.id
        else:
            assert not s.credentials_env, s.id


def test_examples_compile_and_name_real_helpers():
    for s in oc.SOURCES:
        compile(s.example, f"<example {s.id}>", "exec")
        if s.helper and " " not in s.helper:
            assert hasattr(oc, s.helper), s.id


def test_register_ids_exist_in_the_audited_register():
    register = {row["id"] for row in load_register()["sources"]}
    for s in oc.SOURCES:
        if s.register_id:
            assert s.register_id in register, s.id


def test_history_eras_cover_ships_buoys_satellites_hindcasts_reanalysis():
    eras = {s.era for s in oc.SOURCES}
    for era in ("Ship logbooks and voluntary observing ships", "Moored buoys",
                "Satellite altimetry", "Hindcasts", "Reanalysis"):
        assert era in eras


def test_no_secrets_in_catalogue_json():
    text = oc.catalogue_json()
    data = json.loads(text)
    assert data["checked_on"] == oc.CHECKED_ON
    assert len(data["sources"]) == len(oc.SOURCES)
    assert len(data["codes"]) == len(oc.CODES)
    lowered = text.lower()
    for marker in ("api_key=", "password=", "token="):
        assert marker not in lowered


def test_filters():
    assert all(s.kind == "reanalysis" for s in oc.list_sources("reanalysis"))
    keyless = oc.list_sources(keyless=True)
    assert keyless and all(s.access == "keyless" for s in keyless)
    assert {s.id for s in oc.list_sources(keyless=False)} >= {"era5", "cmems_waverys"}
    with pytest.raises(ValueError):
        oc.list_sources("nonsense")
    assert oc.get_source("era5").licence.startswith("CC-BY-4.0")
    with pytest.raises(ValueError):
        oc.get_source("nonsense")
    assert {c.role for c in oc.list_codes()} == {"wave model", "analysis library", "data access"}
    assert all(c.licence for c in oc.CODES)


def test_parse_ndbc_stdmet_text_maps_sentinels_to_nan():
    df = oc.parse_ndbc_stdmet_text(STDMET)
    assert len(df) == 3
    assert str(df.index.tz) == "UTC"
    assert df["hs"].iloc[0] == pytest.approx(1.2)
    assert pd.isna(df["hs"].iloc[1]) and pd.isna(df["mwd"].iloc[1])


def test_fetch_ndbc_stdmet_gzip_and_url():
    http = FakeHttp(FakeResponse(gzip.compress(STDMET.encode())))
    df = oc.fetch_ndbc_stdmet("42001", 2023, http=http)
    assert http.urls == ["https://www.ndbc.noaa.gov/data/historical/stdmet/42001h2023.txt.gz"]
    assert df["hs"].dropna().tolist() == [1.2, 0.8]
    with pytest.raises(ValueError):
        oc.fetch_ndbc_stdmet("../x", 2023, http=http)


def test_ww3_url_converts_longitude_and_validates():
    url = unquote(oc.ww3_point_url(26.0, -89.5, "2023-01-01", "2023-01-02", ["Thgt"]))
    assert url.startswith(oc.WW3_ERDDAP + ".csv?Thgt[")
    assert "(270.5)" in url and "(26.0)" in url
    assert "(2023-01-01T00:00:00Z):1:(2023-01-02T00:00:00Z)" in url
    with pytest.raises(ValueError):
        oc.ww3_point_url(80.0, 0.0, "2023-01-01", "2023-01-02")
    with pytest.raises(ValueError):
        oc.ww3_point_url(0.0, 0.0, "2023-01-01", "2023-01-02", ["bogus"])


def test_fetch_ww3_point_parses_erddap_csv():
    csv = (
        "time,depth,latitude,longitude,Thgt,Tper,Tdir\n"
        "UTC,m,degrees_north,degrees_east,meters,second,degrees\n"
        "2023-01-01T00:00:00Z,0.0,26.0,270.5,1.25,8.0,120.0\n"
        "2023-01-01T01:00:00Z,0.0,26.0,270.5,1.21,8.1,121.0\n"
    )
    df = oc.fetch_ww3_point(26.0, -89.5, "2023-01-01", "2023-01-01T01:00", http=FakeHttp(FakeResponse(csv.encode())))
    assert list(df[["hs", "tp", "dp"]].iloc[0]) == [1.25, 8.0, 120.0]
    assert str(df.index.tz) == "UTC"


def test_fetch_ww3_point_splits_long_ranges_into_chunks():
    csv = (
        "time,depth,latitude,longitude,Thgt\n"
        "UTC,m,degrees_north,degrees_east,meters\n"
        "2023-01-01T00:00:00Z,0.0,26.0,270.5,1.0\n"
    )
    http = FakeHttp(FakeResponse(csv.encode()))
    df = oc.fetch_ww3_point(26.0, -89.5, "2023-01-01", "2023-03-15", variables=["Thgt"], chunk_days=31, http=http)
    assert len(http.urls) == 3
    first, last = unquote(http.urls[0]), unquote(http.urls[-1])
    assert "(2023-01-01T00:00:00Z):1:(2023-01-31T23:00:00Z)" in first
    assert ":1:(2023-03-15T00:00:00Z)" in last
    assert len(df) == 1  # duplicate timestamps across chunks are dropped
    with pytest.raises(ValueError):
        oc.fetch_ww3_point(26.0, -89.5, "2023-02-01", "2023-01-01", http=http)


def test_ecmwf_open_data_url_and_index():
    url = oc.ecmwf_open_data_url("2026-12-16", run=0, step=6)
    assert url == ("https://data.ecmwf.int/forecasts/20261216/00z/ifs/0p25/wave/"
                   "20261216000000-6h-wave-fc.index")
    with pytest.raises(ValueError):
        oc.ecmwf_open_data_url("2026-12-16", run=3)
    body = '{"param": "swh", "_offset": 0, "_length": 10}\n{"param": "mwp", "_offset": 10, "_length": 5}\n'
    rows = oc.ecmwf_open_data_index("2026-12-16", http=FakeHttp(FakeResponse(body.encode())))
    assert [r["param"] for r in rows] == ["swh", "mwp"]


def test_ncep_hindcast_url_range():
    assert oc.ncep_ww3_hindcast_url(2008, 9) == (
        "https://polar.ncep.noaa.gov/waves/hindcasts/multi_1/200809/gribs/multi_1.glo_30m.hs.200809.grb2")
    for bad in ((2005, 1), (2019, 6), (2010, 13)):
        with pytest.raises(ValueError):
            oc.ncep_ww3_hindcast_url(*bad)
    with pytest.raises(ValueError):
        oc.ncep_ww3_hindcast_url(2008, 9, field="sst")


def test_era5_request_shape():
    req = oc.era5_point_request(27.0, 270.0, years=[2023], months=[1, 2])
    assert req["area"] == [27.5, -90.5, 26.5, -89.5]  # N, W, S, E with lon wrapped
    assert req["month"] == ["01", "02"] and req["year"] == ["2023"]
    assert len(req["time"]) == 24
    assert "significant_height_of_combined_wind_waves_and_swell" in req["variable"]


def test_cmems_selection_shape():
    sel = oc.cmems_wave_selection(27.0, -90.0, "2023-01-01", "2023-01-31")
    assert sel["dataset_id"] == "cmems_mod_glo_wav_my_0.2deg_PT3H-i"
    assert sel["start_datetime"] == "2023-01-01T00:00:00Z"
    assert sel["minimum_latitude"] == pytest.approx(26.8)


def test_account_fetchers_need_environment(monkeypatch):
    from worldenergydata.metocean.clients.copernicus_clients import CredentialsRequired

    for name in ("CDSAPI_KEY", "COPERNICUSMARINE_SERVICE_USERNAME", "COPERNICUSMARINE_SERVICE_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(CredentialsRequired):
        oc.fetch_era5(oc.era5_point_request(27, -90, years=[2023]), "x.nc")
    with pytest.raises(CredentialsRequired):
        oc.fetch_cmems(oc.cmems_wave_selection(27, -90, "2023-01-01", "2023-01-02"))


def test_monthly_workability_and_compare_series():
    idx = pd.date_range("2023-01-01", periods=4, freq="h", tz="UTC").append(
        pd.date_range("2023-02-01", periods=2, freq="h", tz="UTC"))
    hs = pd.Series([0.5, 1.0, 2.0, None, 3.0, 0.4], index=idx)
    table = oc.monthly_workability(hs, 1.0)
    assert table.loc[1, "valid_hours"] == 3
    assert table.loc[1, "share_below"] == pytest.approx(2 / 3)
    assert table.loc[2, "share_below"] == pytest.approx(0.5)

    model = hs.fillna(1.0) + 0.1
    stats = oc.compare_series(hs, model)
    assert stats["pairs"] == 5
    assert stats["bias"] == pytest.approx(0.1)
    assert stats["rmse"] == pytest.approx(0.1)
    assert stats["correlation"] == pytest.approx(1.0)
    with pytest.raises(ValueError):
        oc.compare_series(hs, pd.Series([1.0], index=pd.DatetimeIndex(["2030-01-01"], tz="UTC")))
