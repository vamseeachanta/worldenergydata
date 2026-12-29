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
    """Stage hourly JSON from a byte transport, allowing gaps within a location."""
    import pandas as pd

    from worldenergydata.metocean.clients.metocean_api_adapter import _real
    from worldenergydata.metocean.clients.open_meteo_client import OpenMeteoClient
    from worldenergydata.scheduler.jobs.metocean_refresh import (
        MetoceanRefreshJob,
        _safe_slug,
    )

    class Client(OpenMeteoClient):
        def _get_json(self, url, params):
            payload = json.loads(fetch(self.base_url + url, params))
            hourly = payload["hourly"]
            if set(hourly) != {"time", *self.ALL_HOURLY_VARS} or any(
                not isinstance(data, list) or len(data) != len(hourly["time"])
                for data in hourly.values()
            ):
                raise ValueError("forecast columns changed or incomplete")
            for stamp in hourly["time"]:
                datetime.strptime(stamp, "%Y-%m-%dT%H:%M")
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
            filename = f'open_meteo_{_safe_slug(location["name"])}.parquet'
            pd.DataFrame(rows).to_parquet(stage / filename, index=False)
            tables.append(filename)
    return tables


def wind(stage, fetch, *, live=None):
    """Stage a ZIP from a byte transport, preferring the live directory's release."""
    from scripts.wind.refresh_uswtdb import ARCHIVE, URL, WIND, refresh

    retained = live / ARCHIVE if live is not None else WIND / ARCHIVE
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


def ukcs(stage, fetch, *, year=None):
    """Stage paged JSON for a positive integer year (default current UTC year)."""
    from worldenergydata.bsee.analysis.annual_duration_summary import _integer
    from worldenergydata.ukcs.production.field_production import (
        UKCSFieldProductionLoader,
    )
    from worldenergydata.ukcs.production.nsta_client import NSTAClient

    if year is None:
        year = datetime.now(timezone.utc).year
    year = _integer(year, "year")

    def page(url, params):
        payload = json.loads(fetch(url, params))
        for feature in payload.get("features", []):
            if (
                not isinstance(feature.get("attributes"), dict)
                or not feature["attributes"]
            ):
                raise ValueError("missing UKCS production attributes")
        return payload

    client = NSTAClient(cache_dir=str(stage / "raw"))
    raw = client.download(year, get_json=page)
    if raw.empty:
        return []
    raw.to_parquet(stage / f"raw/nsta_production_{year}_monthly.parquet", index=False)
    name = f"ukcs_production_{year}_monthly.parquet"
    UKCSFieldProductionLoader().load(raw).to_parquet(stage / name, index=False)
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
