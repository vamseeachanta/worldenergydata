"""Build candidate tables in an isolated folder using the public source loaders.

Each adapter returns the relative files that count toward the scorecard total.
The driver checks those tables before publishing anything from the folder.
"""

from __future__ import annotations

import io
import json
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
_CURRENT_YEAR = object()
_CHECKOUT = object()


def bsee(stage, fetch):
    from worldenergydata.bsee.data.refresh.payload import extract_primary_table
    from worldenergydata.scheduler.jobs.bsee_refresh import load_dataset_catalog

    tables = []
    for spec in load_dataset_catalog().values():
        frame, _ = extract_primary_table(
            fetch(spec["url"]), spec["primary_member_patterns"]
        )
        frame.to_parquet(stage / spec["output_file"], index=False)
        tables.append(spec["output_file"])
    return tables


def hse(stage, fetch):
    from worldenergydata.hse.acquirers.bsee_acquirer import (
        BSEE_DATASETS,
        BSEE_EXTRACT_DIRS,
    )

    tables = []
    for key, url in BSEE_DATASETS.items():
        folder = stage / "raw/bsee" / BSEE_EXTRACT_DIRS[key]
        folder.mkdir(parents=True)
        body = fetch(url)
        folder.with_suffix(".zip").write_bytes(body)
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            members = [m for m in archive.namelist() if m.endswith(".txt")]
            if not members:
                raise ValueError(f"{key} archive has no tables")
            for member in members:
                path = folder / Path(member).name
                path.write_bytes(archive.read(member))
                tables.append(path.relative_to(stage).as_posix())
    return tables


def sodir(stage, fetch):
    import pandas as pd

    from worldenergydata.scheduler.jobs.sodir_refresh import (
        SODIR_DATASETS,
        _fetch_all_rows,
    )
    from worldenergydata.sodir.endpoints import API_DEFAULTS, SODIR_ENDPOINTS

    class Client:
        def get(self, endpoint, params):
            base = API_DEFAULTS["base_url"].removesuffix("/api/rest")
            return json.loads(fetch(base + endpoint, params))

    for key, filename in SODIR_DATASETS.items():
        rows = _fetch_all_rows(Client(), SODIR_ENDPOINTS[key]["endpoint"], None)
        pd.DataFrame(rows).to_parquet(stage / filename, index=False)
    return list(SODIR_DATASETS.values())


def metocean(stage, fetch):
    """Stage forecasts in a directory Path using a callable byte transport.

    Each location needs unique UTC hours and at least one finite measurement.
    Individual variables can be entirely null.
    """
    import pandas as pd

    from worldenergydata.bsee.analysis.annual_duration_summary import _label
    from worldenergydata.metocean.clients.metocean_api_adapter import _real
    from worldenergydata.metocean.clients.open_meteo_client import OpenMeteoClient
    from worldenergydata.scheduler.jobs.metocean_refresh import (
        MetoceanRefreshJob,
        _safe_slug,
    )
    from worldenergydata.scheduler.output import validate_output_dir

    validate_output_dir(stage)
    if not isinstance(stage, Path) or not callable(fetch):
        raise TypeError("expected a staging Path and a callable transport")

    class Client(OpenMeteoClient):
        def _get_json(self, url, params):
            """Read the marine endpoint with the client's query dictionary."""
            if _label(url, "url") != "/v1/marine" or not isinstance(params, dict):
                raise ValueError("invalid forecast request")
            payload = json.loads(fetch(self.base_url + url, params))
            hourly = payload["hourly"]
            if set(hourly) != {"time", *self.ALL_HOURLY_VARS} or any(
                not isinstance(data, list) or len(data) != len(hourly["time"])
                for data in hourly.values()
            ):
                raise ValueError("forecast columns changed or incomplete")
            for stamp in hourly["time"]:
                hour = datetime.strptime(stamp, "%Y-%m-%dT%H:00")
                if hour.isoformat(timespec="minutes") != stamp:
                    raise ValueError("invalid forecast hour")
            measured = False
            for name in self.ALL_HOURLY_VARS:
                for value in hourly[name]:
                    if value is not None:
                        _real(value, name)
                        measured = True
            if not measured:
                raise ValueError("forecast has no measurements")
            return payload

    jobs = yaml.safe_load((ROOT / "config/scheduler/scheduler_config.yml").read_text())[
        "jobs"
    ]
    job = next(j for j in jobs if j["name"] == "metocean_refresh")
    tables = []
    with Client() as client:
        for location in job["locations"]:
            rows = MetoceanRefreshJob()._fetch_location(
                client, location, job.get("forecast_days", 1)
            )
            if not rows:
                raise ValueError(
                    f'check forecast columns or response for {location["name"]}'
                )
            if len({row["forecast_time"] for row in rows}) != len(rows):
                raise ValueError(f'duplicate forecast hour for {location["name"]}')
            filename = f'open_meteo_{_safe_slug(location["name"])}.parquet'
            pd.DataFrame(rows).to_parquet(stage / filename, index=False)
            tables.append(filename)
    return tables


def wind(stage, fetch, *, live=_CHECKOUT):
    """Stage a ZIP in a directory Path using a callable byte transport.

    Supply the persistent directory Path to check its release. Omit it
    for a first download using only the checkout archive.
    """
    from scripts.wind.refresh_uswtdb import ARCHIVE, URL, WIND, refresh
    from worldenergydata.scheduler.output import validate_output_dir

    if live is _CHECKOUT:
        live = WIND
    validate_output_dir(stage)
    validate_output_dir(live)
    if not isinstance(stage, Path) or not isinstance(live, Path) or not callable(fetch):
        raise TypeError("expected directory Paths and a callable transport")
    retained = live / ARCHIVE
    shutil.copyfile(retained if retained.is_file() else WIND / ARCHIVE, stage / ARCHIVE)
    refresh(fetch(URL), stage, datetime.now(timezone.utc).isoformat())
    return [ARCHIVE]


def oil_price(stage, fetch):
    from scripts.eia import refresh_prices as prices

    raw = fetch(f"{prices.BULK_BASE_URL}/PET.zip")
    series = prices.read_series(raw, set(prices.PRICE_SERIES.values()))
    name = prices.PRICE_TABLE.name
    (stage / name).write_bytes(prices.table_bytes(prices.price_rows(series)))
    return [name]


def eia_us(stage, fetch):
    from worldenergydata.eia.bulk import (
        BULK_BASE_URL,
        BULK_FEEDS,
        EIABulkClient,
        weekly_feed_records,
    )
    from worldenergydata.eia.ingestion import EIAIngestionSync
    from worldenergydata.scheduler.jobs.eia_us_refresh import EiaUsRefreshJob

    class Client(EIABulkClient):
        def _fetch(self, feed, start_date):
            dataset, category = BULK_FEEDS[feed]
            raw = fetch(f"{BULK_BASE_URL}/{dataset}.zip")
            rows = weekly_feed_records(raw, category, start_date)
            for row in rows:
                row["_feed"] = feed
            return rows

    EIAIngestionSync(output_dir=stage, client=Client()).run_all()
    EiaUsRefreshJob()._write_parquet_snapshots(stage)
    return [f"eia_{feed}.parquet" for feed in BULK_FEEDS]


def cost(stage, fetch):
    from worldenergydata.cost import monthly_refresh
    from worldenergydata.cost.timeseries.reference_series import (
        FRED_CSV,
        parse_fred_series,
    )

    def series(series_id):
        body = fetch(FRED_CSV.format(series_id=series_id))
        return parse_fred_series(series_id, body.decode("utf-8"))

    prepared = stage.parent / "cost"
    monthly_refresh.prepare(ROOT, prepared, series, datetime.now(timezone.utc).date())
    for path in (monthly_refresh.INDEX, monthly_refresh.REFERENCE):
        target = stage / "curated" / path.name
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(prepared / path, target)
    return [f"curated/{monthly_refresh.INDEX.name}"]


def ukcs(stage, fetch, *, year=_CURRENT_YEAR):
    """Stage NSTA production in a directory Path using a callable byte transport.

    Omit year for the UTC year or pass a positive Python or NumPy integer.
    PPRS periods are integers or decimal strings. Null measurements are gaps.
    UNITNAME may be omitted, but must be nonblank text when supplied.
    A field may report several units in one month. A repeated OBJECTID, or a
    repeated normalized field, unit and month, means overlapping pages.
    """
    import numpy as np

    from worldenergydata.bsee.analysis.annual_duration_summary import _integer, _label
    from worldenergydata.metocean.clients.metocean_api_adapter import _real
    from worldenergydata.scheduler.output import validate_output_dir
    from worldenergydata.ukcs.production import field_production as production
    from worldenergydata.ukcs.production.nsta_client import NSTAClient

    validate_output_dir(stage)
    if not isinstance(stage, Path) or not callable(fetch):
        raise TypeError("expected a staging Path and a callable transport")
    if year is _CURRENT_YEAR:
        year = datetime.now(timezone.utc).year
    year = _integer(year, "year")
    measurements = (
        production._PPRS_OIL_TONNES_COL,
        production._PPRS_WATER_M3_COL,
        *(source for source, _ in production._PPRS_COMPONENTS.values()),
    )

    ids, keys = [], []

    def page(url, params):
        payload = json.loads(fetch(url, params))
        for feature in payload.get("features", []):
            attrs = feature.get("attributes") if isinstance(feature, dict) else None
            if not isinstance(attrs, dict) or not attrs:
                raise ValueError("missing UKCS production attributes")
            _label(attrs.get("FIELDNAME"), "FIELDNAME")
            # Check before the loader's integer cast can truncate a wrong period.
            reported = attrs.get("PERIODYR")
            if not isinstance(reported, str):
                reported = str(_integer(reported, "production year"))
            if reported != str(year):
                raise ValueError(f"UKCS production year differs from {year}")
            month = attrs.get("PERIODMNTH")
            if isinstance(month, str) and month.isascii() and month.isdecimal():
                month = int(month)
            if not 1 <= _integer(month, "PERIODMNTH") <= 12:
                raise ValueError("invalid UKCS production month")
            if attrs.get("OBJECTID") is not None:
                ids.append(_integer(attrs["OBJECTID"], "OBJECTID"))
            unit = attrs.get("UNITNAME")
            if "UNITNAME" in attrs:
                unit = _label(unit, "UNITNAME").upper().strip()
            keys.append((attrs["FIELDNAME"].upper().strip(), unit, int(month)))
            for name in measurements:
                if attrs.get(name) is not None:
                    _real(attrs[name], name)
        return payload

    client = NSTAClient(cache_dir=str(stage / "raw"))
    raw = client.download(year, force_refresh=True, get_json=page)
    if raw.empty:
        return []
    # The loader also accepts legacy CSV aliases. They must never override
    # validated PPRS fields in an ArcGIS response.
    legacy = {
        production._RAW_FIELD_COL,
        production._RAW_YEAR_COL,
        production._RAW_MONTH_COL,
        production._RAW_OIL_COL,
        production._RAW_GAS_COL,
        production._RAW_WATER_COL,
    }
    if legacy.intersection(raw.columns):
        raise ValueError("conflicting UKCS production schemas")
    # Test page overlap on the raw records: two units of one field may share
    # a month, so the field/year/month key alone is not unique.
    repeats = max(len(ids) - len(set(ids)), len(keys) - len(set(keys)))
    if repeats:
        raise ValueError(f"{repeats} repeated UKCS record(s) across pages")
    normalized = production.UKCSFieldProductionLoader().load(raw)
    produced = [
        "oil_bbl",
        "water_bbl",
        "condensate_bbl",
        "associated_gas_mcf",
        "dry_gas_mcf",
    ]
    if not np.isfinite(normalized[produced].to_numpy()).any():
        raise ValueError("UKCS table has no usable production measurements")
    raw.to_parquet(stage / f"raw/nsta_production_{year}_monthly.parquet", index=False)
    name = f"ukcs_production_{year}_monthly.parquet"
    normalized.to_parquet(stage / name, index=False)
    return [name]


def spain_cores(stage, fetch):
    from worldenergydata.spain.production import CoresLiveProductionLoader
    from worldenergydata.spain.production.cores_source import (
        CoresHttpResponse,
        CoresWorkbookSource,
    )

    def get(url, *, method):
        return CoresHttpResponse(fetch(url), {})

    source = CoresWorkbookSource(cache_root=stage, http_get=get)
    loader = CoresLiveProductionLoader(
        cache_root=stage, source=source, unknown_for_source_gaps=True
    )
    loader.refresh()
    return ["normalized/cores_all_production.csv"]


def brazil_anp(stage, fetch):
    from worldenergydata.brazil_anp.production.anp_client import ANPClient
    from worldenergydata.brazil_anp.production.well_production import (
        WellProductionLoader,
    )
    from worldenergydata.scheduler.jobs.brazil_anp_refresh import _resolve_year_month

    year, month = _resolve_year_month({})
    client = ANPClient(cache_dir=str(stage / "raw"))
    raw = client._read_zip(fetch(client._build_month_url(year, month)))
    normalized = WellProductionLoader().load(raw)
    if len(normalized) != len(raw):
        raise ValueError("ANP normalization changed the row count")
    name = f"anp_production_{year}_{month:02d}.parquet"
    raw.to_parquet(stage / "raw" / name, index=False)
    normalized.to_parquet(stage / name, index=False)
    return [name]


ADAPTERS = {
    func.__name__: func
    for func in (
        bsee,
        hse,
        sodir,
        metocean,
        wind,
        oil_price,
        eia_us,
        cost,
        ukcs,
        spain_cores,
        brazil_anp,
    )
}
