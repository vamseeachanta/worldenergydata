"""Build deepwater lease cost observations from the BSEE Data Center exports."""

from __future__ import annotations

import csv
from collections import defaultdict
from datetime import date
from decimal import Decimal
from io import BytesIO, TextIOWrapper
from zipfile import ZipFile

from worldenergydata.bsee.data.refresh.url_registry import (
    BSEE_BASE_URL,
    get_specs_for_dir,
)

SOURCES = {
    key: get_specs_for_dir(key)[0].zip_url
    for key in ("decomcost", "fieldreserves_master", "platstruc")
}
SOURCES["permits"] = f"{BSEE_BASE_URL}/Pipeline/Files/PipePermRawData.zip"

# BSEE totals.TYPE -> asset, scope, corresponding count in the lease inventory.
CATEGORIES = {
    "Wells Decom Cost": ("well", "installed", "WELL_INST_DCOM_COUNT"),
    "Pipelines Decom Cost": ("pipeline", "installed", "PPL_INST_DCOM_COUNT"),
    "Platforms Decom Cost": ("platform", "installed", "PTFRM_INST_DCOM_COUNT"),
    "Platforms Site Clear Cost": (
        "platform",
        "site clearance",
        "PTFRM_INST_SITE_CLRNCE_COUNT",
    ),
    "Wells (Proposed) Decom Cost": ("well", "proposed", "WELL_PRP_DCOM_COUNT"),
    "Pipelines (Proposed) Decom Cost": ("pipeline", "proposed", "PPL_PRP_DCOM_COUNT"),
    "Platforms (Proposed) Decom Cost": ("platform", "proposed", "PTFRM_PRP_DCOM_COUNT"),
    "Platforms (Proposed) Site Clear Cost": (
        "platform",
        "proposed site clearance",
        "PTFRM_PRP_SITE_CLRNCE_COUNT",
    ),
}
PERCENTILES = ("P50", "P70", "P90")
DEEPWATER_M = 304.8  # 1,000 feet


def _records(archive: bytes, table: str, *, headerless=False):
    """Read the named member only. The BOEM master has no header."""
    with ZipFile(BytesIO(archive)) as z:
        names = [n for n in z.namelist() if n.split("/")[-1] == table + ".txt"]
        if len(names) != 1:
            raise ValueError(f"Expected exactly one {table}.txt")
        with TextIOWrapper(z.open(names[0]), encoding="cp1252", newline="") as f:
            reader = csv.reader(f, strict=True)
            header = list(range(10)) if headerless else next(reader, [])
            if not header or len(set(header)) != len(header):
                raise ValueError(f"Invalid header in {table}")
            start = reader.line_num
            for row in reader:
                yield dict(zip(header, (v.strip() for v in row), strict=True))
            if reader.line_num == start:
                raise ValueError(f"Empty {table}")


def _inventory(archive):
    depths = {}
    expected = {}
    for row in _records(archive, "mv_decom_cost_estimates"):
        lease = row["LEASE_NUMBER"]
        if not lease:  # ROW or RUE
            continue
        depth = int(row["BLK_MAX_WTR_DPTH"])
        if depth <= 0 or depths.setdefault(lease, depth) != depth:
            raise ValueError(f"Missing or inconsistent depth for {lease}")
        if depth > DEEPWATER_M:
            for category, (_, _, column) in CATEGORIES.items():
                count = int(row[column])
                if count:
                    expected[lease, category] = count
    return depths, expected


def _asset_details(archives):
    """Match cost-bearing structures and segments, excluding zero placeholders."""
    fields = defaultdict(set)
    for row in _records(
        archives["fieldreserves_master"], "mastdatadelimit", headerless=True
    ):
        fields[row[1]].add(row[0])

    structures = {}
    for row in _records(archives["platstruc"], "mv_platstruc_structures"):
        key = row["COMPLEX_ID_NUM"], row["STRUCTURE_NUMBER"]
        code = row["STRUC_TYPE_CODE"]
        if structures.setdefault(key, code) != code:
            raise ValueError(f"Conflicting structure types for {key}")
    platforms = defaultdict(list)
    for row in _records(archives["decomcost"], "mv_decom_cost_inst_plat"):
        if row["AUTH_TYPE_CODE"] == "LSE" and (
            int(row["PLT_REMOVAL_DCOM_P50"]) or int(row["PLT_REMOVAL_DCOM_INDTR"])
        ):
            key = row["COMPLEX_ID_NUM"], row["STRUCTURE_NUMBER"]
            platforms[row["AUTH_NUMBER"]].append(structures.get(key, "unknown"))

    lengths = defaultdict(set)
    for row in _records(archives["permits"], "mv_pipeperm_segments"):
        lengths[row["SEGMENT_NUM"]].add(int(row["SEG_LENGTH"] or 0))
    pipes = defaultdict(list)
    for row in _records(archives["decomcost"], "mv_decom_cost_inst_pipe"):
        if row["AUTH_TYPE_CODE"] == "LSE" and (
            int(row["SEGMENT_DCOM_P50"]) or int(row["SEGMENT_DCOM_INDTR"])
        ):
            values = lengths[row["SEGMENT_NUM"]]
            pipes[row["AUTH_NUMBER"]].append(
                next(iter(values)) if len(values) == 1 else 0
            )
    return fields, platforms, pipes


def _millions(dollars):
    return f"{Decimal(dollars) / 1_000_000:.6f}"


def observations(archives: dict[str, bytes], retrieved: date) -> list[dict[str, str]]:
    """Reconcile totals to inventory before emitting one row per cost band."""
    archive = archives["decomcost"]
    depths, expected = _inventory(archive)
    fields, platforms, pipes = _asset_details(archives)
    rows = []
    for row in _records(archive, "mv_decom_cost_totals"):
        lease = row["AUTH_NUMBER"]
        if row["AUTH_TYPE_CODE"] != "LSE" or lease == "UNLEASE":
            continue
        depth = depths[lease]
        if depth <= DEEPWATER_M:
            continue
        category = row["TYPE"]
        count = int(row["CNT"])
        if count <= 0 or expected.pop((lease, category), None) != count:
            raise ValueError(
                f"Unexpected, duplicate or inconsistent totals for {lease} {category}"
            )
        costs = [int(row[p + "_COST"]) for p in PERCENTILES]
        fixed = int(row["DTR_COST"])
        if fixed < 0 or not 0 <= costs[0] <= costs[1] <= costs[2]:
            raise ValueError(f"Invalid cost distribution for {lease} {category}")
        asset, scope, _ = CATEGORIES[category]
        if costs[0] + fixed <= count:
            # At most one dollar per item is unpriced. Omit the whole group
            # when its lowest band is unpriced, retaining complete bands only.
            continue
        types = ""
        km = ""
        if asset == "platform" and scope == "installed":
            if len(platforms[lease]) != count:
                raise ValueError(f"Structure count mismatch for {lease}")
            codes = set(platforms[lease])
            types = "|".join(sorted(codes))
            if codes <= {"SPAR", "TLP", "MTLP", "SEMI", "FPSO"}:
                asset = "floating host"
        if asset == "pipeline" and scope == "installed":
            feet = pipes[lease]
            if len(feet) != count:
                raise ValueError(f"Segment count mismatch for {lease}")
            if min(feet) > 0:
                km = str(sum(feet) * Decimal("0.0003048"))
        for p, cost in zip(PERCENTILES, costs, strict=True):
            rows.append(
                dict(
                    ASSET_OR_LEASE=lease,
                    FIELD="|".join(sorted(fields[lease])),
                    REGION="GoM",
                    ASSET_CLASS=asset,
                    SCOPE=scope,
                    WATER_DEPTH_M=str(depth),
                    ASSET_COUNT=str(count),
                    STRUCTURE_TYPE=types,
                    PIPELINE_KM=km,
                    UNIT="lease total",
                    CURRENCY="USD",
                    ESTIMATE_USD_MM=_millions(cost + fixed),
                    ESTIMATE_LOCAL_MM="",
                    DETERMINISTIC_USD_MM=_millions(fixed),
                    PERCENTILE=p,
                    PRICE_BASIS="undisclosed",
                    BASIS_YEAR="",
                    SOURCE_TITLE="BSEE Decommissioning Cost Estimates",
                    SOURCE_URL=SOURCES["decomcost"],
                    TABLE_REFERENCE=f"mv_decom_cost_totals LSE {category} {p}_COST + DTR_COST",
                    ACCESSED_DATE=retrieved.isoformat(),
                )
            )
    if expected or not rows:
        raise ValueError(f"Incomplete deepwater totals ({len(expected)} missing)")
    return sorted(rows, key=lambda r: (r["ASSET_OR_LEASE"], r["TABLE_REFERENCE"]))
