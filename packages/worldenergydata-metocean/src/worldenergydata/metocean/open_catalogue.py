# ABOUTME: Reader-facing catalogue of open metocean data sources and open-source codes.
# ABOUTME: Each source records licence, coverage, access and a runnable example; keyless fetch helpers.
"""Open metocean source catalogue and fetch helpers.

This module is the "tap in" point for the article *Metocean data: a short
history, the open sources and the open codes*. It answers three questions
for a site engineer:

1. Which open metocean datasets exist, what do they cover, under what
   licence, and do I need an account?  -> :data:`SOURCES`, :func:`list_sources`
2. Which open-source codes read, model or analyse them?  -> :data:`CODES`
3. How do I pull a record into pandas now?  -> the ``fetch_*`` helpers.

Keyless helpers (no account, no key):

* :func:`fetch_ndbc_stdmet` - NOAA NDBC buoy yearly standard meteorological
  archive, parsed with the package's existing stdmet line parser.
* :func:`fetch_ww3_point` - WAVEWATCH III global model archive (PacIOOS
  ERDDAP, 0.5 degree, hourly, 2017 onward) at one grid point.
* :func:`ecmwf_open_data_index` - ECMWF open-data forecast index (CC-BY-4.0),
  which lists each GRIB field and its byte range; decoding the GRIB is left
  to ``cfgrib``/``xarray`` or ``ecmwf-opendata``.
* :func:`ncep_ww3_hindcast_url` - URL builder for the NOAA NCEP WAVEWATCH III
  hindcast GRIB2 archive.

Account sources reuse the existing adapters in
:mod:`worldenergydata.metocean.clients.copernicus_clients`, which read
credentials only from environment variables. This module never stores or
logs credentials; build the request with :func:`era5_point_request` or
:func:`cmems_wave_selection` and pass it to :func:`fetch_era5` or
:func:`fetch_cmems`.

Licence and coverage statements were checked against the publisher pages
listed in each entry on 2026-12-17. They are a summary, not legal advice;
read the linked terms before redistributing data.

Relationship to :mod:`worldenergydata.metocean.source_register`: the register
is the audited inventory that gates the automated update workflow. This
catalogue is broader and reader-facing; where a source is also in the
register, ``register_id`` names the register row.
"""

from __future__ import annotations

import gzip
import io
import json
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from typing import Any

import pandas as pd

from worldenergydata.metocean.ndbc_analysis import parse_stdmet_line

CHECKED_ON = "2026-12-17"

KINDS = (
    "ship_observations",
    "buoy_observations",
    "satellite",
    "reanalysis",
    "hindcast",
    "forecast_archive",
    "storm_track",
    "aggregator",
)
ACCESS = ("keyless", "free_account")

NDBC_STDMET_URL = (
    "https://www.ndbc.noaa.gov/data/historical/stdmet/{station}h{year}.txt.gz"
)
WW3_ERDDAP = "https://pae-paha.pacioos.hawaii.edu/erddap/griddap/ww3_global"
WW3_VARIABLES = {"Thgt": "hs", "Tper": "tp", "Tdir": "dp"}
ECMWF_OPEN_DATA = "https://data.ecmwf.int/forecasts"
NCEP_HINDCAST = "https://polar.ncep.noaa.gov/waves/hindcasts"
NCEP_HINDCAST_GRIDS = ("glo_30m",)
NCEP_HINDCAST_FIELDS = ("hs", "tp", "dp", "wind")

USER_AGENT = "worldenergydata-metocean-open-catalogue"


@dataclass(frozen=True)
class OpenSource:
    """One open metocean dataset.

    Attributes:
        id: Stable identifier used by :func:`get_source`.
        name: Common name.
        publisher: Organisation that publishes the data.
        kind: One of :data:`KINDS`.
        era: Where the source sits in the history of metocean data.
        period: Time coverage as published, e.g. ``"1940 to present"``.
        coverage: Spatial coverage and resolution.
        variables: Main wave, wind and current variables.
        licence: Short licence statement.
        licence_url: Publisher page that states the licence or terms.
        access: ``"keyless"`` or ``"free_account"``.
        credentials_env: Environment variable names an account source needs.
        docs_url: Publisher documentation.
        good_for: What an offshore engineer would use it for.
        caveats: What to check before relying on it.
        helper: Name of the fetch helper in this module, if any.
        example: Short runnable Python example.
        register_id: Matching row in ``data/source_register.json``, if any.
    """

    id: str
    name: str
    publisher: str
    kind: str
    era: str
    period: str
    coverage: str
    variables: tuple[str, ...]
    licence: str
    licence_url: str
    access: str
    docs_url: str
    good_for: str
    caveats: str
    example: str
    credentials_env: tuple[str, ...] = ()
    helper: str | None = None
    register_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable dict."""
        out = asdict(self)
        out["variables"] = list(self.variables)
        out["credentials_env"] = list(self.credentials_env)
        return out


@dataclass(frozen=True)
class OpenCode:
    """One open-source code that reads, models or analyses metocean data."""

    name: str
    role: str  # "wave model", "analysis library", "data access"
    language: str
    licence: str
    url: str
    good_for: str
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


SOURCES: tuple[OpenSource, ...] = (
    OpenSource(
        id="icoads",
        name="ICOADS (International Comprehensive Ocean-Atmosphere Data Set)",
        publisher="NOAA NCEI with NCAR and partners",
        kind="ship_observations",
        era="Ship logbooks and voluntary observing ships",
        period="1662 to present",
        coverage="Global ocean, irregular; dense on shipping lanes; 2x2 degree monthly summaries",
        variables=("visual wave height and period", "wind", "sea level pressure", "sea surface temperature"),
        licence="US Government data, free to use without restriction",
        licence_url="https://icoads.noaa.gov/",
        access="keyless",
        docs_url="https://icoads.noaa.gov/",
        good_for="Long-term context, ship-route climate and the history behind every reanalysis, which assimilates it",
        caveats="Visual wave estimates are subjective and biased toward fair weather and shipping lanes; not a site design basis",
        example=(
            "# Monthly files are listed at\n"
            "# https://www.ncei.noaa.gov/data/international-comprehensive-ocean-atmosphere/v3/archive/\n"
            "from worldenergydata.metocean.open_catalogue import get_source\n"
            "print(get_source('icoads').docs_url)"
        ),
    ),
    OpenSource(
        id="ndbc_stdmet",
        name="NOAA NDBC moored buoys, standard meteorological archive",
        publisher="NOAA National Data Buoy Center",
        kind="buoy_observations",
        era="Moored buoys",
        period="1970s to present (station dependent)",
        coverage="US coasts, Gulf of Mexico, Caribbean, Pacific and Atlantic stations; point records, mostly hourly",
        variables=("hs", "dominant period", "average period", "mean wave direction", "wind speed and direction", "pressure"),
        licence="US Government work, public domain",
        licence_url="https://www.weather.gov/disclaimer",
        access="keyless",
        docs_url="https://www.ndbc.noaa.gov/faq/measdes.shtml",
        good_for="Measured Hs and Tp at a point: weather-window replay, persistence, model validation",
        caveats="Gaps, station moves and sensor changes; hourly Hs is a 20-minute record; check the station history page",
        helper="fetch_ndbc_stdmet",
        register_id="ndbc_archive",
        example=(
            "from worldenergydata.metocean.open_catalogue import fetch_ndbc_stdmet\n"
            "df = fetch_ndbc_stdmet('42001', 2023)\n"
            "print(df['hs'].describe())"
        ),
    ),
    OpenSource(
        id="ndbc_industry_currents",
        name="Gulf of Mexico industry ADCP current profiles",
        publisher="NOAA NDBC, from data collected by oil and gas operators",
        kind="buoy_observations",
        era="Moored buoys",
        period="Platform dependent; records start and stop with each platform or rig",
        coverage="Northern Gulf of Mexico (Gulf of America on current NOAA pages) production platforms and drilling rigs; current profiles",
        variables=("current speed and direction by depth",),
        licence="US Government distribution, public domain",
        licence_url="https://www.weather.gov/disclaimer",
        access="keyless",
        docs_url="https://www.ndbc.noaa.gov/adcp.shtml",
        good_for="Loop Current and eddy current profiles for riser and mooring screening in the Gulf",
        caveats="Platform records start and stop with operations; quality flags vary; the package parser is not yet enabled",
        register_id="ndbc_currents",
        example=(
            "from worldenergydata.metocean.open_catalogue import get_source\n"
            "print(get_source('ndbc_industry_currents').docs_url)"
        ),
    ),
    OpenSource(
        id="ioos_erddap",
        name="US IOOS regional ERDDAP servers (including GCOOS for the Gulf of Mexico)",
        publisher="US Integrated Ocean Observing System and its regional associations",
        kind="buoy_observations",
        era="Moored buoys",
        period="Dataset dependent",
        coverage="US regional buoys, gliders, HF radar and model output",
        variables=("waves", "currents", "wind", "water level", "temperature"),
        licence="Dataset dependent; most federal and IOOS data are free to use; read each dataset's licence attribute",
        licence_url="https://ioos.noaa.gov/data/access-ioos-data/",
        access="keyless",
        docs_url="https://erddap.ioos.us/erddap/index.html",
        good_for="One query language (ERDDAP) for many regional observation networks",
        caveats="Licence and quality control differ by dataset; read the dataset metadata",
        helper="ERDDAPClient (worldenergydata.metocean.clients)",
        example=(
            "from worldenergydata.metocean.clients import ERDDAPClient\n"
            "client = ERDDAPClient(server='gcoos')\n"
            "print(client.search_datasets('wave height').data[:3])"
        ),
    ),
    OpenSource(
        id="cmems_altimetry_swh",
        name="Copernicus Marine reprocessed satellite significant wave height (L3 along-track, L4 gridded)",
        publisher="Copernicus Marine Service",
        kind="satellite",
        era="Satellite altimetry",
        period="L3 along-track 1991 to 2023; L4 gridded 2002 to 2020 (reprocessed products)",
        coverage="Global ocean; L4 is a 2 degree daily grid",
        variables=("hs",),
        licence="Copernicus Marine Service licence: free of charge, attribution required",
        licence_url="https://marine.copernicus.eu/user-corner/service-commitments-and-licence",
        access="free_account",
        credentials_env=("COPERNICUSMARINE_SERVICE_USERNAME", "COPERNICUSMARINE_SERVICE_PASSWORD"),
        docs_url="https://data.marine.copernicus.eu/product/WAVE_GLO_PHY_SWH_L3_MY_014_005/description",
        good_for="Independent check on model Hs in open water, and extreme-wave climatology away from buoys",
        caveats="Altimeters sample a track every few days, not a time series at a site; degraded near coasts",
        helper="fetch_cmems",
        example=(
            "from worldenergydata.metocean.open_catalogue import get_source\n"
            "print(get_source('cmems_altimetry_swh').docs_url)"
        ),
    ),
    OpenSource(
        id="era5",
        name="ERA5 global reanalysis",
        publisher="ECMWF for the Copernicus Climate Change Service (C3S)",
        kind="reanalysis",
        era="Reanalysis",
        period="1940 to present, hourly (about five days behind real time)",
        coverage="Global; atmosphere 0.25 degree, ocean waves 0.5 degree",
        variables=("hs", "peak period", "mean wave direction", "10 m wind", "swell and wind-sea partitions"),
        licence="CC-BY-4.0 (attribute Copernicus Climate Change Service)",
        licence_url="https://cds.climate.copernicus.eu/api/catalogue/v1/collections/reanalysis-era5-single-levels",
        access="free_account",
        credentials_env=("CDSAPI_KEY",),
        docs_url="https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels",
        good_for="Long consistent hourly wave and wind series anywhere offshore; the usual first look before a hindcast is bought",
        caveats="0.5 degree waves smooth tropical storms and underpredict peak Hs in hurricanes; calibrate against buoys or altimetry",
        helper="fetch_era5",
        example=(
            "from worldenergydata.metocean.open_catalogue import era5_point_request, fetch_era5\n"
            "req = era5_point_request(27.0, -90.0, years=[2023], months=[1])\n"
            "fetch_era5(req, 'era5_point.nc')  # needs CDSAPI_KEY in the environment"
        ),
    ),
    OpenSource(
        id="cmems_waverys",
        name="Copernicus Marine global ocean waves reanalysis (WAVERYS)",
        publisher="Copernicus Marine Service (Mercator Ocean International)",
        kind="reanalysis",
        era="Reanalysis",
        period="1980 to present, 3-hourly",
        coverage="Global, 0.2 degree",
        variables=("hs", "peak period", "mean direction", "swell and wind-sea partitions", "Stokes drift"),
        licence="Copernicus Marine Service licence: free of charge, attribution required",
        licence_url="https://marine.copernicus.eu/user-corner/service-commitments-and-licence",
        access="free_account",
        credentials_env=("COPERNICUSMARINE_SERVICE_USERNAME", "COPERNICUSMARINE_SERVICE_PASSWORD"),
        docs_url="https://data.marine.copernicus.eu/product/GLOBAL_MULTIYEAR_WAV_001_032/description",
        good_for="Finer-grid open wave reanalysis with altimeter assimilation; swell partitions for fatigue and operability",
        caveats="3-hourly steps miss short windows; check against buoys near the site",
        helper="fetch_cmems",
        example=(
            "from worldenergydata.metocean.open_catalogue import cmems_wave_selection, fetch_cmems\n"
            "sel = cmems_wave_selection(27.0, -90.0, '2023-01-01', '2023-01-31')\n"
            "fetch_cmems(sel)  # needs COPERNICUSMARINE_SERVICE_USERNAME and _PASSWORD"
        ),
    ),
    OpenSource(
        id="ncep_ww3_hindcast",
        name="NOAA NCEP WAVEWATCH III hindcasts (NOPP phase 1 and 2; multi_1 production)",
        publisher="NOAA NCEP Environmental Modeling Center",
        kind="hindcast",
        era="Hindcasts",
        period="Phase 2 (CFSR winds) 1979 to 2009; multi_1 production archive February 2005 to May 2019",
        coverage="Global 0.5 degree with nested regional grids; GRIB2 monthly files",
        variables=("hs", "peak period", "peak direction", "wind", "spectral partitions at points"),
        licence="US Government work, public domain",
        licence_url="https://www.weather.gov/disclaimer",
        access="keyless",
        docs_url="https://polar.ncep.noaa.gov/waves/hindcasts/",
        good_for="Open 30-year wave hindcast with documented model physics, for extremes and long-term statistics",
        caveats="GRIB2 needs eccodes or cfgrib; ended 2009 (phase 2) and 2019 (multi_1); no data assimilation",
        helper="ncep_ww3_hindcast_url",
        register_id="ncep_wave_hindcast",
        example=(
            "from worldenergydata.metocean.open_catalogue import ncep_ww3_hindcast_url\n"
            "print(ncep_ww3_hindcast_url(2008, 9, field='hs'))  # Hurricane Ike month"
        ),
    ),
    OpenSource(
        id="ww3_pacioos",
        name="WAVEWATCH III global wave model archive (PacIOOS ERDDAP)",
        publisher="University of Hawaii / PacIOOS with NOAA NCEP",
        kind="forecast_archive",
        era="Hindcasts",
        period="January 2017 to present, hourly, plus a 7-day forecast",
        coverage="Global 0.5 degree, latitude 77.5 S to 77.5 N, GFS winds",
        variables=("hs", "peak period", "peak direction", "swell and wind-sea partitions"),
        licence="Free to use and redistribute; not intended for legal use; no warranty (dataset licence attribute)",
        licence_url=WW3_ERDDAP + ".das",
        access="keyless",
        docs_url=WW3_ERDDAP + ".html",
        good_for="Keyless hourly model series at any offshore point since 2017; quick model-against-buoy checks",
        caveats="Analysis-plus-forecast archive, not a reanalysis; 0.5 degree misses small storms and coastal effects",
        helper="fetch_ww3_point",
        example=(
            "from worldenergydata.metocean.open_catalogue import fetch_ww3_point\n"
            "df = fetch_ww3_point(26.0, -89.5, '2023-01-01', '2023-01-07')\n"
            "print(df.head())"
        ),
    ),
    OpenSource(
        id="ecmwf_open_data",
        name="ECMWF open data (IFS and AIFS real-time forecasts)",
        publisher="ECMWF",
        kind="forecast_archive",
        era="Forecasts",
        period="Rolling archive of the most recent runs on data.ecmwf.int; older runs on cloud mirrors",
        coverage="Global 0.25 degree; wave stream includes Hs, periods and directions",
        variables=("hs", "mean and peak period", "mean direction", "10 m wind"),
        licence="CC-BY-4.0",
        licence_url="https://www.ecmwf.int/en/forecasts/datasets/open-data",
        access="keyless",
        docs_url="https://www.ecmwf.int/en/forecasts/datasets/open-data",
        good_for="Operational go/no-go look-ahead and forecast-skill studies with free global wave forecasts",
        caveats="Forecast, not hindcast; GRIB2 needs cfgrib or ecmwf-opendata to decode; only recent days on the main server",
        helper="ecmwf_open_data_index",
        example=(
            "from worldenergydata.metocean.open_catalogue import ecmwf_open_data_index\n"
            "rows = ecmwf_open_data_index('2026-12-16', run=0, step=0, stream='wave')\n"
            "print([r['param'] for r in rows])"
        ),
    ),
    OpenSource(
        id="nhc_hurdat2",
        name="HURDAT2 Atlantic and Northeast Pacific hurricane best tracks",
        publisher="NOAA National Hurricane Center",
        kind="storm_track",
        era="Reanalysis",
        period="Atlantic 1851 to present; Northeast Pacific 1949 to present",
        coverage="6-hourly storm centre, intensity and wind radii",
        variables=("storm position", "maximum sustained wind", "central pressure", "wind radii"),
        licence="US Government work, public domain",
        licence_url="https://www.weather.gov/disclaimer",
        access="keyless",
        docs_url="https://www.nhc.noaa.gov/data/hurdat/",
        good_for="Storm selection and parametric hurricane modelling where gridded reanalysis smooths the peak",
        caveats="Track and intensity only; waves need a parametric or numerical model",
        register_id="nhc_best_track",
        example=(
            "from worldenergydata.metocean.open_catalogue import get_source\n"
            "print(get_source('nhc_hurdat2').docs_url)"
        ),
    ),
    OpenSource(
        id="open_meteo_marine",
        name="Open-Meteo Marine Weather API",
        publisher="Open-Meteo",
        kind="aggregator",
        era="Forecasts",
        period="Forecast plus historical series rebuilt from public model archives",
        coverage="Global; resolution depends on the underlying model",
        variables=("hs", "wave period and direction", "swell and wind-wave partitions", "currents"),
        licence="Data CC-BY-4.0; free API for non-commercial use only (under 10,000 calls a day); commercial use needs a subscription",
        licence_url="https://open-meteo.com/en/terms",
        access="keyless",
        docs_url="https://open-meteo.com/en/docs/marine-weather-api",
        good_for="Fast JSON prototype of a site's wave series before going to the primary source",
        caveats="Not a primary source; commercial use is not free; cite the underlying model",
        helper="OpenMeteoClient (worldenergydata.metocean.clients)",
        example=(
            "# Non-commercial use only on the free tier.\n"
            "from worldenergydata.metocean.clients import OpenMeteoClient\n"
            "print(OpenMeteoClient)"
        ),
    ),
)


CODES: tuple[OpenCode, ...] = (
    OpenCode(
        name="WAVEWATCH III",
        role="wave model",
        language="Fortran",
        licence="LGPL-3.0",
        url="https://github.com/NOAA-EMC/WW3",
        good_for="Global and regional spectral wave hindcasts and forecasts; the model behind NOAA's operational waves",
        notes="Needs wind forcing and bathymetry; running it is a project, reading its output is not",
    ),
    OpenCode(
        name="SWAN",
        role="wave model",
        language="Fortran",
        licence="GPL",
        url="https://swanmodel.sourceforge.io/",
        good_for="Nearshore and shelf wave transformation: refraction, shoaling, depth-induced breaking",
        notes="Usually nested inside a global WAVEWATCH III or ERA5 boundary",
    ),
    OpenCode(
        name="WAFO (and pywafo)",
        role="analysis library",
        language="MATLAB and Python",
        licence="GPL",
        url="https://github.com/wafo-project/pywafo",
        good_for="Wave statistics, spectra, crossing and fatigue analysis from time series",
        notes="The classic Lund University toolbox; strong on theory, slower to install",
    ),
    OpenCode(
        name="wavespectra",
        role="analysis library",
        language="Python (xarray)",
        licence="MIT",
        url="https://github.com/wavespectra/wavespectra",
        good_for="Reading, partitioning and integrating directional spectra from WAVEWATCH III, SWAN, ERA5 and buoys",
    ),
    OpenCode(
        name="MHKiT-Python",
        role="analysis library",
        language="Python",
        licence="BSD-3-Clause",
        url="https://github.com/MHKiT-Software/MHKiT-Python",
        good_for="NDBC and CDIP download, wave resource statistics, environmental contours and extreme values",
        notes="Built for marine energy; its wave and loads modules transfer well to offshore engineering",
    ),
    OpenCode(
        name="metocean-stats",
        role="analysis library",
        language="Python",
        licence="MIT",
        url="https://github.com/MET-OM/metocean-stats",
        good_for="Return values, joint Hs-Tp distributions, weather windows and report tables",
        notes="worldenergydata.metocean pins and wraps version 1.1.9",
    ),
    OpenCode(
        name="metocean-api",
        role="data access",
        language="Python",
        licence="LGPL-2.1",
        url="https://github.com/MET-OM/metocean-api",
        good_for="Point extraction from Norwegian hindcasts (NORA3, NORAC) and ERA5",
    ),
    OpenCode(
        name="pyextremes",
        role="analysis library",
        language="Python",
        licence="MIT",
        url="https://github.com/georgebv/pyextremes",
        good_for="Annual-maxima and peaks-over-threshold extreme value analysis with confidence intervals",
    ),
    OpenCode(
        name="virocon",
        role="analysis library",
        language="Python",
        licence="MIT",
        url="https://github.com/virocon-organization/virocon",
        good_for="Joint distributions and environmental contours (IFORM, ISORM, highest density)",
    ),
    OpenCode(
        name="xarray with cfgrib",
        role="data access",
        language="Python",
        licence="Apache-2.0",
        url="https://github.com/pydata/xarray",
        good_for="Labelled multi-dimensional arrays for NetCDF and GRIB model output (cfgrib reads GRIB)",
    ),
    OpenCode(
        name="cdsapi",
        role="data access",
        language="Python",
        licence="Apache-2.0",
        url="https://github.com/ecmwf/cdsapi",
        good_for="Scripted ERA5 downloads from the Copernicus Climate Data Store",
    ),
    OpenCode(
        name="copernicusmarine toolbox",
        role="data access",
        language="Python",
        licence="EUPL-1.2",
        url="https://github.com/mercator-ocean/copernicus-marine-toolbox",
        good_for="Subsetting Copernicus Marine reanalyses and satellite products by box and time",
    ),
    OpenCode(
        name="ecmwf-opendata",
        role="data access",
        language="Python",
        licence="Apache-2.0",
        url="https://github.com/ecmwf/ecmwf-opendata",
        good_for="Downloading ECMWF open forecast fields by parameter and step",
    ),
    OpenCode(
        name="erddapy",
        role="data access",
        language="Python",
        licence="BSD-3-Clause",
        url="https://github.com/ioos/erddapy",
        good_for="Building ERDDAP queries for IOOS, NOAA and other ERDDAP servers",
    ),
)


# ---------------------------------------------------------------------------
# Catalogue queries
# ---------------------------------------------------------------------------


def list_sources(
    kind: str | None = None, *, keyless: bool | None = None
) -> list[OpenSource]:
    """Return catalogue sources, optionally filtered by kind and access.

    Args:
        kind: One of :data:`KINDS`, or None for all.
        keyless: True for sources needing no account, False for account
            sources, None for both.
    """
    if kind is not None and kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    out = [s for s in SOURCES if kind is None or s.kind == kind]
    if keyless is not None:
        out = [s for s in out if (s.access == "keyless") is keyless]
    return out


def get_source(identifier: str) -> OpenSource:
    """Return one source by id; raise ValueError for an unknown id."""
    for source in SOURCES:
        if source.id == identifier:
            return source
    raise ValueError(f"Unknown open metocean source: {identifier}")


def list_codes(role: str | None = None) -> list[OpenCode]:
    """Return open-source codes, optionally filtered by role."""
    return [c for c in CODES if role is None or c.role == role]


def catalogue_json(indent: int = 2) -> str:
    """Return the whole catalogue as JSON, for docs and web pages."""
    return json.dumps(
        {
            "checked_on": CHECKED_ON,
            "sources": [s.to_dict() for s in SOURCES],
            "codes": [c.to_dict() for c in CODES],
        },
        indent=indent,
    )


# ---------------------------------------------------------------------------
# Keyless fetch helpers
# ---------------------------------------------------------------------------


def _client(http: Any | None) -> Any:
    if http is not None:
        return http
    import httpx

    return httpx.Client(
        timeout=120.0, follow_redirects=True, headers={"User-Agent": USER_AGENT}
    )


def parse_ndbc_stdmet_text(text: str) -> pd.DataFrame:
    """Parse NDBC standard meteorological text into a time-indexed DataFrame.

    Uses :func:`worldenergydata.metocean.ndbc_analysis.parse_stdmet_line`,
    so missing-value sentinels (99.0, 999, 9999) become NaN. Times are UTC.
    Columns: ``hs`` (m), ``dpd`` and ``apd`` (s), ``mwd`` (deg, from),
    ``wdir`` (deg), ``wspd`` and ``gst`` (m/s), ``pres`` (hPa), and the rest
    of the stdmet columns.
    """
    rows = [r for r in map(parse_stdmet_line, text.splitlines()) if r is not None]
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df["time"] = pd.to_datetime(df.pop("observation_time"), utc=True)
    return df.set_index("time").sort_index().astype(float)


def fetch_ndbc_stdmet(station: str, year: int, *, http: Any | None = None) -> pd.DataFrame:
    """Download one year of NDBC standard meteorological data.

    Keyless; public domain. Source:
    ``https://www.ndbc.noaa.gov/data/historical/stdmet/{station}h{year}.txt.gz``.
    The current year is not in the yearly archive; NDBC publishes it as
    monthly files until the year is closed.

    Args:
        station: NDBC station id, e.g. ``"42001"``.
        year: Calendar year of a closed yearly archive file.
        http: Optional ``httpx.Client``-like object (for tests or proxies).

    Returns:
        DataFrame indexed by UTC time (see :func:`parse_ndbc_stdmet_text`).
    """
    station = station.strip().lower()
    if not station.isalnum():
        raise ValueError("station must be an NDBC station id")
    url = NDBC_STDMET_URL.format(station=station, year=int(year))
    client = _client(http)
    response = client.get(url)
    response.raise_for_status()
    raw = response.content
    text = gzip.decompress(raw).decode("utf-8", "replace") if raw[:2] == b"\x1f\x8b" else raw.decode("utf-8", "replace")
    return parse_ndbc_stdmet_text(text)


def _iso(value: str | date | datetime) -> str:
    if isinstance(value, pd.Timestamp):
        value = value.to_pydatetime()
    if isinstance(value, datetime):
        value = value.astimezone(timezone.utc) if value.tzinfo else value
        return value.strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(value, date):
        return value.strftime("%Y-%m-%dT00:00:00Z")
    ts = pd.Timestamp(value)
    ts = ts.tz_convert("UTC") if ts.tzinfo else ts
    return ts.strftime("%Y-%m-%dT%H:%M:%SZ")


def ww3_point_url(
    lat: float,
    lon: float,
    start: str | date | datetime,
    end: str | date | datetime,
    variables: Iterable[str] = ("Thgt", "Tper", "Tdir"),
) -> str:
    """Build the ERDDAP CSV URL for a WAVEWATCH III point series.

    Longitude may be given in -180..180; the dataset uses 0..360. ERDDAP
    snaps the request to the nearest 0.5 degree grid node.
    """
    if not -77.5 <= lat <= 77.5:
        raise ValueError("WAVEWATCH III global grid covers latitude 77.5 S to 77.5 N")
    variables = tuple(variables)
    unknown = set(variables) - set(WW3_VARIABLES)
    if unknown or not variables:
        raise ValueError(f"variables must be from {sorted(WW3_VARIABLES)}")
    lon360 = lon % 360.0
    t0, t1 = _iso(start), _iso(end)
    sel = f"[({t0}):1:({t1})][(0.0)][({lat})][({lon360})]"
    query = ",".join(f"{v}{sel}" for v in variables)
    from urllib.parse import quote

    return f"{WW3_ERDDAP}.csv?{quote(query, safe='(),:')}"


def parse_erddap_csv(text: str) -> pd.DataFrame:
    """Parse an ERDDAP griddap CSV (header row, units row, data rows)."""
    df = pd.read_csv(io.StringIO(text), skiprows=[1])
    df["time"] = pd.to_datetime(df["time"], utc=True)
    df = df.set_index("time").sort_index()
    return df.rename(columns=WW3_VARIABLES)


def fetch_ww3_point(
    lat: float,
    lon: float,
    start: str | date | datetime,
    end: str | date | datetime,
    *,
    variables: Iterable[str] = ("Thgt", "Tper", "Tdir"),
    chunk_days: int = 31,
    http: Any | None = None,
) -> pd.DataFrame:
    """Fetch an hourly WAVEWATCH III series at the grid node nearest (lat, lon).

    Keyless. Columns ``hs`` (m), ``tp`` (s), ``dp`` (deg, from) plus the
    snapped ``latitude`` and ``longitude`` (0..360). The server is slow on
    long ranges, so the request is split into chunks of at most
    ``chunk_days`` days and the pieces are joined.
    """
    client = _client(http)
    t0 = pd.Timestamp(_iso(start))
    t1 = pd.Timestamp(_iso(end))
    if t1 < t0:
        raise ValueError("end must not be before start")
    frames = []
    edge = t0
    while edge <= t1:
        stop = min(edge + pd.Timedelta(days=chunk_days) - pd.Timedelta(hours=1), t1)
        response = client.get(ww3_point_url(lat, lon, edge, stop, variables))
        response.raise_for_status()
        frames.append(parse_erddap_csv(response.text))
        edge = stop + pd.Timedelta(hours=1)
    df = pd.concat(frames)
    return df[~df.index.duplicated(keep="first")]


def ecmwf_open_data_url(
    day: str | date,
    *,
    run: int = 0,
    step: int = 0,
    stream: str = "wave",
    model: str = "ifs",
    resolution: str = "0p25",
    suffix: str = "index",
) -> str:
    """URL of an ECMWF open-data file (``index`` or ``grib2``).

    Example: ``.../20261216/00z/ifs/0p25/wave/20261216000000-0h-wave-fc.index``.
    """
    if run not in (0, 6, 12, 18):
        raise ValueError("run must be 0, 6, 12 or 18 UTC")
    if suffix not in ("index", "grib2"):
        raise ValueError("suffix must be 'index' or 'grib2'")
    d = pd.Timestamp(day).strftime("%Y%m%d")
    hh = f"{run:02d}"
    return (
        f"{ECMWF_OPEN_DATA}/{d}/{hh}z/{model}/{resolution}/{stream}/"
        f"{d}{hh}0000-{int(step)}h-{stream}-fc.{suffix}"
    )


def ecmwf_open_data_index(
    day: str | date,
    *,
    run: int = 0,
    step: int = 0,
    stream: str = "wave",
    http: Any | None = None,
) -> list[dict[str, Any]]:
    """Read the ECMWF open-data index for one run and step.

    Keyless, CC-BY-4.0. Each row names a GRIB field (``param``, e.g. ``swh``
    for significant wave height) with its ``_offset`` and ``_length`` in the
    matching ``.grib2`` file, so one field can be fetched with an HTTP
    ``Range`` header. Only recent days are kept on data.ecmwf.int.
    """
    client = _client(http)
    url = ecmwf_open_data_url(day, run=run, step=step, stream=stream)
    response = client.get(url)
    response.raise_for_status()
    return [json.loads(line) for line in response.text.splitlines() if line.strip()]


def ncep_ww3_hindcast_url(
    year: int, month: int, *, field: str = "hs", grid: str = "glo_30m"
) -> str:
    """URL of a NOAA NCEP multi_1 WAVEWATCH III hindcast GRIB2 file.

    Covers February 2005 to May 2019. Keyless, public domain. Decode with
    ``xarray.open_dataset(path, engine="cfgrib")``.
    """
    if field not in NCEP_HINDCAST_FIELDS:
        raise ValueError(f"field must be one of {NCEP_HINDCAST_FIELDS}")
    if grid not in NCEP_HINDCAST_GRIDS:
        raise ValueError(f"grid must be one of {NCEP_HINDCAST_GRIDS}")
    ym = int(year) * 100 + int(month)
    if not 1 <= int(month) <= 12 or not 200502 <= ym <= 201905:
        raise ValueError("multi_1 hindcast covers 2005-02 to 2019-05")
    return f"{NCEP_HINDCAST}/multi_1/{ym}/gribs/multi_1.{grid}.{field}.{ym}.grb2"


# ---------------------------------------------------------------------------
# Account sources: request builders plus thin wrappers on existing adapters
# ---------------------------------------------------------------------------

ERA5_WAVE_VARIABLES = (
    "significant_height_of_combined_wind_waves_and_swell",
    "peak_wave_period",
    "mean_wave_direction",
    "10m_u_component_of_wind",
    "10m_v_component_of_wind",
)


def era5_point_request(
    lat: float,
    lon: float,
    *,
    years: Iterable[int],
    months: Iterable[int] = range(1, 13),
    variables: Iterable[str] = ERA5_WAVE_VARIABLES,
    pad_deg: float = 0.5,
) -> dict[str, Any]:
    """Build a CDS request for ERA5 single-level wave and wind fields near a point.

    The box is ``pad_deg`` around the point (ERA5 waves are on a 0.5 degree
    grid). Pass the result to :func:`fetch_era5`.
    """
    if not -90 <= lat <= 90:
        raise ValueError("latitude out of range")
    lon = ((lon + 180.0) % 360.0) - 180.0
    return {
        "product_type": ["reanalysis"],
        "variable": list(variables),
        "year": [str(int(y)) for y in years],
        "month": [f"{int(m):02d}" for m in months],
        "day": [f"{d:02d}" for d in range(1, 32)],
        "time": [f"{h:02d}:00" for h in range(24)],
        "area": [
            round(min(lat + pad_deg, 90.0), 3),
            round(lon - pad_deg, 3),
            round(max(lat - pad_deg, -90.0), 3),
            round(lon + pad_deg, 3),
        ],
        "data_format": "netcdf",
        "download_format": "unarchived",
    }


def fetch_era5(request: Mapping[str, Any], target: str) -> Any:
    """Download an ERA5 request with credentials from ``CDSAPI_KEY`` only.

    Wraps :class:`worldenergydata.metocean.clients.copernicus_clients.ERA5Client`.
    Accept the ERA5 licence in your CDS profile before the first request.
    """
    from worldenergydata.metocean.clients.copernicus_clients import ERA5Client

    return ERA5Client().retrieve("reanalysis-era5-single-levels", request, target)


CMEMS_WAVE_REANALYSIS = "cmems_mod_glo_wav_my_0.2deg_PT3H-i"


def cmems_wave_selection(
    lat: float,
    lon: float,
    start: str | date | datetime,
    end: str | date | datetime,
    *,
    variables: Iterable[str] = ("VHM0", "VTPK", "VMDR"),
    pad_deg: float = 0.2,
    dataset_id: str = CMEMS_WAVE_REANALYSIS,
) -> dict[str, Any]:
    """Build a Copernicus Marine Toolbox ``subset`` selection near a point.

    ``VHM0`` is Hs, ``VTPK`` peak period, ``VMDR`` mean direction. Pass the
    result to :func:`fetch_cmems`.
    """
    return {
        "dataset_id": dataset_id,
        "variables": list(variables),
        "minimum_latitude": lat - pad_deg,
        "maximum_latitude": lat + pad_deg,
        "minimum_longitude": lon - pad_deg,
        "maximum_longitude": lon + pad_deg,
        "start_datetime": _iso(start),
        "end_datetime": _iso(end),
    }


def fetch_cmems(selection: Mapping[str, Any]) -> Any:
    """Run a Copernicus Marine subset with credentials from the environment only.

    Wraps :class:`worldenergydata.metocean.clients.copernicus_clients.CMEMSClient`.
    """
    from worldenergydata.metocean.clients.copernicus_clients import CMEMSClient

    selection = dict(selection)
    dataset_id = selection.pop("dataset_id")
    return CMEMSClient().subset(dataset_id, **selection)


# ---------------------------------------------------------------------------
# Small analysis helpers used by the worked examples
# ---------------------------------------------------------------------------


def monthly_workability(hs: pd.Series, limit_m: float) -> pd.DataFrame:
    """Share of valid hours with Hs at or below ``limit_m``, by calendar month.

    Returns columns ``valid_hours``, ``share_below`` and ``hs_p50``/``hs_p90``.
    This is the percentage-of-time statistic; it ignores persistence (see the
    wait-on-weather article for why that matters).
    """
    hs = hs.dropna()
    hourly = hs.groupby(hs.index.floor("h")).first()
    g = hourly.groupby(hourly.index.month)
    out = pd.DataFrame(
        {
            "valid_hours": g.size(),
            "share_below": g.apply(lambda s: float((s <= limit_m).mean())),
            "hs_p50": g.quantile(0.5),
            "hs_p90": g.quantile(0.9),
        }
    )
    out.index.name = "month"
    return out


def compare_series(observed: pd.Series, model: pd.Series) -> dict[str, float]:
    """Bias, RMSE, correlation and scatter index on hourly matched pairs.

    Both series are floored to the hour and matched on timestamp; the first
    value in each hour is kept.
    """
    def hourly(s: pd.Series) -> pd.Series:
        s = s.dropna()
        return s.groupby(s.index.floor("h")).first()

    pair = pd.concat([hourly(observed), hourly(model)], axis=1, join="inner").dropna()
    if pair.empty:
        raise ValueError("no overlapping hours")
    obs, mod = pair.iloc[:, 0], pair.iloc[:, 1]
    diff = mod - obs
    rmse = float((diff**2).mean() ** 0.5)
    return {
        "pairs": len(pair),
        "obs_mean": float(obs.mean()),
        "model_mean": float(mod.mean()),
        "bias": float(diff.mean()),
        "rmse": rmse,
        "scatter_index": rmse / float(obs.mean()),
        "correlation": float(obs.corr(mod)),
        "obs_p99": float(obs.quantile(0.99)),
        "model_p99": float(mod.quantile(0.99)),
    }


__all__ = [
    "CHECKED_ON",
    "CODES",
    "KINDS",
    "SOURCES",
    "OpenCode",
    "OpenSource",
    "catalogue_json",
    "cmems_wave_selection",
    "compare_series",
    "ecmwf_open_data_index",
    "ecmwf_open_data_url",
    "era5_point_request",
    "fetch_cmems",
    "fetch_era5",
    "fetch_ndbc_stdmet",
    "fetch_ww3_point",
    "get_source",
    "list_codes",
    "list_sources",
    "monthly_workability",
    "ncep_ww3_hindcast_url",
    "parse_erddap_csv",
    "parse_ndbc_stdmet_text",
    "ww3_point_url",
]
