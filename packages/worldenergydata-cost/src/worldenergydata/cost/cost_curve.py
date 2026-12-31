"""Rough estimates from published project costs, with equal weight for each project.

Run `python -m worldenergydata.cost.cost_curve` for the groups and hand checks,
or append e.g. `lng_plant 5` for a 5 Mtpa estimate. Run from the repo root or
supply --root. Costs are millions of USD. With MMboe, Mtpa and MW respectively
the unit costs are USD/boe, USD per tonne/year and USD million/MW.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
from collections import defaultdict
from collections.abc import Callable, Iterable
from numbers import Real
from pathlib import Path
from statistics import median, quantiles

from worldenergydata.cost import megaprojects as mp
from worldenergydata.cost.data_collection.operator_statement_registry import (
    validate_url,
)
from worldenergydata.cost.escalation import CostEscalator
from worldenergydata.cost.sanctioned_register import load_register
from worldenergydata.cost.scope_crosscheck import _number
from worldenergydata.cost.timeseries.dataset import TIMESERIES_CSV, read_timeseries_csv

LNG = {
    "liquefaction_plant": "lng_plant",
    "integrated_upstream": "lng_with_field",
    "unknown": "lng_unknown",
    "epc_only": "lng_epc_only",
}
CAMPUS = {"true": "campus_with_it", "false": "campus_without_it", "": "campus_unknown"}
GROUPS = ("offshore", *LNG.values(), *CAMPUS.values())

# Kept in the registers and the mixed hand checks, but not used to forecast:
# the published cost is not comparable with the group's cost basis or size.
NOT_COMPARABLE = {
    "Atlantis (Phase 1)": (
        "Pre-sanction floor estimate: BHP's May 2002 filing approves FEED and"
        " long-lead items ahead of full sanction."
    ),
    "Tahiti (Phase 1)": (
        "Investment reported by Total at first oil in May 2009, not at sanction."
    ),
    "Oseberg Vestflanken 2": (
        "The register uses the 2018 budget restatement. Equinor's approved"
        " development plan gives NOK 8.2 billion in 2015 money."
    ),
    "Wassana field redevelopment (Licence G10/48)": (
        "The USD 120 million covers facilities only. Valeura prices drilling"
        " separately and distinguishes 20.5 million barrels of total reserves"
        " from about 18 million incremental barrels."
    ),
    "AWS New Carlisle (Project Rainier)": (
        "Indiana's 2024 announcement of 11 billion USD gives no capacity."
        " It is unclear whether it covers Epoch AI's projected 1925 MW of"
        " IT power for Q1 2028."
    ),
    "Microsoft Fairwater (Mount Pleasant)": (
        "The 7.3 billion USD covers two facilities, but the 2347 MW describes"
        " the projected full campus."
    ),
}

_YEAR_BASIS = {
    "fid_year_fallback": "inferred from the FID year; cost statement year not established",
    "stated": "cost statement year",
    "held_decision": "cost statement year selected by the register",
}

# The registers can carry a later volume. Only pair the plan's MMboe with
# the specific announcement that supplies its budget. Keys are (project,
# budget URL); values are (MMboe, plan title, plan URL or None when the
# budget announcement is itself the plan).
_PLAN_RESOURCES = {
    (
        "Balder X / Balder Future",
        "https://varenergi.no/news/plan-to-extend-production-from-the-"
        "balder-area-in-the-north-sea-to-2045/",
    ): (136.0, "Vår Energi, Balder Future development plan, 17 December 2019", None),
    (
        "Oda",
        "https://www.lse.co.uk/rns/FPM/oda-field-development-plan-submission-"
        "ocf2oq94t2nbbul.html",
    ): (42.0, "Faroe Petroleum, Oda development plan, 30 November 2016", None),
    # The start-up release quotes the NOK 3.5 billion plan estimate but gives
    # the later 40 MMboe. The 2016 plan pairs that budget with 56.4 MMboe.
    ("Utgard", "https://www.equinor.com/news/archive/2019-09-17-utgard-stream"): (
        56.4,
        "Offshore Magazine, Statoil outlines plan for Utgard, 9 August 2016",
        "https://www.offshore-mag.com/subsea/article/16768659/"
        "statoil-outlines-plan-for-utgard-in-the-north-sea",
    ),
}


def _plan_sources(plan, url, sources):
    _, title, plan_url = plan
    if plan_url is None:
        return [dict(title=title, url=url, accessed_date="2026-12-30")]
    return [*sources, dict(title=title, url=plan_url, accessed_date="2026-12-30")]


_SUPPLEMENTARY_SOURCES = {
    "Kraken": (
        "EnQuest, 137 MMboe of gross reserves at sanction, 15 November 2013",
        "https://news.cision.com/enquest-plc/r/interim-management-statement,c9498808",
    ),
    "Oseberg Vestflanken 2": (
        "Equinor, Oseberg Vestflanken 2 PDO approval, 14 June 2016",
        "https://www.equinor.com/news/archive/pdo-oseberg-vestflanken2-sanctioned",
    ),
    "Wassana field redevelopment (Licence G10/48)": (
        "Valeura Energy, Wassana redevelopment decision, 14 May 2025",
        "https://www.valeuraenergy.com/news/"
        "final-investment-decision-on-wassana-field-redevelopment",
    ),
}


def _positive(value) -> bool:
    if value in (None, "") or isinstance(value, bool):
        return False
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return False
    return math.isfinite(number) and number > 0


def _interval(rates):
    # Linear interpolation at (n - 1) * p, in ascending cost order.
    deciles = quantiles(rates, n=10, method="inclusive")
    return deciles[0], deciles[8]


def _validate(rates):
    """Hold out even the smallest and largest projects. Size cancels in the ratios."""
    n = len(rates)
    covered = 0
    errors = []
    for i, actual in enumerate(rates):
        peers = rates[:i] + rates[i + 1 :]
        errors.append(abs(median(peers) - actual) / actual)
        if n >= 10:
            low, high = _interval(peers)
            covered += low <= actual <= high
    result = dict(tested=n, median_absolute_error_pct=100 * median(errors))
    if n < 10:
        return dict(result, coverage_pct=None, status="Too few projects for P10 to P90")
    pct = 100 * covered / n
    return dict(
        result,
        covered=covered,
        coverage_pct=pct,
        status="FAIL (coverage below 70%)" if pct < 70 else "PASS",
    )


def cost_curve(
    table: Iterable[dict],
    size_column: str,
    predicate: Callable[[dict], bool] | None = None,
    *,
    cost_column: str = "cost",
) -> dict:
    """Filter project dictionaries, then summarize total cost divided by size.

    Each row needs a unique `project`, a `source_url` or list of `sources`
    with URLs. Column names are nonblank strings. The optional predicate
    selects rows. Omit rows unless both size and cost are positive finite
    Python or NumPy real numbers in consistent units. P10 is the lower
    tenth percentile.
    """
    if not isinstance(table, Iterable) or isinstance(table, (str, bytes, dict)):
        raise TypeError("table must be an iterable of project dictionaries")
    for column in (size_column, cost_column):
        if not isinstance(column, str) or not column.strip():
            raise ValueError("column names must be nonblank strings")
    if predicate is not None and not callable(predicate):
        raise TypeError("predicate must be callable or None")
    projects, sizes, rates = [], [], []
    seen = set()
    for row in table:
        if predicate is not None and not predicate(row):
            continue
        try:
            size = float(_number(row[size_column], size_column))
            cost = float(_number(row[cost_column], cost_column))
        except ValueError:
            continue
        if not size:
            continue
        rate = cost / size
        if not math.isfinite(rate) or rate <= 0:
            continue
        name = row["project"].strip()
        if not name or name in seen:
            raise ValueError(f"blank or duplicate project: {name!r}")
        seen.add(name)
        # A None or NaN cell in a table mixing both citation formats is absent.
        cited = row.get("sources")
        if cited is None or (isinstance(cited, Real) and cited != cited):
            cited = []
        if not isinstance(cited, (list, tuple)) or not all(
            isinstance(s, dict) for s in cited
        ):
            raise ValueError(f"{name}: sources must be a list of dictionaries")
        links = [s.get("url") for s in cited] or [row.get("source_url")]
        if not all(isinstance(link, str) and link.strip() for link in links):
            raise ValueError(f"{name}: missing source")
        for link in links:
            validate_url(link)
        projects.append(row)
        sizes.append(size)
        rates.append(rate)
    n = len(projects)
    if n < 3:
        return {"count": n}
    label = "rough estimate"
    if n < 10:
        label += (
            " with fewer than 10 projects. Only minimum, median and maximum are shown."
        )
    return dict(
        label=label,
        count=n,
        size_range=[min(sizes), max(sizes)],
        **_distribution(rates),
        projects=projects,
    )


def _distribution(rates):
    result = dict(
        minimum=min(rates),
        median=median(rates),
        maximum=max(rates),
        validation=_validate(rates),
    )
    if len(rates) < 10:
        return result
    low, high = _interval(rates)
    return dict(result, p10=low, p50=result["median"], p90=high)


def _read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def _source(row):
    return dict(
        title=row["SOURCE_TITLE"],
        url=row["SOURCE_URL"],
        accessed_date=row["ACCESSED_DATE"],
    )


def _staging_source(row):
    return dict(
        title=row.source_title, url=row.source_url, accessed_date=row.accessed_date
    )


def _world(path: Path, root: Path):
    """Read a joined project CSV and repository root, both pathlib paths.

    Use the volume published with the budget when the join spans revisions.
    """
    if not isinstance(path, Path) or not isinstance(root, Path):
        raise TypeError("path and root must be paths")
    # Never append the input registers to their joined view.
    staging_sources = {}
    for row in _read(path):
        if (
            row["COST_GROSS_NET"].lower() == "net"
            or row["COST_INCLUDES_LNG_PLANT"].lower() != "false"
            or not _positive(row["COST_USD_MM_2026"])
            or not _positive(row["RECOVERABLE_RESOURCE_MMBOE"])
        ):
            continue
        size = float(row["RECOVERABLE_RESOURCE_MMBOE"])
        sources = [_source(row)]
        url = row["COST_SOURCE_URL"]
        plan = _PLAN_RESOURCES.get((row["PROJECT"], url))
        if plan:
            size = plan[0]
            sources = _plan_sources(plan, url, sources)
        elif url and url != row["SOURCE_URL"]:
            # A staging cost can fill a blank in a different primary source.
            if not staging_sources and (path.parent.parent / "staging").is_dir():
                staging_sources = {
                    r.source_url: _staging_source(r) for r in load_register(root)
                }
            credit = dict(
                url=url, title=row.get("COST_SOURCE", "Cost source"), accessed_date=None
            )
            sources.append(staging_sources.get(url, credit))
        if row.get("FX_SOURCE_URL"):
            sources.append(
                dict(
                    title=row["FX_SERIES"],
                    url=row["FX_SOURCE_URL"],
                    accessed_date=row["FX_ACCESSED_DATE"],
                )
            )
        yield dict(
            project=row["PROJECT"],
            size=size,
            nominal=float(row["COST_USD_MM"]),
            usd_2026=float(row["COST_USD_MM_2026"]),
            money_year=int(row["COST_STATEMENT_YEAR"]),
            money_year_basis=_YEAR_BASIS.get(
                row.get("COST_STATEMENT_YEAR_BASIS"), "unknown"
            ),
            scope=row["COST_BASIS"],
            index=row["ESCALATION_INDEX"],
            factor=float(row["ESCALATION_FACTOR"]),
            sources=sources,
        )


def _net_cost(*texts):
    # Use the first explicit basis. A gross total may also quote a net share.
    for text in texts:
        if re.match(r"^(?:operator|partner|equity)[ -]share\b", text, re.I):
            return True
        match = re.search(r"\b(gross|net)\b(?![- ]zero)", text, re.I)
        if match:
            return match[1].lower() == "net"
    return False


def _eligible(scope, basis):
    # The pre-join registers use prose. Onshore processing need not be LNG.
    plant = r"\b(?:flng|liquefaction|lng (?:plant|train|terminal|facilit)|pluto train)"
    clauses = re.split(r"[.,;|()]", scope + "|" + basis)
    return not _net_cost(scope, basis) and not any(
        re.search(plant, clause, re.I)
        and not re.search(r"exclud|outside|not in scope", clause, re.I)
        for clause in clauses
    )


def _legacy_offshore(root: Path, directory: Path, escalator: CostEscalator):
    """Read two pathlib paths (root and curated directory) with a CostEscalator."""
    if not isinstance(root, Path) or not isinstance(directory, Path):
        raise TypeError("root and directory must be paths")
    if not isinstance(escalator, CostEscalator):
        raise TypeError("escalator must be a CostEscalator")
    sanctioned = {
        r["PROJECT"]: r
        for r in _read(directory / "sanctioned_projects_2026.csv")
        if r["NOMINAL_COST_COLUMN"] == "SANCTIONED_CAPEX_USD_MM"
    }
    for name, r in sanctioned.items():
        if (
            _positive(r["CAPEX_USD_MM_2026"])
            and _positive(r["RECOVERABLE_RESOURCE_MMBOE"])
            and _eligible(name, r["CAPEX_BASIS"])
        ):
            basis = "stated"
            if r["ESCALATION_NOTE"].startswith("FID year fallback"):
                basis = "fid_year_fallback"
            elif r["ESCALATION_NOTE"].startswith("Held statement year decision"):
                basis = "held_decision"
            yield dict(
                project=name,
                size=float(r["RECOVERABLE_RESOURCE_MMBOE"]),
                nominal=float(r["SANCTIONED_CAPEX_USD_MM"]),
                usd_2026=float(r["CAPEX_USD_MM_2026"]),
                money_year=int(r["INDEX_BASE_YEAR"]),
                money_year_basis=_YEAR_BASIS[basis],
                scope=r["CAPEX_BASIS"],
                index=r["INDEX_USED"],
                factor=float(r["ESCALATION_FACTOR"]),
                sources=[_source(r)],
            )

    fx = {}
    for row in _read(directory / "fx_annual_rates.csv"):
        key = (row["CURRENCY"], int(row["YEAR"]))
        if key in fx or not _positive(row["RATE"]):
            raise ValueError(f"invalid or duplicate FX rate for {key}")
        rate = float(row["RATE"])
        fx[key] = (
            {"USD_PER_UNIT": rate, "UNITS_PER_USD": 1 / rate}[row["QUOTE"]],
            _source(row),
        )

    for r in load_register(root):
        size = r.quantities["recoverable_resource_mmboe"]
        if (
            not _positive(size)
            or not _positive(r.capex_announced)
            or not r.money_year
            or not _eligible(r.capex_scope, r.project + "|" + r.capex_basis)
        ):
            continue
        sources = [_staging_source(r)]
        name = r.project
        # Match the existing project name but keep the original plan's
        # budget, volume and citation together.
        update = re.match(
            r"UPDATE ROW for existing curated project '([^']+)'", r.capex_basis
        )
        if update:
            name = update[1]
        plan = _PLAN_RESOURCES.get((name, r.source_url))
        if plan:
            size = plan[0]
            sources = _plan_sources(plan, r.source_url, sources)
        amount = r.capex_announced
        if r.currency != "USD":
            if (r.currency, r.money_year) not in fx:
                continue
            rate, source = fx[r.currency, r.money_year]
            amount *= rate
            sources.append(source)
        adjustment = escalator.factor(r.money_year, 2026)
        yield dict(
            project=name,
            size=size,
            nominal=amount,
            money_year=r.money_year,
            money_year_basis=_YEAR_BASIS["stated"],
            usd_2026=amount * adjustment.factor,
            factor=adjustment.factor,
            index=adjustment.index_used,
            # Regional acceptance notes concern the staging register.
            # Show the cost basis here, as the joined table does.
            scope=(
                r.capex_basis
                if r.capex_scope.startswith("Excluded from acceptance")
                else r.capex_scope
            ),
            sources=sources,
        )


def _citations(sources, fields):
    for src in sources:
        supports = fields.intersection(src["SUPPORTS"].split(";"))
        if supports:
            yield dict(
                title=src["PUBLISHER"],
                url=src["URL"],
                accessed_date=src["ACCESSED_DATE"],
                supports=sorted(supports),
                status="opened" if src["ACCESS_RESULT"] == "opened" else "unconfirmed",
            )


def _megaprojects(root, spec, escalator):
    by_id = defaultdict(list)
    for source in mp.load_sources(spec, root):
        by_id[source[spec.key]].append(source)
    for row in mp.load_table(spec, root):
        if spec == mp.LNG:
            prefix = "LATEST_COST" if row["LATEST_COST_MM"] else "ANNOUNCED_COST"
            cost, currency, year = (
                prefix + "_MM",
                prefix + "_CURRENCY",
                prefix + "_MONEY_YEAR",
            )
            size, name = "CAPACITY_MTPA", "LNG_PROJECT"
            group = LNG[row["COST_SCOPE_CLASS"]]
            scope = row["COST_SCOPE"]
            detail = dict(
                cost_basis=prefix.lower(), is_estimate=row[prefix + "_IS_ESTIMATE"]
            )
            fields = {cost, size, "COST_SCOPE", "COST_SCOPE_CLASS"}
        else:
            cost, currency, year = (
                "ANNOUNCED_CAPEX_MM",
                "CAPEX_CURRENCY",
                "CAPEX_MONEY_YEAR",
            )
            size, name = "PLANNED_CAPACITY_MW", "CAMPUS"
            group = (
                CAMPUS[row["CAPEX_INCLUDES_IT"]]
                if row["RECORD_TYPE"] == "campus"
                else "programme"
            )
            scope = row["CAPEX_SCOPE"]
            detail = dict(
                capacity_basis=row["CAPACITY_BASIS"],
                is_estimate=row["CAPEX_IS_ESTIMATE"],
            )
            fields = {cost, size, "CAPEX_SCOPE", "CAPEX_INCLUDES_IT", "CAPACITY_BASIS"}
        if (
            row[currency] != "USD"
            or _net_cost(scope)
            or not _positive(row[cost])
            or not _positive(row[size])
        ):
            continue
        sources = list(_citations(by_id[row[spec.key]], fields))
        unconfirmed = {cost, size}
        for src in sources:
            if src["status"] == "opened":
                unconfirmed.difference_update(src["supports"])
        amount, money_year = float(row[cost]), int(row[year])
        adjustment = escalator.factor(money_year, 2026, public_only=True)
        yield dict(
            project=row[name],
            group=group,
            size=float(row[size]),
            nominal=amount,
            money_year=money_year,
            usd_2026=amount * adjustment.factor,
            index=adjustment.index_used,
            factor=adjustment.factor,
            scope=scope,
            sources=sources,
            unconfirmed_inputs=sorted(unconfirmed),
            **detail,
        )


def _load(root, group):
    directory = mp.curated_dir(root)
    if group == "offshore":
        world = directory.parent / "world/world_projects.csv"
        if world.is_file():
            return list(_world(world, root))
    escalator = CostEscalator(read_timeseries_csv(directory / TIMESERIES_CSV))
    if group == "offshore":
        return list(_legacy_offshore(root, directory, escalator))
    spec = mp.LNG if group in LNG.values() else mp.DATA_CENTERS
    return list(_megaprojects(root, spec, escalator))


def _index_sources(root, projects):
    """Credit each index series once, including the historical UCCI prints."""
    path = mp.curated_dir(root) / TIMESERIES_CSV
    if not path.is_file():
        return []
    indices = {p["index"] for p in projects}
    credits = {}
    for row in _read(path):
        if row["COMPONENT"].startswith("index_") and any(
            row["COMPONENT"] + "[" in index for index in indices
        ):
            credits[row["SOURCE_URL"]] = _source(row)
    return list(credits.values())


def _summary(root: Path, rows: list[dict], group: str):
    """Summarize loaded project dictionaries for one of GROUPS at a repository path."""
    if not isinstance(root, Path) or not isinstance(rows, list):
        raise TypeError("expected a repository path and list of projects")
    if not isinstance(group, str) or group not in GROUPS:
        raise ValueError(f"unknown group {group!r}")
    selected, excluded = [], []
    for row in rows:
        if row.get("group", "offshore") != group:
            continue
        name = row["project"]
        supplement = _SUPPLEMENTARY_SOURCES.get(name)
        if supplement:
            title, url = supplement
            source = dict(title=title, url=url, accessed_date="2026-12-30")
            row = dict(row, sources=[*row["sources"], source])
        if name in NOT_COMPARABLE:
            excluded.append(
                dict(project=name, reason=NOT_COMPARABLE[name], sources=row["sources"])
            )
        else:
            selected.append(row)
    curve = cost_curve(selected, "size", cost_column="usd_2026")
    if curve["count"] < 3:
        return dict(curve, excluded=excluded) if excluded else curve
    projects = curve.pop("projects")
    result = {k: curve.pop(k) for k in ("label", "count", "size_range")}
    offshore = group == "offshore"
    if offshore:
        units = "MMboe", "USD/boe"
        note = (
            "Sanction-time costs. See excluded for pre-sanction estimates,"
            " first-oil statements, restatements and facilities-only budgets."
            " Some scopes include onshore processing or omit the gross/net basis."
        )
        inferred = sum(
            p.get("money_year_basis", "").startswith("inferred") for p in projects
        )
        if inferred:
            note += (
                f" For {inferred} of {len(projects)} the money year is the FID year"
                " because the cost statement year is not established."
            )
    elif group in LNG.values():
        units = "Mtpa", "USD per tonne/year"
        note = "Latest cost when available, otherwise announced. Some costs are financing proxies."
    else:
        units = "MW", "USD million/MW"
        note = (
            "Reported MW may describe IT load, facility power or unspecified capacity."
        )
    result.update(
        group=group,
        size_unit=units[0],
        unit_cost_unit=units[1],
        total_unit="USD million",
        usd_2026=curve,
    )
    if not offshore:
        result["nominal"] = _distribution([p["nominal"] / p["size"] for p in projects])
        note += (
            " Nominal mixes money years. The 2026 values use the public oil and gas"
            " machinery and drilling price indices as a proxy."
        )
        uncertain = sum(bool(p["unconfirmed_inputs"]) for p in projects)
        if uncertain:
            note += (
                " The source register leaves cost or size unconfirmed for"
                f" {uncertain} of {len(projects)}."
            )
    if group == "lng_unknown":
        note += " Inclusion of field costs is unknown."
    if group == "campus_unknown":
        note += " Inclusion of computers is unknown."
    result["note"] = note + (
        " The 2026 indices are provisional. Coverage tests published costs,"
        " including estimates, with one project left out at a time."
    )
    result["index_sources"] = _index_sources(root, projects)
    result["projects"] = projects
    if excluded:
        result["excluded"] = excluded
    return result


def estimate(size: float, group: str, *, root: Path = Path(".")) -> dict:
    """Scale only a single scope's unit costs, within its observed size range.

    ``size`` is a finite real number, Python or NumPy, inside the group's
    observed range including the endpoints. Booleans, NumPy booleans,
    ``timedelta64``, datetimes, complex values, masked entries, None, NaN and
    text are refused with ``ValueError``. ``group`` is one of ``GROUPS``.
    """
    if not isinstance(group, str) or group not in GROUPS:
        raise ValueError(f"unknown group {group!r}, choose from {', '.join(GROUPS)}")
    try:
        size = float(_number(size, "size"))
    except (TypeError, ValueError):
        size = None
    result = _summary(root, _load(root, group), group)
    if result["count"] < 3:
        if size is None:
            raise ValueError("size must be a finite number")
        return result
    low, high = result["size_range"]
    if size is None or not low <= size <= high:
        raise ValueError(
            f"size must be in the observed range {low:g} to {high:g} {result['size_unit']}"
        )
    result = {"size": size, **result}
    for basis in ("usd_2026", "nominal"):
        if basis in result:
            curve = result[basis]
            total = dict(
                low=size * curve.get("p10", curve["minimum"]),
                middle=size * curve["median"],
                high=size * curve.get("p90", curve["maximum"]),
            )
            result[basis] = {"total": total, **curve}
    return result


def _check(rows):
    """Mixed scopes are for reproducing the hand checks only."""
    result = {"count": len(rows)}
    if len(rows) >= 3:
        for basis in ("nominal", "usd_2026"):
            result[basis] = {
                "p50" if len(rows) >= 10 else "median": median(
                    r[basis] / r["size"] for r in rows
                )
            }
    return result


def report(*, root: Path = Path(".")) -> dict:
    """Show all groups with their held-out checks and the mixed-scope medians."""
    lng = _load(root, "lng_plant")
    centers = _load(root, "campus_unknown")
    groups = {"offshore": _summary(root, _load(root, "offshore"), "offshore")}
    for group in (*LNG.values(), *CAMPUS.values()):
        groups[group] = _summary(root, lng if group in LNG.values() else centers, group)
    return dict(
        groups=groups,
        checks=dict(
            note=(
                "Mixed scopes for comparison only. The data center hand run"
                " includes multi-site programmes."
            ),
            lng_usd=_check(lng),
            data_center_usd=_check(centers),
            campuses=_check([r for r in centers if r["group"] != "programme"]),
        ),
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", nargs="?", choices=GROUPS)
    parser.add_argument("size", nargs="?", type=float, help="MMboe, Mtpa or MW")
    parser.add_argument("--root", type=Path, default=Path("."))
    args = parser.parse_args(argv)
    if (args.group is None) != (args.size is None):
        parser.error("provide both group and size, or neither for all curves")
    try:
        result = (
            estimate(args.size, args.group, root=args.root)
            if args.group
            else report(root=args.root)
        )
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
