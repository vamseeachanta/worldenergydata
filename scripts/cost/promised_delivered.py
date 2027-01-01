"""Build the September 2026 approval comparison. See PROMISED_DELIVERED.md."""

from __future__ import annotations

import argparse
import calendar
import csv
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from zipfile import ZipFile

import pandas as pd

from worldenergydata.common.units import MCF_PER_BOE_REPORTING, GasUnits, OilUnits
from worldenergydata.cost.calibration.field_register import cost_basis
from worldenergydata.cost.escalation import CostEscalator
from worldenergydata.cost.sanctioned_register import load_register
from worldenergydata.cost.timeseries.dataset import TIMESERIES_CSV, read_timeseries_csv
from worldenergydata.lower_tertiary.v30_reproducer import load_ogor_archives
from worldenergydata.sodir.production.monthly_loader import MonthlyProductionLoader

COST = Path("data/modules/cost")
CUTOFF = 202609
START = 2006  # Before the earliest Gulf field start in this sample.
SODIR = (
    "https://factpages.sodir.no/public?/Factpages/external/tableview/"
    "field_production_monthly&rs:Command=Render&rc:Toolbar=false&rc:Parameters=f"
    "&IpAddress=not_used&CultureCode=en&rs:Format=CSV&Top100=false"
)


def fetch(directory: Path) -> None:
    """Save the public inputs separately from the published comparison."""
    import requests

    directory.mkdir(exist_ok=True, parents=True)
    sources = {
        "deep.zip": "https://www.data.bsee.gov/Other/Files/DeepQualRawData.zip",
        "sodir.csv": SODIR,
        "fx.csv": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=AEXNOUS",
    }
    for year in range(START, 2027):
        name = f"ogora{year}delimit.zip"
        sources[name] = "https://www.data.bsee.gov/Production/Files/" + name
    for name, url in sources.items():
        response = requests.get(url, timeout=90)
        # Until the year is final, BSEE serves HTML at the dated address.
        if name == "ogora2026delimit.zip" and not response.content.startswith(b"PK"):
            response = requests.get(url.replace("2026delimit", "delimit"), timeout=90)
        response.raise_for_status()
        (directory / name).write_bytes(response.content)


def gulf_year(directory: Path, year: int) -> pd.DataFrame:
    """Read every completion. Preserve the BOEM field, not the lease block."""
    data = load_ogor_archives(directory, year, year)
    if not data.date.dt.year.eq(year).all() or data.MON_G_PROD_VOL.isna().any():
        raise ValueError(f"Check OGOR-A dates and gas for {year}")
    monthly = pd.DataFrame(
        {
            "code": data.BOEM_FIELD.str.strip(),
            "ym": data.PRODUCTION_DATE,
            "oil": data.MON_O_PROD_VOL,
            "boe": data.MON_O_PROD_VOL + data.MON_G_PROD_VOL / MCF_PER_BOE_REPORTING,
        }
    )
    return monthly.groupby(["code", "ym"], as_index=False).sum()


def gulf(directory: Path) -> pd.DataFrame:
    years = []
    for year in range(START, 2027):
        frame = gulf_year(directory, year)
        expected = range(year * 100 + 1, min(year * 100 + 12, CUTOFF) + 1)
        if not set(expected).issubset(frame.ym):
            raise ValueError(f"Incomplete OGOR-A archive for {year}")
        years.append(frame)
    return pd.concat(years, ignore_index=True)


def norway(path: Path) -> pd.DataFrame:
    """Apply the same gas convention to Sodir saleable products."""
    loader = MonthlyProductionLoader()
    records = []
    with path.open(encoding="utf-8-sig") as stream:
        for raw in csv.DictReader(stream):
            row = loader.parse_raw_record(raw)
            oil = row["oil_sm3"] * OilUnits.SM3_TO_BBL
            liquids = (row["ngl_sm3"] + row["condensate_sm3"]) * OilUnits.SM3_TO_BBL
            mcf = row["gas_sm3"] * GasUnits.SM3_TO_SCF / 1000
            records.append(
                {
                    "name": raw["prfInformationCarrier"],
                    "code": raw["prfNpdidInformationCarrier"],
                    "ym": row["year"] * 100 + row["month"],
                    "oil": oil,
                    "boe": oil + liquids + mcf / MCF_PER_BOE_REPORTING,
                }
            )
    data = pd.DataFrame(records)
    if not (data.ym % 100).between(1, 12).all():
        raise ValueError("Check Sodir months and cutoff")
    return data


def production(data: pd.DataFrame, codes: tuple[str, ...], basis: str) -> dict:
    """Retain signed revisions and require every code in every full-year month."""
    rows = data[data.code.isin(codes) & (data.ym <= CUTOFF)]
    if rows.duplicated(["code", "ym"]).any() or rows[["oil", "boe"]].isna().any().any():
        raise ValueError(f"Duplicate month or missing production for {codes}")
    by_code = rows.groupby("code").boe.sum() / 1e6
    for code in codes:
        if by_code.get(code, 0) <= 0:
            raise ValueError(f"No production for {code}")
    monthly = rows.groupby("ym")[["oil", "boe"]].sum()
    first = int(monthly.index[monthly.boe != 0][0])
    # A missing report from one field must not be hidden by its partner.
    complete = rows.groupby("ym").size().eq(len(codes))
    reported = monthly.loc[complete & (monthly.index >= first)]
    years = reported.groupby(reported.index // 100)
    annual = years.sum().loc[years.size() == 12]
    daily = annual.div(
        [366 if calendar.isleap(y) else 365 for y in annual.index], axis=0
    )
    best = int(daily[basis].idxmax()) if not daily.empty else None
    months = (CUTOFF // 100 - first // 100) * 12 + CUTOFF % 100 - first % 100 + 1
    return {
        "first_production": f"{first // 100}-{first % 100:02d}",
        "produced_mmboe": by_code.sum(),
        "by_code_mmboe": (
            "+".join(f"{by_code[c]:.4f}" for c in codes) if len(codes) > 1 else ""
        ),
        "oil_million_bbl": monthly.oil.sum() / 1e6,
        "years_on_production": months / 12,
        "best_year": best,
        "best_per_day": daily.at[best, basis] if best is not None else None,
        "best_boepd": daily.boe.max() if best is not None else None,
        "rate_basis": basis,
    }


# Exact project keys against regulator names. The IDs themselves come from the
# two regulators. No prefix matches, lease-to-field guesses or phase stacking.
GULF = {
    "Atlantis (Phase 1)": ("Atlantis",),
    "Shenzi": ("Shenzi",),
    "Big Foot": ("Big Foot",),
    "Jack/St. Malo (initial phase)": ("Jack", "Saint Malo"),
    "Tubular Bells": ("Tubular Bells",),
    "Stampede": ("Stampede",),
    "Appomattox": ("Appomattox", "Vicksburg A"),
    "Vito": ("Vito",),
    "Anchor": ("Anchor",),
    "Shenandoah": ("Shenandoah",),
    "Whale": ("Whale",),
    "Ballymore": ("Ballymore",),
}
NCS = {
    "Martin Linge (ex-Hild)": "MARTIN LINGE",
    "Johan Castberg": "JOHAN CASTBERG",
    "Johan Sverdrup Phase 2": "JOHAN SVERDRUP",
    "Breidablikk": "BREIDABLIKK",
    "Utgard": "UTGARD",
    "Oda": "ODA",
    "Skogul (ex-Storklakken)": "SKOGUL",
    "Tyrving (ex-Trell & Trine)": "TYRVING",
    "Eirin": "EIRIN",
    "Bauge": "BAUGE",
    "Fenja": "FENJA",
    "Halten East": "HALTEN ØST",
    "Verdande": "VERDANDE",
    "Nova": "NOVA",
    "Hanz development (2021 revised solution)": "HANZ",
}

# Receiving facility from HOST_TYPE, checked against Sodir fclKind.
TIEBACK_HOSTS = {
    "Ballymore": ("Blind Faith", "semi"),
    "Breidablikk": ("Grane", "fixed"),
    "Utgard": ("Sleipner T", "fixed"),
    "Oda": ("Ula PP", "fixed"),
    "Skogul (ex-Storklakken)": ("Alvheim FPSO", "fpso"),
    "Tyrving (ex-Trell & Trine)": ("Alvheim FPSO", "fpso"),
    "Eirin": ("Gina Krog", "fixed"),
    "Bauge": ("Njord A", "semi"),
    "Fenja": ("Njord A", "semi"),
    "Halten East": ("Åsgard B", "semi"),
    "Verdande": ("Norne FPSO", "fpso"),
    "Nova": ("Gjøa", "semi"),
    "Hanz development (2021 revised solution)": ("Ivar Aasen", "fixed"),
}

# Alternative publisher pages where the register link documents only the cost,
# or the approval and startup figures differ. Accessed 2026-12-30.
SOURCES = {
    "Atlantis (Phase 1)": "https://www.bhp.com/news/media-centre/releases/2002/05/bhp-billiton-advances-development-of-atlantis-oil-and-gas-field-in-gulf-of-mexico",
    "Shenzi": "https://www.bhp.com/-/media/bhp/documents/investors/news/shenzibriefingpaper.pdf",
    "Big Foot": "https://www.chevron.com/-/media/chevron/projects/documents/BigFoot-Factsheet.pdf",
    "Jack/St. Malo (initial phase)": "https://chevroncorp.gcs-web.com/news-releases/news-release-details/chevron-sanctions-jackst-malo-project-gulf-mexico",
    "Tubular Bells": "https://www.ogj.com/drilling-production/production-operations/article/17266187/hess-proceeds-with-tubular-bells-field-development-in-gulf",
    "Martin Linge (ex-Hild)": "https://totalenergies.com/newsroom/total-launches-hild-field-development-north-sea-norway/?lang=eng",
    "Oda": "https://www.centrica.com/media-centre/news/2016/centrica-submits-development-plan-for-oda-field/",
    "Utgard": "https://www.equinor.com/news/archive/utgard-byrding-approved-authorities",
    "Nova": "https://wintershalldea.com/sites/default/files/media/user-47/files/181001_PI_18_21_Nova_PDO_approval_en%20%281%29.pdf",
    "Johan Castberg": "https://www.equinor.com/news/archive/05dec2017-johan-castberg",
}
# Single design capacities in the approval sources above, in barrels of oil/day.
OIL_DESIGNS = {
    "Atlantis (Phase 1)": 150000,
    "Shenzi": 100000,
    "Big Foot": 75000,
    "Jack/St. Malo (initial phase)": 170000,
}
OIL_RATES = {
    "Anchor",
    "Ballymore",
    "Stampede",
    "Johan Castberg",
    "Johan Sverdrup Phase 2",
}
PHASES = {
    "Atlantis (Phase 1)": "Phase 3",
    "Shenzi": "Shenzi North",
    "Jack/St. Malo (initial phase)": "St. Malo water injection",
    "Shenandoah": "Expansion sanctioned",
    "Johan Sverdrup Phase 2": "Phase 2 included in design",
    "Halten East": "Two phases in plan",
}
QUALIFIERS = {
    "Atlantis (Phase 1)": "Pre-sanction cost floor",
    "Shenzi": "Register midpoint of 350–400",
    "Big Foot": "Volume floor",
    "Jack/St. Malo (initial phase)": "Volume floor. Initial cost only",
    "Tubular Bells": "Volume floor. Cost excludes leased spar. Peak range 40000–45000 boe/d",
    "Stampede": "Volume ceiling",
    "Appomattox": "Combined approval including Vicksburg",
    "Anchor": "Volume floor. Stage 1 cost",
    "Shenandoah": "Phase 1 target reported at ramp-up",
    "Ballymore": "Volume floor",
    "Johan Castberg": "450–650 million boe at approval. Oil design reported at startup",
    "Johan Sverdrup Phase 2": "Full-field plateau ceiling. Phase-only cost withheld",
    "Utgard": "Whole-field approval. Norway output only",
    "Breidablikk": "Oil promise. Share uses oil only",
    "Eirin": "Cost floor",
    "Fenja": "Pil only",
    "Hanz development (2021 revised solution)": "Gross inferred from total partnership investment",
}


@dataclass(frozen=True)
class Approval:
    project: str
    group: str
    volume: float | None
    peak: float | None
    cost: float | None
    source: str
    year: int | None
    factor: float | None
    fx: float | None = None


def approvals(fx: dict[int, float]) -> list[Approval]:
    """Take only whole-field promises and gross, scope-matched budgets."""
    index = CostEscalator(read_timeseries_csv(COST / "curated" / TIMESERIES_CSV))
    result = []
    with (COST / "curated/sanctioned_projects_2026.csv").open() as stream:
        for row in csv.DictReader(stream):
            name = row["PROJECT"]
            if name not in GULF and name not in NCS:
                continue
            if row["NOMINAL_COST_COLUMN"] != "SANCTIONED_CAPEX_USD_MM":
                continue
            cost = year = rate = factor = None
            if (
                row["CAPEX_USD_MM_2026"]
                and cost_basis(name, row["CAPEX_BASIS"]) == "gross"
            ):
                cost = float(row["CAPEX_USD_MM_2026"])
                year = int(row["INDEX_BASE_YEAR"])
                factor = float(row["ESCALATION_FACTOR"])
            # Gross NOK budgets in the curated QUOTED_TEXT. Exclude revisions.
            nok = {"Johan Castberg": (49000, 2017), "Breidablikk": (18600, 2021)}
            if name in nok:
                amount, year = nok[name]
                rate = fx[year]
                factor = index.factor(year).factor
                cost = amount / rate * factor
            result.append(
                Approval(
                    name,
                    row["DEVELOPMENT_TYPE"],
                    float(row["RECOVERABLE_RESOURCE_MMBOE"] or 0) or None,
                    float(row["PEAK_PRODUCTION_BOEPD"] or 0) or OIL_DESIGNS.get(name),
                    cost,
                    SOURCES.get(name, row["SOURCE_URL"]),
                    year,
                    factor,
                    rate,
                )
            )

    for project in load_register(tranches=("americas", "europe")):
        name = project.project
        if name not in NCS:
            continue
        year = project.money_year
        cost = rate = factor = None
        gross = cost_basis(name, project.capex_scope) == "gross"
        if name == "Hanz development (2021 revised solution)":
            gross = project.capex_basis.startswith("Operator-stated total investments")
        if year and project.scope_is_offshore_only and gross:
            amount = project.capex_usd_mm
            if amount is None and project.currency == "NOK" and project.capex_announced:
                rate = fx[year]
                amount = project.capex_announced / rate
            if amount:
                factor = index.factor(year).factor
                cost = amount * factor
        volume = project.quantities["recoverable_resource_mmboe"]
        peak = project.quantities["peak_production_boepd"]
        # These staging figures are startup estimates. Use the published plans.
        if name == "Oda":
            volume, peak = 48, 35000
        if name == "Utgard":
            volume, peak = 56, None
        result.append(
            Approval(
                name,
                project.development_type,
                volume,
                peak,
                cost,
                SOURCES.get(name, project.source_url),
                year,
                factor,
                rate,
            )
        )
    names = [a.project for a in result]
    if set(names) != GULF.keys() | NCS.keys() or len(set(names)) != len(names):
        raise ValueError("Missing or duplicate approved project. Review scope.")
    return result


def gulf_fields(path: Path) -> pd.DataFrame:
    """Use BSEE field dates to avoid counting appraisal tests as startup."""
    with ZipFile(path) as archive:
        with archive.open("DeepQualRawData/mv_deep_water_field_leases.txt") as f:
            fields = pd.read_csv(
                f, usecols=["FLD_NICK_NAME", "FIELD_NAME_CODE", "FLD_FIRST_PROD"]
            )
    fields = fields.drop_duplicates()
    # Only review codes in this sample. Multiple leases per field are normal.
    names = {name for group in GULF.values() for name in group}
    codes = fields.loc[fields.FLD_NICK_NAME.isin(names), "FIELD_NAME_CODE"]
    matched = fields[fields.FIELD_NAME_CODE.isin(codes)]
    if (
        matched.FIELD_NAME_CODE.duplicated().any()
        or matched.FLD_NICK_NAME.duplicated().any()
    ):
        raise ValueError("Shared or ambiguous field. Review the BSEE names.")
    return matched.set_index("FLD_NICK_NAME").loc[sorted(names)]


def compare(
    approval: Approval, data: pd.DataFrame, codes: tuple[str, ...], field: str
) -> dict:
    """Only form ratios on like-for-like units and development boundaries."""
    name = approval.project
    basis = "oil" if name in OIL_RATES or name in OIL_DESIGNS else "boe"
    result = production(data, codes, basis)
    volume = approval.volume
    oil_only = name == "Breidablikk"
    actual = result["oil_million_bbl" if oil_only else "produced_mmboe"]
    best = result["best_per_day"]
    if approval.group == "subsea_tieback":
        host, group = TIEBACK_HOSTS[name]
    else:
        host, group = "", approval.group.removeprefix("new_host_")
    return {
        "field": field,
        "host_group": group,
        "development_type": approval.group,
        "receiving_host": host,
        "country": "USA" if name in GULF else "Norway",
        "codes": "+".join(codes),
        "through": "2026-09",
        "first_production": result["first_production"],
        "promised_million": volume,
        "volume_unit": ("oil bbl" if oil_only else "boe") if volume else "",
        "source": approval.source,
        "produced_mmboe": result["produced_mmboe"],
        "share": actual / volume if volume and name != "Utgard" else None,
        "years_on_production": result["years_on_production"],
        "best_year": result["best_year"],
        "best_per_day": best,
        "best_boepd": result["best_boepd"],
        "design_peak_per_day": approval.peak,
        "rate_basis": basis,
        "peak_ratio": (
            best / approval.peak if approval.peak and best is not None else None
        ),
        "cost_2026_usd_m": approval.cost,
        "usd_per_promised": (
            approval.cost / volume if approval.cost and volume else None
        ),
        "later_phases": PHASES.get(name, ""),
        "scope": QUALIFIERS.get(name, ""),
        "oil_million_bbl": result["oil_million_bbl"],
        "by_code_mmboe": result["by_code_mmboe"],
        "project": name,
        "cost_base_year": approval.year if approval.cost else None,
        "nok_per_usd": approval.fx,
        "escalation_factor": approval.factor,
        "accessed": "2026-12-30",
    }


def build(directory: Path, us: pd.DataFrame, no: pd.DataFrame) -> list[dict]:
    """One row per field or inseparable approval. Fail on identity drift."""
    names = gulf_fields(directory / "deep.zip")
    with (directory / "fx.csv").open() as stream:
        fx = {
            int(r["observation_date"][:4]): float(r["AEXNOUS"])
            for r in csv.DictReader(stream)
        }
    if no.ym.max() < CUTOFF:
        raise ValueError("Sodir export ends before the comparison")
    rows = []
    seen = set()
    for a in approvals(fx):
        if not (a.volume or a.peak):
            raise ValueError(f"No published promise for {a.project}")
        if a.project in GULF:
            targets = GULF[a.project]
            field = " + ".join(targets).replace("Saint Malo", "St. Malo")
            selected = names.loc[list(targets)]
            codes = tuple(selected.FIELD_NAME_CODE)
            starts = pd.to_datetime(selected.FLD_FIRST_PROD.dropna())
            # DeepQual has no field date yet for Shenandoah. The project
            # source dates commercial production to July, after a well test.
            start = int(starts.min().strftime("%Y%m")) if len(starts) else 0
            if a.project == "Shenandoah":
                start = 202507
            data = us[us.ym >= start]
        else:
            field = NCS[a.project].title()
            codes = (no.loc[no.name == NCS[a.project], "code"].unique().item(),)
            data = no
        if seen.intersection(codes):
            raise ValueError(f"Overlapping regulatory codes for {a.project}")
        seen.update(codes)
        rows.append(compare(a, data, codes, field))
    return sorted(rows, key=lambda r: (r["country"] != "USA", r["field"]))


METRICS = {
    "produced_mmboe": "Produced (million boe)",
    "years_on_production": "Years",
    "promised_million": "Promised (million boe)",
    "share": "Share",
    "best_boepd": "Best full year (boe/day)",
    "design_peak_per_day": "Design (boe/day)",
    "peak_ratio": "Best / design",
    "cost_2026_usd_m": "Cost (million 2026 USD)",
    "usd_per_promised": "2026 USD/promised boe",
}


def medians(rows: list[dict]) -> dict:
    groups = {}
    for host in sorted({r["host_group"] for r in rows}):
        members = [r for r in rows if r["host_group"] == host]
        if len(members) < 5:
            continue
        group = {"fields": len(members)}
        for metric in METRICS:
            values = []
            for row in members:
                if row.get(metric) in (None, ""):
                    continue
                if metric == "design_peak_per_day" and row["rate_basis"] != "boe":
                    continue
                if (
                    metric in ("promised_million", "usd_per_promised")
                    and row["volume_unit"] != "boe"
                ):
                    continue
                values.append(float(row[metric]))
            if len(values) >= 5:
                group[metric] = (len(values), median(values))
        groups[host] = group
    return groups


def median_table(rows: list[dict]) -> str:
    """Render counts alongside medians, with a separate threshold per column."""
    groups = medians(rows)
    lines = [
        "| Host group | Fields | Measure | Fields used | Median |",
        "|---|---:|---|---:|---:|",
    ]
    for host, stats in groups.items():
        for key, label in METRICS.items():
            if key in stats:
                count, value = stats[key]
                display = (
                    f"{value:.1%}"
                    if key in ("share", "peak_ratio")
                    else f"{value:,.2f}"
                )
                label_host = {"fixed": "Fixed platform", "semi": "Semisubmersible"}.get(
                    host, host
                )
                lines.append(
                    f"| {label_host} | {stats['fields']} | {label} | {count} | {display} |"
                )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument(
        "--fetch", action="store_true", help="Download public files first"
    )
    parser.add_argument("--output", type=Path, default=COST / "promised_delivered.csv")
    args = parser.parse_args()
    if args.fetch:
        fetch(args.inputs)
    rows = build(args.inputs, gulf(args.inputs), norway(args.inputs / "sodir.csv"))
    with args.output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {k: f"{v:.9g}" if isinstance(v, float) else v for k, v in row.items()}
            )
    print(median_table(rows))


if __name__ == "__main__":
    main()
