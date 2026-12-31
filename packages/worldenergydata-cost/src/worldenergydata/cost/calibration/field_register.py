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
from ..scope_crosscheck import _number
from ..timeseries.back_allocation import DevelopmentType
from ..timeseries.dataset import SANCTIONED_CSV, TIMESERIES_CSV, _opt_float, _opt_int

CURATED = Path("data/modules/cost/curated")

# Enauta's full-field approval includes the production unit. The later
# charter is a separate scenario. Recheck the inference if the note changes.
_ATLANTA_BASIS = (
    "board-approved full-development investment (Feb 2022) incl. ~$500MM production unit "
    "and $100MM post-startup; FPSO later sold to Yinson with 15-yr charter "
    "(mixed capex/charter outturn noted)"
)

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
    """Classify a project name and basis text. Unrecognised wording stays unknown."""
    if not isinstance(name, str) or not isinstance(description, str):
        raise ValueError("project name and cost basis must be text")
    if (
        name == "Atlanta Full Field (Definitive System)"
        and description == _ATLANTA_BASIS
    ):
        return "inferred gross"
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
    fid: int | None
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
        """Accept nonnegative whole years or None for either missing date."""
        fid, start = self.fid, self.first_oil
        if fid is not None:
            fid = _number(fid, "fid", integer=True)
        if start is not None:
            start = _number(start, "first_oil", integer=True)
        if fid is None or start is None:
            return None
        return int(start) - int(fid) if fid <= start < TARGET_YEAR else None


def _exclusion(row: dict, basis: str) -> str:
    """First exclusion for a CSV row of strings and its inferred ownership category."""
    if basis not in ("gross", "inferred gross", "net", "lease", "unknown"):
        raise ValueError("invalid cost basis")
    required = (
        "CAPEX_BASIS",
        "SANCTIONED_CAPEX_USD_MM",
        "SCOPE_IS_OFFSHORE_ONLY",
        "QUOTED_TEXT",
    )
    if not isinstance(row, dict) or not all(
        isinstance(row.get(k), str) for k in required
    ):
        raise ValueError("expected a register row with text fields")
    text = row["CAPEX_BASIS"]
    amount = _opt_float(row["SANCTIONED_CAPEX_USD_MM"])
    if amount is None or _number(amount, "sanction") == 0:
        return "no positive USD sanction"
    if row["SCOPE_IS_OFFSHORE_ONLY"].lower() != "true":
        return "includes onshore scope"
    if _bound_reason(text) or re.search(
        r"(more than|less than|just over|at least|up to) (?:US\$|\$|USD )",
        row["QUOTED_TEXT"],
        re.I,
    ):
        return "cost bound"
    if text != _ATLANTA_BASIS and re.search(
        r"outturn|first-oil release|post-fid|programme|across three fids", text, re.I
    ):
        return "different stage or programme"
    if basis not in ("gross", "inferred gross"):
        return "unknown ownership" if basis == "unknown" else basis
    return ""


def load_register() -> list[Project]:
    """Read the curated CSVs with optional whole years and counts.

    Blank measurements stay unknown. Supplied measurements must be finite
    and nonnegative. Escalation requires a price year for every valued row.
    """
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
        measurements = {}
        for key in (
            "WATER_DEPTH_M",
            "RECOVERABLE_RESOURCE_MMBOE",
            "PEAK_PRODUCTION_BOEPD",
        ):
            value = _opt_float(row[key])
            measurements[key] = None if value is None else _number(value, key)
        table.append(
            Project(
                name=name,
                region=row["REGION"],
                depth_m=measurements["WATER_DEPTH_M"],
                volume_mmboe=measurements["RECOVERABLE_RESOURCE_MMBOE"],
                peak_boepd=measurements["PEAK_PRODUCTION_BOEPD"],
                wells=_opt_int(row["WELL_COUNT"]),
                concept=concept,
                host=_host(concept, row["HOST_TYPE"]),
                fid=_opt_int(row["FID_YEAR"]),
                first_oil=_opt_int(row["FIRST_OIL_YEAR"]),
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
