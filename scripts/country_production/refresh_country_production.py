#!/usr/bin/env python3
"""Load monthly oil and gas production for Brazil, Canada and Mexico.

One run fetches each country's smallest official monthly table, keeps every raw
file as received in --store-dir (outside the checkout) with its address,
retrieval time and SHA-256, writes a normalised table, checks one national
total against the figure the publisher printed, and records the state that
scripts/audit/data_freshness_scorecard.py reads (data/modules/<module>/).

    python scripts/country_production/refresh_country_production.py \
        --store-dir DIR [--country brazil canada mexico]

Sources (checked 2027-01-01):
- Brazil: ANP, Fase de Desenvolvimento e Produção, per-well monthly CSVs
  (offshore by year, onshore by quarter). The site footer states CC BY-ND 3.0,
  so only metadata, hashes and check results are committed; the raw and
  normalised tables stay in --store-dir.
- Canada: Statistics Canada table 25-10-0063-01, Supply and disposition of
  crude oil and equivalent (monthly, by province; Open Government Licence -
  Canada). Checked against the Canada Energy Regulator's open CSV, Estimated
  Crude Oil Production by Province (same licence). No open-licence table by
  field or well was found for Canada (see docs/data-sources/country-production.md).
- Mexico: SENER statistics listing, through the repository's bulk client. A
  country that does not answer is reported and nothing is written for it.

Exit status: 0 when every requested country loaded and passed its check, 1 when
a check failed, 2 when a country could not be loaded.
"""

from __future__ import annotations

import argparse
import calendar
import csv
import hashlib
import io
import json
import re
import sys
import time
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "data" / "modules"
USER_AGENT = (
    "worldenergydata-refresh/1.0 (+https://github.com/vamseeachanta/worldenergydata)"
)
# 1 m3 = 6.289811 bbl (API MPMS 11.1 conversion; ANP and Statistics Canada
# publish the same factor to five decimals).
BBL_PER_M3 = 6.289811
MCF_PER_M3 = 0.0353147  # 1 m3 = 35.3147 ft3
REFRESH_INTERVAL_DAYS = 31
TOLERANCE = 0.005  # relative; published totals are rounded to about 0.02 %
PER_FILE_LIMIT = 100 * 1024 * 1024
TOTAL_LIMIT = 500 * 1024 * 1024
PAUSE_SECONDS = 2.0
REFRESH_COMMAND = (
    "python scripts/country_production/refresh_country_production.py " "--store-dir DIR"
)

# ---------------------------------------------------------------- Brazil ----
ANP_INDEX = (
    "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/"
    "fase-de-desenvolvimento-e-producao"
)
ANP_LICENCE = (
    "Site footer: Creative Commons Attribution-NoDerivatives 3.0 Unported; "
    "no dataset-specific licence found"
)
# ANP, Boletim Mensal da Produção, September 2026, as printed in its news
# release of 3 November 2026. "Petróleo" is oil plus condensate; gas is
# associated plus non-associated; wells are those with production.
CHECKED_ITEMS = ("oil_bbl_per_day", "gas_m3_per_day")
ANP_PUBLISHED = {
    "month": "2026-09",
    "oil_bbl_per_day": 4_711_000,
    "gas_m3_per_day": 223_980_000,
    "producing_wells": 6_759,
    "source": (
        "https://www.gov.br/anp/pt-br/canais_atendimento/imprensa/"
        "noticias-comunicados/producao-de-petroleo-e-gas-natural-bate-novo-"
        "recorde-em-setembro"
    ),
    "published": "2026-11-03",
}
# Header of the national per-well CSVs -> normalised name, unit multiplier to
# m3. ANP writes "Mm³" for thousand cubic metres.
ANP_COLUMNS = {
    "[Mês/Ano]": ("month", None),
    "[Estado]": ("state", None),
    "[Bacia]": ("basin", None),
    "[Campo]": ("field", None),
    "[Poço]": ("well", None),
    "[Ambiente]": ("environment", None),
    "[Instalação]": ("installation", None),
    "[Produção de Óleo (m³)]": ("oil_m3", 1.0),
    "[Produção de Condensado (m³)]": ("condensate_m3", 1.0),
    "[Produção de Gás Associado (Mm³)]": ("gas_associated_m3", 1000.0),
    "[Produção de Gás Não Associado (Mm³)]": ("gas_non_associated_m3", 1000.0),
    "[Produção de Água (m³)]": ("water_m3", 1.0),
}
ANP_VOLUMES = [name for name, scale in ANP_COLUMNS.values() if scale]

# ---------------------------------------------------------------- Canada ----
STATCAN_URL = "https://www150.statcan.gc.ca/n1/tbl/csv/25100063-eng.zip"
STATCAN_PAGE = "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=2510006301"
CER_URL = (
    "https://www.cer-rec.gc.ca/open/energy/"
    "estimated-monthly-production-of-crude-oil-by-province.csv"
)
CER_PAGE = "https://open.canada.ca/data/en/dataset/f83f252c-bb16-439d-8441-5a4157b924fd"
OGL_CANADA = "Open Government Licence - Canada (https://open.canada.ca/en/open-government-licence-canada)"
STATCAN_SERIES = (
    "Crude oil production",
    "Net Field production of crude oil",
    "Light and medium crude oil",
    "Heavy crude oil",
    "Condensate",
    "Pentanes plus",
    "In-Situ crude bitumen production",
    "Mined crude bitumen production",
    "Non-upgraded production of crude bitumen",
    "Synthetic crude oil production",
    "Equivalent products production",
)
# Regions that are sums of other rows in the table.
STATCAN_AGGREGATES = {"Canada", "Atlantic provinces"}
CANADA_TABLE = "crude_production_by_province_monthly.csv"

# ---------------------------------------------------------------- Mexico ----
MEXICO_LISTING = "https://hidrocarburos.energia.gob.mx/estadisticas/"


class LoadError(RuntimeError):
    """The country could not be loaded; nothing was written for it."""


@dataclass
class Fetcher:
    """GET with an honest user agent, a pause between requests and byte caps."""

    timeout: float = 90.0
    total_limit: int = TOTAL_LIMIT
    opener: Callable[..., Any] = urlopen
    spent: int = 0
    receipts: list[dict[str, Any]] = field(default_factory=list)
    _last: float = 0.0

    def get(self, url: str, *, expect: str) -> tuple[bytes, dict[str, Any]]:
        wait = PAUSE_SECONDS - (time.monotonic() - self._last)
        if self._last and wait > 0:
            time.sleep(wait)
        started = datetime.now(timezone.utc).isoformat()
        request = Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with self.opener(request, timeout=self.timeout) as response:
                limit = min(PER_FILE_LIMIT, self.total_limit - self.spent)
                payload = response.read(limit + 1)
                headers = response.headers
                status = getattr(response, "status", 200)
        finally:
            self._last = time.monotonic()
        if len(payload) > limit:
            raise LoadError(f"{url} is larger than the size budget")
        self.spent += len(payload)
        check_payload(payload, expect, url)
        receipt = {
            "url": url,
            "retrieved_at_utc": started,
            "http_status": status,
            "sha256": hashlib.sha256(payload).hexdigest(),
            "size_bytes": len(payload),
            "content_type": headers.get("Content-Type", ""),
            "last_modified": headers.get("Last-Modified", ""),
        }
        self.receipts.append(receipt)
        return payload, receipt


def check_payload(payload: bytes, expect: str, url: str) -> None:
    """Refuse a web page served in place of a data file."""
    head = payload[:512].lstrip(b"\xef\xbb\xbf \r\n\t").lower()
    if expect == "html":
        return
    if head.startswith((b"<!doctype", b"<html", b"<?xml")) or b"<html" in head:
        raise LoadError(f"{url} returned a web page, not a {expect} file")
    if expect == "zip" and not payload.startswith(b"PK"):
        raise LoadError(f"{url} is not a ZIP archive")


def month_days(month: str) -> int:
    year, number = (int(part) for part in month.split("-"))
    return calendar.monthrange(year, number)[1]


def relative_difference(computed: float, published: float) -> float:
    return (computed - published) / published


def keep_raw(
    store: Path,
    module: str,
    day: str,
    url: str,
    payload: bytes,
    receipt: dict[str, Any],
) -> str:
    """Store the bytes as received, named after the source file, with a receipt."""
    name = Path(unquote(urlsplit(url).path)).name
    folder = store / module / "raw" / day
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(payload)
    stored = f"{module}/raw/{day}/{name}"
    receipt["stored_as"] = stored
    (folder / f"{name}.receipt.json").write_text(
        json.dumps(receipt, indent=2) + "\n", encoding="utf-8"
    )
    return stored


def write_csv(path: Path, rows: list[dict[str, Any]], columns: list[str]) -> bytes:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    content = buffer.getvalue().encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return content


def _number(value: str) -> float:
    """ANP writes 1.234,56; blank means not reported and counts as zero here."""
    value = value.strip()
    if not value:
        return 0.0
    return float(value.replace(".", "").replace(",", "."))


# ---------------------------------------------------------------- Brazil ----
def anp_files(index_html: str) -> list[str]:
    """Return the newest year's offshore file and that year's onshore quarters."""
    from worldenergydata.brazil_anp.production.source_discovery import (
        NATIONAL_PRODUCTION_INDEX,
        parse_production_resources,
    )

    if NATIONAL_PRODUCTION_INDEX != ANP_INDEX:
        raise LoadError("ANP index address differs from the discovery module")
    links = [r.url for r in parse_production_resources(index_html, index_url=ANP_INDEX)]
    offshore = {}
    for url in links:
        match = re.search(r"/pm/producao-mar-(\d{4})\.csv$", url)
        if match:
            offshore[match.group(1)] = url
    if not offshore:
        raise LoadError("ANP index lists no offshore per-well file")
    year = max(offshore)
    onshore = sorted(
        url for url in links if f"/pt/{year}/" in url and "trim" in url.lower()
    )
    if not onshore:
        raise LoadError(f"ANP index lists no onshore per-well file for {year}")
    return [offshore[year], *onshore]


def parse_anp(payload: bytes) -> list[dict[str, Any]]:
    """Normalise one ANP per-well CSV to SI volumes (m3) per well and month."""
    text = payload.decode("utf-8-sig")
    reader = csv.reader(io.StringIO(text))
    header = next(reader)
    missing = [name for name in ANP_COLUMNS if name not in header]
    if missing:
        raise LoadError(f"ANP header changed; missing {missing}")
    index = {name: header.index(name) for name in ANP_COLUMNS}
    rows = []
    for raw in reader:
        if not raw:
            continue
        row: dict[str, Any] = {}
        for source, (name, scale) in ANP_COLUMNS.items():
            value = raw[index[source]]
            row[name] = _number(value) * scale if scale else value.strip()
        month, year = row["month"].split("/")
        row["month"] = f"{year}-{month}"
        row["oil_bbl"] = round(row["oil_m3"] * BBL_PER_M3, 3)
        row["condensate_bbl"] = round(row["condensate_m3"] * BBL_PER_M3, 3)
        gas = row["gas_associated_m3"] + row["gas_non_associated_m3"]
        row["gas_mcf"] = round(gas * MCF_PER_M3, 3)
        rows.append(row)
    return rows


def anp_national(rows: list[dict[str, Any]], month: str) -> dict[str, float]:
    selected = [row for row in rows if row["month"] == month]
    days = month_days(month)
    liquids = sum(row["oil_m3"] + row["condensate_m3"] for row in selected)
    gas = sum(
        row["gas_associated_m3"] + row["gas_non_associated_m3"] for row in selected
    )
    producing = {
        (row["field"], row["well"])
        for row in selected
        if row["oil_m3"]
        + row["condensate_m3"]
        + row["gas_associated_m3"]
        + row["gas_non_associated_m3"]
        > 0
    }
    return {
        "oil_bbl_per_day": liquids * BBL_PER_M3 / days,
        "gas_m3_per_day": gas / days,
        "producing_wells": len(producing),
    }


def anp_check(rows: list[dict[str, Any]], published: dict[str, Any]) -> dict[str, Any]:
    month = published["month"]
    environments = {row["environment"] for row in rows if row["month"] == month}
    if not {"MAR", "TERRA"} <= environments:
        return {
            "month": month,
            "status": "not_run",
            "reason": "the loaded files do not cover onshore and offshore for this month",
        }
    computed = anp_national(rows, month)
    result: dict[str, Any] = {
        "month": month,
        "source": published["source"],
        "published": published["published"],
        "items": {},
    }
    passed = True
    for key in ("oil_bbl_per_day", "gas_m3_per_day", "producing_wells"):
        difference = relative_difference(computed[key], published[key])
        # ANP does not publish how it counts producing wells; the count is
        # reported for reference only and does not decide the check.
        if key in CHECKED_ITEMS:
            passed &= abs(difference) <= TOLERANCE
        result["items"][key] = {
            "checked": key in CHECKED_ITEMS,
            "computed": round(computed[key], 1),
            "published": published[key],
            "relative_difference": round(difference, 5),
        }
    result["status"] = "pass" if passed else "fail"
    return result


def field_months(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    totals: dict[tuple, dict[str, Any]] = {}
    for row in rows:
        key = (
            row["month"],
            row["state"],
            row["basin"],
            row["field"],
            row["environment"],
        )
        entry = totals.setdefault(
            key,
            {
                "month": key[0],
                "state": key[1],
                "basin": key[2],
                "field": key[3],
                "environment": key[4],
                "wells_reported": 0,
                **{name: 0.0 for name in ANP_VOLUMES},
            },
        )
        entry["wells_reported"] += 1
        for name in ANP_VOLUMES:
            entry[name] += row[name]
    return [totals[key] for key in sorted(totals)]


def load_brazil(fetcher: Fetcher, store: Path, out: Path, day: str) -> dict[str, Any]:
    index_html, _ = fetcher.get(ANP_INDEX, expect="html")
    urls = anp_files(index_html.decode("utf-8", errors="replace"))
    rows, sources = [], []
    for url in urls:
        payload, receipt = fetcher.get(url, expect="csv")
        keep_raw(store, "brazil_anp", day, url, payload, receipt)
        rows.extend(parse_anp(payload))
        sources.append(receipt)
    columns = list(rows[0])
    wells = write_csv(
        store / "brazil_anp" / "normalised" / "well_monthly_production.csv",
        rows,
        columns,
    )
    fields = field_months(rows)
    write_csv(
        store / "brazil_anp" / "normalised" / "field_monthly_production.csv",
        fields,
        list(fields[0]),
    )
    check = anp_check(rows, ANP_PUBLISHED)
    months = sorted({row["month"] for row in rows})
    by_environment = {
        env: max(row["month"] for row in rows if row["environment"] == env)
        for env in sorted({row["environment"] for row in rows})
    }
    metadata = {
        "module": "brazil_anp",
        "source_authority": "Agência Nacional do Petróleo, Gás Natural e Biocombustíveis (ANP)",
        "source_url": ANP_INDEX,
        "licence": ANP_LICENCE,
        "record_count": len(rows),
        "record_unit": "well-month rows (per-well monthly production)",
        "field_month_rows": len(fields),
        "first_period": months[0],
        "latest_period": months[-1],
        "latest_period_by_environment": by_environment,
        "units": {
            "liquids": "m3 and bbl per month",
            "gas": "m3 and Mcf per month",
            "water": "m3 per month",
        },
        "normalised_sha256": hashlib.sha256(wells).hexdigest(),
        "committed_tables": [],
        "stored_outside_git": [
            "brazil_anp/normalised/well_monthly_production.csv",
            "brazil_anp/normalised/field_monthly_production.csv",
        ],
        "check": check,
    }
    return finish(out, "brazil_anp", metadata, sources)


# ---------------------------------------------------------------- Canada ----
def parse_statcan(payload: bytes) -> list[dict[str, Any]]:
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        name = "25100063.csv"
        if name not in archive.namelist():
            raise LoadError("Statistics Canada archive lacks 25100063.csv")
        text = archive.read(name).decode("utf-8-sig")
    rows = []
    for raw in csv.DictReader(io.StringIO(text)):
        if (
            raw["UOM"] != "Cubic metres"
            or raw["Supply and disposition"] not in STATCAN_SERIES
        ):
            continue
        if raw["SCALAR_FACTOR"].strip().lower() not in {"units", ""}:
            raise LoadError(f"unexpected scale {raw['SCALAR_FACTOR']}")
        month = raw["REF_DATE"]
        value = raw["VALUE"].strip()
        volume = float(value) if value else None
        days = month_days(month)
        rows.append(
            {
                "month": month,
                "region": raw["GEO"],
                "series": raw["Supply and disposition"],
                "volume_m3": "" if volume is None else round(volume, 1),
                "rate_m3_per_day": "" if volume is None else round(volume / days, 2),
                "rate_bbl_per_day": (
                    "" if volume is None else round(volume / days * BBL_PER_M3, 1)
                ),
                "status": raw["STATUS"].strip(),
            }
        )
    if not rows:
        raise LoadError("Statistics Canada table has no production rows")
    rows.sort(key=lambda row: (row["month"], row["region"], row["series"]))
    return rows


def parse_cer(payload: bytes) -> dict[str, float]:
    """Canada total, barrels per day, by month (CER writes dates as M/1/YYYY)."""
    totals = {}
    for raw in csv.DictReader(io.StringIO(payload.decode("utf-8-sig"))):
        if (
            raw["Region"] == "Canada"
            and raw["Type"] == "Total"
            and raw["Unit"] == "Barrels per day"
        ):
            month_number, _, year = raw["Date"].split("/")
            totals[f"{year}-{int(month_number):02d}"] = float(raw["Value"])
    if not totals:
        raise LoadError("CER file has no Canada total in barrels per day")
    return totals


def canada_check(rows: list[dict[str, Any]], cer: dict[str, float]) -> dict[str, Any]:
    def value(month: str, region: str, series: str) -> float | None:
        for row in rows:
            if (row["month"], row["region"], row["series"]) == (month, region, series):
                return None if row["volume_m3"] == "" else float(row["volume_m3"])
        return None

    common = sorted(
        month
        for month in cer
        if value(month, "Canada", "Crude oil production") is not None
        and value(month, "Canada", "Equivalent products production") is not None
    )
    if not common:
        return {"status": "not_run", "reason": "no month in both tables"}
    month = common[-1]
    statcan_m3 = value(month, "Canada", "Crude oil production") + value(
        month, "Canada", "Equivalent products production"
    )
    computed = statcan_m3 / month_days(month) * BBL_PER_M3
    difference = relative_difference(computed, cer[month])
    latest = max(
        row["month"]
        for row in rows
        if row["region"] == "Canada"
        and row["series"] == "Crude oil production"
        and row["volume_m3"] != ""
    )
    provinces = [
        row
        for row in rows
        if row["month"] == latest
        and row["series"] == "Crude oil production"
        and row["region"] not in STATCAN_AGGREGATES
    ]
    summed = sum(float(row["volume_m3"]) for row in provinces if row["volume_m3"] != "")
    national = value(latest, "Canada", "Crude oil production")
    return {
        "status": "pass" if abs(difference) <= TOLERANCE else "fail",
        "month": month,
        "definition": (
            "Statistics Canada crude oil production + equivalent products "
            "(condensate, pentanes plus), converted to bbl/d, against the "
            "CER Canada total"
        ),
        "source": CER_PAGE,
        "computed_bbl_per_day": round(computed, 1),
        "published_bbl_per_day": cer[month],
        "relative_difference": round(difference, 5),
        "province_sum": {
            "month": latest,
            "sum_of_published_provinces_m3": round(summed, 1),
            "canada_row_m3": national,
            "suppressed_regions": sorted(
                row["region"] for row in provinces if row["volume_m3"] == ""
            ),
        },
    }


def load_canada(fetcher: Fetcher, store: Path, out: Path, day: str) -> dict[str, Any]:
    statcan, statcan_receipt = fetcher.get(STATCAN_URL, expect="zip")
    keep_raw(store, "canada", day, STATCAN_URL, statcan, statcan_receipt)
    cer, cer_receipt = fetcher.get(CER_URL, expect="csv")
    keep_raw(store, "canada", day, CER_URL, cer, cer_receipt)
    rows = parse_statcan(statcan)
    check = canada_check(rows, parse_cer(cer))
    columns = list(rows[0])
    table = write_csv(out / "canada" / CANADA_TABLE, rows, columns)
    months = sorted({row["month"] for row in rows if row["volume_m3"] != ""})
    metadata = {
        "module": "canada",
        "source_authority": "Statistics Canada; Canada Energy Regulator (check)",
        "source_url": STATCAN_PAGE,
        "licence": OGL_CANADA,
        "record_count": len(rows),
        "record_unit": "region-series-month rows (monthly production by province)",
        "first_period": months[0],
        "latest_period": months[-1],
        "units": {
            "volume_m3": "m3 per month",
            "rate_m3_per_day": "m3/d",
            "rate_bbl_per_day": "bbl/d",
        },
        "suppressed_rows": sum(1 for row in rows if row["volume_m3"] == ""),
        "committed_tables": [CANADA_TABLE],
        "sha256": hashlib.sha256(table).hexdigest(),
        "granularity_note": (
            "By province, not by field or well: no open-licence "
            "Canadian field or well table answered on 2027-01-01"
        ),
        "check": check,
    }
    return finish(out, "canada", metadata, [statcan_receipt, cer_receipt])


# ---------------------------------------------------------------- Mexico ----
def load_mexico(fetcher: Fetcher, store: Path, out: Path, day: str) -> dict[str, Any]:
    from worldenergydata.mexico_cnh.bulk_client import BulkProductionClient

    client = BulkProductionClient(
        timeout=fetcher.timeout,
        max_bytes=PER_FILE_LIMIT,
        max_total_bytes=fetcher.total_limit - fetcher.spent,
    )
    try:
        download = client.download(store / "mexico_cnh" / "raw" / day)
    except (OSError, TimeoutError, ValueError) as exc:
        raise LoadError(f"{MEXICO_LISTING} did not serve the workbook: {exc}") from exc
    frame = download.workbook.production
    receipt = dict(download.receipt)
    metadata = {
        "module": "mexico_cnh",
        "source_authority": "Secretaría de Energía (SENER), hydrocarbon statistics",
        "source_url": MEXICO_LISTING,
        "licence": "not recorded; check the publisher's terms before committing data",
        "record_count": int(len(frame)),
        "record_unit": "field-month rows",
        "latest_period": download.workbook.vintage,
        "committed_tables": [],
        "check": {
            "status": "not_run",
            "reason": "no published national total recorded for this workbook",
        },
    }
    return finish(out, "mexico_cnh", metadata, [receipt])


# ----------------------------------------------------------------- state ----
def finish(
    out: Path, module: str, metadata: dict[str, Any], sources: list[dict[str, Any]]
) -> dict[str, Any]:
    """Write the records the freshness scorecard reads, after a full load."""
    now = datetime.now(timezone.utc).isoformat()
    metadata = {
        **metadata,
        "last_refresh": now,
        "refresh_command": REFRESH_COMMAND,
        "raw_files_note": (
            "Raw files are kept as received under --store-dir "
            "with a receipt each; not in git"
        ),
    }
    folder = out / module
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "source_manifest.json").write_text(
        json.dumps({"module": module, "files": sources}, indent=2, ensure_ascii=False)
        + "\n",
        encoding="utf-8",
    )
    (folder / "_metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    manifest = {
        "job_name": f"refresh_country_production:{module}",
        "status": (
            "success" if metadata["check"]["status"] != "fail" else "check_failed"
        ),
        "last_success_ts": now,
        "refresh_interval_days": REFRESH_INTERVAL_DAYS,
        "records_updated": metadata["record_count"],
    }
    (folder / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return metadata


LOADERS = {"brazil": load_brazil, "canada": load_canada, "mexico": load_mexico}


def run(
    countries: list[str],
    store: Path,
    out: Path = OUT_DIR,
    fetcher: Fetcher | None = None,
) -> tuple[int, dict[str, Any]]:
    store = store.resolve()
    if store == ROOT or ROOT in store.parents:
        raise ValueError("--store-dir must be outside the checkout")
    fetcher = fetcher or Fetcher()
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    report: dict[str, Any] = {}
    status = 0
    for country in countries:
        try:
            metadata = LOADERS[country](fetcher, store, out, day)
        except (LoadError, OSError, TimeoutError) as exc:
            report[country] = {"status": "not_loaded", "reason": str(exc)}
            status = max(status, 2)
            continue
        check = metadata["check"]["status"]
        report[country] = {
            "status": "loaded",
            "records": metadata["record_count"],
            "latest_period": metadata["latest_period"],
            "check": check,
        }
        if check == "fail":
            status = max(status, 1)
    report["downloaded_bytes"] = fetcher.spent
    return status, report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--store-dir",
        type=Path,
        required=True,
        help="folder outside the checkout for raw and normalised files",
    )
    parser.add_argument(
        "--country", nargs="+", choices=sorted(LOADERS), default=sorted(LOADERS)
    )
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = parser.parse_args(argv)
    status, report = run(args.country, args.store_dir, args.out_dir)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return status


if __name__ == "__main__":
    sys.exit(main())
