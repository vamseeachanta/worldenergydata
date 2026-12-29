"""One row per public register project, including rows without usable costs."""

from __future__ import annotations

import csv
import re
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import TextIO

from ..benchmarks import _bound_reason
from ..escalation import TARGET_YEAR, build_projects
from ..timeseries.back_allocation import DevelopmentType
from ..timeseries.dataset import SANCTIONED_CSV, TIMESERIES_CSV

CURATED = Path("data/modules/cost/curated")

# These register descriptions specify a gross amount AND discuss another
# amount or lease treatment. Only the secondary wording may be disregarded.
_SECONDARY = {
    "Kikeh": "capitalized fpso lease costs",
    "Frade (BC-4)": "fpso under sbm lease-and-operate (charter treatment noted)",
    "Shenzi": "bhp net share",
    "Tamar (Phase 1)": "net to noble",
    "Golden Eagle Area": "nexen share",
    "Tubular Bells": "excludes the third-party-owned leased spar",
    "TEN (Tweneboa-Enyenra-Ntomme)": "leased fpso separate",
    "Greater Enfield": "net to mepau",
    "Liza Phase 1": "lease capitalization for the fpso",
    "Liza Phase 2": "lease capitalization for the liza unity fpso",
    "Scarborough (incl. Pluto Train 2)": "woodside share",
    "Trion": "excludes the forecast lease amount for the leased fso",
    "Maromba": "capex under fpso sale-leaseback",
    "Tiber-Guadalupe": "gross = net",
}


def cost_basis(name: str, description: str) -> str:
    """Infer ownership conservatively from CAPEX_BASIS, never from the host."""
    text = description.casefold().replace("_", " ")
    if text.startswith(("not disclosed", "not a capex", "nok only", "gbp only")):
        return "unknown"
    if name in _SECONDARY:
        primary, _, rest = text.partition(_SECONDARY[name])
        if re.search(r"\bgross\b", primary) and re.search(
            r"\b(costs?|capex|investment|capital expenditure)\b", primary
        ):
            text = primary + rest
    if re.search(r"\b(net|share|equity|working interest)\b", text):
        return "net"
    if re.search(r"\b(leas\w*|charter\w*|rental)\b", text):
        return "lease"
    if re.search(r"\b(?:not (?:a )?|non[- ])gross|\b(?:award|contract value)\b", text):
        return "unknown"
    if re.search(r"\bgross\b", text):
        return "gross"
    # Project-wide commitments whose register text does not say 'gross'.
    if text.startswith(
        (
            "total project cost ",
            "joint investment for ",
            "capital expenditure to reach full capacity ",
            "board-approved fdp capital expenditure ",
            "project budget per operator fid ",
            "development cost per operator sanction release ",
            "total development capex, ",
        )
    ):
        return "inferred gross"
    return "unknown"


def _host(concept: str, description: str) -> str:
    """Primary new host, or the receiving installation for a tieback."""
    text = description.casefold()
    if "flng" in text and "fpso" not in text:
        return "flng"
    if concept != "subsea_tieback":
        return concept.removeprefix("new_host_")
    for token, host in (
        ("onshore", "onshore"),
        ("semi", "semi"),
        ("tlp", "tlp"),
        ("fpso", "fpso"),
        ("platform", "platform"),
    ):
        if token in text:
            return host
    return "unknown"


@dataclass(frozen=True)
class Money:
    nominal: float
    year: int
    usd_mm_2026: float
    index: str
    year_assumed: bool


def _money(row: dict) -> Money | None:
    if not row["CAPEX_USD_MM_2026"]:
        return None
    return Money(
        float(row[row["NOMINAL_COST_COLUMN"]]),
        int(row["INDEX_BASE_YEAR"]),
        float(row["CAPEX_USD_MM_2026"]),
        row["INDEX_USED"],
        row["ESCALATION_NOTE"].startswith("FID year fallback"),
    )


@dataclass(frozen=True)
class Project:
    name: str
    region: str
    depth_m: float | None
    volume_mmboe: float | None
    peak_boepd: float | None
    wells: int | None
    concept: str
    host: str
    fid: int
    first_oil: int | None
    basis: str
    basis_text: str
    offshore_only: bool
    sanction: Money | None
    actual: Money | None
    exclusion: str
    source_url: str
    accessed: str
    notes: str

    @property
    def cost(self) -> float | None:
        """Only comparable, positive, gross offshore sanction labels."""
        if (
            self.exclusion
            or not self.offshore_only
            or not self.sanction
            or self.basis not in ("gross", "inferred gross")
        ):
            return None
        return self.sanction.usd_mm_2026

    @property
    def lead_years(self) -> int | None:
        # Calendar-year proxy. The register does not flag confirmed starts.
        if self.first_oil is not None and self.fid <= self.first_oil < TARGET_YEAR:
            return self.first_oil - self.fid
        return None


def _exclusion(row: dict, basis: str) -> str:
    text = row["CAPEX_BASIS"]
    if not row["SANCTIONED_CAPEX_USD_MM"] or float(row["SANCTIONED_CAPEX_USD_MM"]) <= 0:
        return "no positive USD sanction"
    if row["SCOPE_IS_OFFSHORE_ONLY"].lower() != "true":
        return "includes onshore scope"
    if _bound_reason(text) or re.search(
        r"(more than|less than|just over|at least|up to) (?:US\$|\$|USD )",
        row["QUOTED_TEXT"],
        re.I,
    ):
        return "cost bound"
    if re.search(
        r"outturn|first-oil release|post-fid|programme|across three fids", text, re.I
    ):
        return "different stage or programme"
    if basis not in ("gross", "inferred gross"):
        return "unknown ownership" if basis == "unknown" else basis
    return ""


def load_register() -> list[Project]:
    """Rebuild from the curated nominal register and its public escalation inputs."""
    rows = build_projects(
        CURATED / SANCTIONED_CSV,
        CURATED / TIMESERIES_CSV,
        CURATED / "sanctioned_project_cost_years.csv",
    )
    actuals = {
        r["PROJECT"]: _money(r)
        for r in rows
        if r["NOMINAL_COST_COLUMN"] == "ACTUAL_COST_USD_MM"
    }
    table = []
    for row in rows:
        if row["NOMINAL_COST_COLUMN"] != "SANCTIONED_CAPEX_USD_MM":
            continue
        name = row["PROJECT"]
        concept = DevelopmentType(row["DEVELOPMENT_TYPE"]).value
        basis = cost_basis(name, row["CAPEX_BASIS"])
        table.append(
            Project(
                name=name,
                region=row["REGION"],
                depth_m=float(row["WATER_DEPTH_M"]) if row["WATER_DEPTH_M"] else None,
                volume_mmboe=(
                    float(row["RECOVERABLE_RESOURCE_MMBOE"])
                    if row["RECOVERABLE_RESOURCE_MMBOE"]
                    else None
                ),
                peak_boepd=(
                    float(row["PEAK_PRODUCTION_BOEPD"])
                    if row["PEAK_PRODUCTION_BOEPD"]
                    else None
                ),
                wells=int(row["WELL_COUNT"]) if row["WELL_COUNT"] else None,
                concept=concept,
                host=_host(concept, row["HOST_TYPE"]),
                fid=int(row["FID_YEAR"]),
                first_oil=int(row["FIRST_OIL_YEAR"]) if row["FIRST_OIL_YEAR"] else None,
                basis=basis,
                basis_text=row["CAPEX_BASIS"],
                offshore_only=row["SCOPE_IS_OFFSHORE_ONLY"].lower() == "true",
                sanction=_money(row),
                actual=actuals.get(name),
                exclusion=_exclusion(row, basis),
                source_url=row["SOURCE_URL"],
                accessed=row["ACCESSED_DATE"],
                notes=row["NOTES"],
            )
        )
    if len({p.name for p in table}) != len(table):
        raise ValueError("duplicate register project")
    return table


def write_table(projects: list[Project], stream: TextIO) -> None:
    """Emit the single project table as CSV. Missing values stay blank."""
    amounts = ("sanction", "actual")
    columns = [f.name for f in fields(Project) if f.name not in amounts]
    columns.extend(f"{key}_{f.name}" for key in amounts for f in fields(Money))
    columns.append("model_cost_usd_mm_2026")
    writer = csv.DictWriter(stream, columns, lineterminator="\n")
    writer.writeheader()
    for project in projects:
        row = asdict(project)
        for key in amounts:
            money = row.pop(key)
            if money:
                row.update({f"{key}_{k}": v for k, v in money.items()})
        writer.writerow(dict(row, model_cost_usd_mm_2026=project.cost))


if __name__ == "__main__":
    write_table(load_register(), sys.stdout)
