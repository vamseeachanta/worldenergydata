#!/usr/bin/env python3
# ABOUTME: Extracts BP-interest Gulf of America leases and well-month production
# ABOUTME: from public BSEE/BOEM archives into data/economics/bp_gulf/.
"""Build the BP Gulf study inputs from downloaded BSEE archives.

Usage (archives are kept outside the repository)::

    python scripts/economics/bp_gulf/extract.py --archives DIR [--download]

Only leases on which BP Exploration & Production Inc. is a *current* record
title owner are kept, so neighbouring tie-backs that share a BOEM field code
(for example MC 734 Thunder Hawk in MC776) do not enter the totals.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import time
import urllib.request
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

OUT = Path(__file__).resolve().parents[3] / "data" / "economics" / "bp_gulf"
BASE = "https://www.data.bsee.gov/"
FIRST_YEAR, CURRENT_YEAR = 1996, 2026
BP_COMPANY = "BP Exploration & Production Inc."

# BOEM field code -> hub. Field codes follow the BOEM Field Names Master List.
HUBS = {
    "MC778": "Thunder Horse",
    "MC776": "Thunder Horse",
    "GC743": "Atlantis",
    "GC826": "Mad Dog + Argos",
    "MC383": "Na Kika",
    "MC429": "Na Kika",
    "MC522": "Na Kika",
    "MC607": "Na Kika",
    "MC807": "Mars-Ursa",
    "AC857": "Great White",
}
# Undeveloped Paleogene units: named in BP's releases, blocks from BOEM.
# Producing Paleogene (Wilcox) fields used only as per-well analogues.
ANALOGUES = {
    "WR678": "St. Malo",
    "WR759": "Jack",
    "WR508": "Stones",
    "WR627": "Julia",
    "WR206": "Cascade",
    "WR469": "Chinook",
    "KC872": "Buckskin",
    "GC807": "Anchor",
    "WR051": "Shenandoah",
}
PALEOGENE_UNITS = {
    "Kaskida": {"KC246", "KC247", "KC290", "KC291", "KC292", "KC335", "KC336"},
    "Tiber-Guadalupe": {
        "KC9",
        "KC10",
        "KC57",
        "KC58",
        "KC59",
        "KC101",
        "KC102",
        "KC103",
        "KC146",
        "KC147",
        "KC148",
    },
}


def archive_urls() -> dict[str, str]:
    """Return local archive name -> public URL."""
    urls = {}
    for year in range(FIRST_YEAR, CURRENT_YEAR + 1):
        remote = "ogoradelimit" if year == CURRENT_YEAR else f"ogora{year}delimit"
        urls[f"ogora{year}.zip"] = f"{BASE}Production/Files/{remote}.zip"
    urls["lseownddelimit.zip"] = f"{BASE}Leasing/Files/lseownddelimit.zip"
    urls["lsetapefixed.zip"] = f"{BASE}Leasing/Files/lsetapefixed.zip"
    urls["compalldelimit.zip"] = f"{BASE}Company/Files/compalldelimit.zip"
    urls["boem_reserves_history.zip"] = (
        "https://www.data.boem.gov/FieldReserves/Files/2023%20Hist.zip"
    )
    return urls


def download(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, url in archive_urls().items():
        target = folder / name
        if target.exists():
            continue
        request = urllib.request.Request(
            url, headers={"User-Agent": "worldenergydata-research/1.0"}
        )
        with urllib.request.urlopen(request, timeout=300) as response:  # nosec B310
            target.write_bytes(response.read())
        time.sleep(1)


def member(path: Path) -> io.TextIOWrapper:
    """Open the single text member; a non-zip page fails here, not later."""
    archive = zipfile.ZipFile(path)
    return io.TextIOWrapper(archive.open(archive.namelist()[0]), encoding="latin-1")


def company_names(folder: Path) -> dict[str, str]:
    """Latest listed name per company number (rows are oldest first)."""
    return {
        r[0]: r[2].strip() for r in csv.reader(member(folder / "compalldelimit.zip"))
    }


def lease_terms(folder: Path) -> dict[str, dict]:
    terms = {}
    for line in member(folder / "lsetapefixed.zip"):
        lease = line[:7].strip()
        royalty = line[73:83].strip()
        if lease.isdigit() and int(lease) > 5000:
            lease = f"G{int(lease):05d}"
        terms[lease] = {
            "royalty_pct": float(royalty) if royalty else None,
            "effective": line[50:58].strip(),
            "block": line[288:290].strip() + line[292:298].strip(),
            "max_water_depth_ft": line[154:159].strip(),
        }
    return terms


def bp_codes(names: dict[str, str], folder: Path) -> set[str]:
    codes = {
        r[0]
        for r in csv.reader(member(folder / "compalldelimit.zip"))
        if r[2].strip() == BP_COMPANY
    }
    if not codes:
        raise ValueError("BP Exploration & Production Inc. not in company file")
    return codes


def build(folder: Path) -> None:
    names = company_names(folder)
    codes = bp_codes(names, folder)
    owners = current_owners_filtered(folder, codes)
    terms = lease_terms(folder)

    wells: dict[tuple, list[int]] = defaultdict(lambda: [0, 0, 0])
    analogue: dict[tuple, dict[str, list[int]]] = defaultdict(dict)
    lease_hub: dict[str, set] = defaultdict(set)
    for year in range(FIRST_YEAR, CURRENT_YEAR + 1):
        for row in csv.reader(member(folder / f"ogora{year}.zip")):
            lease, field = row[0].strip(), row[13].strip()
            if field in ANALOGUES:
                months = analogue[(ANALOGUES[field], field, row[8].strip())]
                volumes = months.setdefault(row[2].strip(), [0, 0])
                volumes[0] += int(row[5])
                volumes[1] += int(row[6])
            if field not in HUBS or lease not in owners:
                continue
            lease_hub[lease].add(field)
            total = wells[(HUBS[field], field, lease, row[8].strip(), row[2].strip())]
            for i in range(3):
                total[i] += int(row[5 + i])

    OUT.mkdir(parents=True, exist_ok=True)
    write_wells(wells)
    write_analogues(analogue)
    write_boem_reserves(folder)
    write_leases(owners, names, codes, terms, lease_hub)
    manifest = {
        "retrieved_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "publisher": "Bureau of Safety and Environmental Enforcement (BSEE) Data Center",
        "last_production_month": max(k[4] for k in wells),
        "archives": [
            {
                "url": url,
                "bytes": (folder / name).stat().st_size,
                "sha256": hashlib.sha256((folder / name).read_bytes()).hexdigest(),
            }
            for name, url in archive_urls().items()
        ],
    }
    (OUT / "sources_bsee.json").write_text(json.dumps(manifest, indent=1) + "\n")


def current_owners_filtered(
    folder: Path, codes: set[str]
) -> dict[str, dict[str, float]]:
    """Owner table restricted to leases where BP is a current owner."""
    bp_leases = {
        r[0].strip()
        for r in csv.reader(member(folder / "lseownddelimit.zip"))
        if r[3] == "C" and r[5] in codes
    }
    owners: dict[str, dict[str, float]] = defaultdict(dict)
    for row in csv.reader(member(folder / "lseownddelimit.zip")):
        lease = row[0].strip()
        if row[3] == "C" and lease in bp_leases:
            owners[lease].setdefault(row[5], float(row[6]))
            if owners[lease][row[5]] != float(row[6]):
                owners[lease]["__split__"] = 1.0
    return owners


def write_wells(wells: dict) -> None:
    path = OUT / "well_month.csv.gz"
    with open(path, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as gz:
        with io.TextIOWrapper(gz, encoding="utf-8", newline="") as text:
            out = csv.writer(text, lineterminator="\n")
            out.writerow(
                [
                    "hub",
                    "field",
                    "lease",
                    "api12",
                    "month",
                    "oil_bbl",
                    "gas_mcf",
                    "water_bbl",
                ]
            )
            for key in sorted(wells):
                if any(wells[key]):
                    out.writerow([*key, *wells[key]])


def write_analogues(analogue: dict) -> None:
    """One row per producing well: cumulative volumes and best 12-month rate."""
    with open(OUT / "paleogene_wells.csv", "w", newline="", encoding="utf-8") as handle:
        out = csv.writer(handle, lineterminator="\n")
        out.writerow(
            [
                "name",
                "field",
                "api12",
                "first_oil",
                "last_oil",
                "producing_months",
                "cum_oil_bbl",
                "cum_gas_mcf",
                "best_12_month_bopd",
            ]
        )
        for (name, field, api), months in sorted(analogue.items()):
            producing = sorted(m for m, v in months.items() if v[0] > 0)
            if not producing:
                continue
            first, last = producing[0], producing[-1]
            index = {12 * int(m[:4]) + int(m[4:]): v[0] for m, v in months.items()}
            start, end = min(index), max(index)
            series = [index.get(i, 0) for i in range(start, end + 1)]
            best = max(sum(series[i : i + 12]) for i in range(len(series))) / 365.0
            out.writerow(
                [
                    name,
                    field,
                    api,
                    first,
                    last,
                    len(producing),
                    sum(v[0] for v in months.values()),
                    sum(v[1] for v in months.values()),
                    round(best),
                ]
            )


def write_boem_reserves(folder: Path) -> None:
    """BOEM year-end field estimates (ultimate, produced, remaining oil) by vintage."""
    import pandas as pd  # needs openpyxl; only this step reads a workbook

    archive = zipfile.ZipFile(folder / "boem_reserves_history.zip")
    name = next(n for n in archive.namelist() if n.lower().endswith(".xlsx"))
    table = pd.read_excel(io.BytesIO(archive.read(name)))
    table["FIELD"] = table.FIELD.astype(str).str.strip()
    table = table[table.FIELD.isin(HUBS) & (table.YEAR >= 2005)]
    out = pd.DataFrame(
        {
            "hub": table.FIELD.map(HUBS),
            "field": table.FIELD,
            "year": table.YEAR.astype(int),
            "original_oil_bbl": table["Orig Oil Reserves"].astype("int64"),
            "cum_oil_bbl": table["CUMOIL"].astype("int64"),
            "remaining_oil_bbl": table["Oil Reserves"].astype("int64"),
        }
    )
    out.sort_values(["hub", "field", "year"]).to_csv(
        OUT / "boem_field_reserves.csv", index=False, lineterminator="\n"
    )


def write_leases(owners, names, codes, terms, lease_hub) -> None:
    units = {b: hub for hub, blocks in PALEOGENE_UNITS.items() for b in blocks}
    with open(OUT / "leases.csv", "w", newline="", encoding="utf-8") as handle:
        out = csv.writer(handle, lineterminator="\n")
        out.writerow(
            [
                "hub",
                "lease",
                "block",
                "fields",
                "bp_wi_pct",
                "royalty_pct",
                "lease_effective",
                "other_owners",
            ]
        )
        rows = []
        for lease, shares in owners.items():
            info = terms.get(lease, {})
            hub = None
            if lease in lease_hub:
                hub = HUBS[sorted(lease_hub[lease])[0]]
            elif info.get("block") in units:
                hub = units[info["block"]]
            if hub is None:
                continue
            if "__split__" in shares:
                raise ValueError(f"{lease}: aliquot shares differ; resolve by hand")
            bp = sum(v for k, v in shares.items() if k in codes)
            rest = "; ".join(
                f"{names.get(k, k)} {v:g}%"
                for k, v in sorted(shares.items(), key=lambda x: -x[1])
                if k not in codes
            )
            rows.append(
                [
                    hub,
                    lease,
                    info["block"],
                    "|".join(sorted(lease_hub.get(lease, []))),
                    f"{bp:g}",
                    f"{info['royalty_pct']:g}",
                    info["effective"],
                    rest,
                ]
            )
        out.writerows(sorted(rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archives", type=Path, required=True)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    if args.download:
        download(args.archives)
    build(args.archives)
