"""Rebuild the public comparison in docs/modules/cost/FIELD_SUCCESS.md.

From the repository root with the project environment active, run

    git fetch --no-tags origin refs/pull/2956/head refs/pull/2980/head
    OPENBLAS_NUM_THREADS=1 python -m scripts.cost.field_success "$TMPDIR/fields" --fetch

Add --check to verify the price headings, coverage rows and calendar lengths.
Reuse the saved directory without --fetch. outcomes.csv contains field results
and comparisons.csv all eligible tests, including counts for absent factors.
comparisons60.csv repeats that family with 60 months of Norwegian sales
in the spend_* and positive_* outcomes. Both retain the original column names.
The revisions below are fixed, including the merge of #2955. Fetch those
commits by ID if the branches advance. Use --fetch again for pre-repair caches.
Regulators can revise exports. The public input vintage is 30 December 2026.

Production and approvals
    BSEE OGOR-A, US government data, 2007 through September 2026
    https://www.data.bsee.gov/Main/Production.aspx
    Sodir FactMaps, Norwegian Licence for Open Government Data
    https://factmaps.sodir.no/api/rest/services/DataService/Data/FeatureServer
    https://data.norge.no/nlod/en/2.0
    Layer 7300 gives saleable products. Use the first plan approval or
    exemption in 7112 and the operator at that date in 7110. Experience
    counts earlier approvals for that operator in the sea area (7100).
    For the 60-month window, a field 7100 lists as shut down has zero
    sales after its last monthly report.
    The Gulf proxy counts earlier sanction years' projects by operator
    in the register. Operator name changes can shorten these histories.
    In 7102 take the first named geological interval and the stated
    separation to a verified receiving field. For Ballymore use the
    published tieback length. Missing inputs stay unknown. Start dates
    and facility types can reflect information after approval.
    Match the original promises in promised_delivered.csv, including
    resource bounds and midpoints. Only the separate Norwegian investment
    sample can use 7113 end-of-approval-year reserves as a size proxy.
    No latest-vintage reserve is substituted for a promise.

Financial inputs
    US public series from EIA, BLS and the Federal Reserve via FRED.
    WTI uses the repository snapshot (data/wti-monthly.PROVENANCE.md).
    https://www.eia.gov/dnav/pet/PET_PRI_SPT_S1_M.htm
    https://fred.stlouisfed.org/series/MHHNGSP
    https://fred.stlouisfed.org/series/MCOILBRENTEU
    https://fred.stlouisfed.org/series/CPIAUCNS
    https://fred.stlouisfed.org/series/AEXNOUS
    International Monetary Fund, Global price of Natural gas, EU,
    retrieved from FRED, Federal Reserve Bank of St. Louis. Copyright IMF.
    https://fred.stlouisfed.org/series/PNGASEUUSDM

    Gross capital coverage margins are inferred. Average available months by year (through
    September in 2026), convert nominal NOK at annual rates and restate
    USD by CPI to 2024. Use WTI and Henry Hub for the Gulf, Brent and EU
    gas for Norway. Value all liquids at oil and assume one MMBtu/Mcf.
    Actual local sales terms are unknown. Use either stated budgets paid
    at approval or reported annual investments including pre-approval
    spend, with annual discounting to approval. Hold the reported investment
    through startup year plus four fixed when changing the sales window.
    Price and Norwegian reserve vintages can postdate the approval month.
    Exclude cost floors and the revised Hanz budget. Later investments
    can raise field output.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from worldenergydata.analysis.field_success import (
    MIN_FIELDS,
    coverage_power,
    evaluate,
    paired_npv,
    production_window,
    share,
)
from worldenergydata.bsee.data.production_duplicates import check_production_duplicates
from worldenergydata.common.units import GasUnits, OilUnits
from worldenergydata.validation import ValidationError, ValidationRules
from worldenergydata.validation.schema import DataType

COST = Path("data/modules/cost")
HEADS = {
    2955: "87045cc013b230a6fe127db10977de9a90f16fcc",
    2956: "1b29d930f36c545a742b88a780e6f85e83f2ab63",
    2980: "d7c6e56d061a3f799125d33e3a16ed71153c9122",
}
OUTCOMES = [
    "share1",
    "share5",
    "share10",
    "budget_fixed",
    "budget_real",
    "budget5_fixed",
    "budget5_real",
    "spend_fixed",
    "spend_real",
    "positive_fixed",
    "positive_real",
    "positive_budget5_fixed",
    "positive_budget5_real",
]


def branch_tables():
    """Read pinned git objects only. Never import code or check out a PR."""

    def read(pr, path):
        raw = subprocess.check_output(["git", "show", f"{HEADS[pr]}:{path}"])
        return pd.read_csv(io.BytesIO(raw))

    curated = COST / "curated"
    norway = Path("data/modules/field_development/norway")
    register = read(2955, curated / "sanctioned_projects.csv")
    # #2955 publishes group medians, not individual model costs. Check
    # coverage only. Never assign a group median to an unpriced field.
    report = subprocess.check_output(
        ["git", "show", f"{HEADS[2955]}:docs/modules/cost/FIELD_DEVELOPMENT.md"]
    ).decode()
    groups = {
        (region, kind): int(n)
        for region, kind, n in re.findall(
            r"^\| ([^|]+) \| (new_host_\w+|subsea_tieback) \| (\d+) \| [0-9.]+ \|",
            report,
            re.M,
        )
    }
    register["cost_group_n"] = [
        groups.get(key, 0) for key in zip(register.REGION, register.DEVELOPMENT_TYPE)
    ]
    fields = read(2956, norway / "fields.csv")
    spend = read(2956, norway / "investment_yearly.csv")
    for kind in (
        "energy_industry_projects",
        "data_center_campuses",
        "lng_export_terminals",
    ):
        stem = f"megaprojects_{kind}"
        projects = read(2980, curated / f"{stem}.csv")
        sources = read(2980, curated / f"{stem}_sources.csv")
        key = projects.columns[0]
        if not projects[key].isin(sources[key]).all():
            raise ValueError(f"missing source for {kind}")
        if "KIND" in projects:
            nonfields = {
                "carbon_storage",
                "hv_power_link",
                "hydro_power",
                "hydrogen_ammonia",
                "nuclear_power",
                "offshore_wind",
                "refinery_petrochemical",
            }
            if not projects.KIND.isin(nonfields).all():
                raise ValueError("review new project kinds before exclusion")
        print(f"#2980 excluded {len(projects)} {kind} rows ({len(sources)} sources)")
    return register, fields, spend


def fetch_months(directory: Path):
    """Save all Norwegian field histories under an existing directory path."""
    if not isinstance(directory, Path) or not directory.is_dir():
        raise ValueError("expected an existing directory for monthly production")
    url = "https://factmaps.sodir.no/api/rest/services/DataService/Data/FeatureServer/7300/query"
    features = []
    while True:
        params = dict(
            where="prfInformationCarrierKind = 'FIELD' AND prfMonth > 0 AND prfYear >= 1992 AND prfYear <= 2026",
            outFields="OBJECTID,prfNpdidInformationCarrier,prfYear,prfMonth,prfPrdOilNetMillSm3,prfPrdNGLNetMillSm3,prfPrdCondensateNetMillSm3,prfPrdGasNetBillSm3",
            returnGeometry="false",
            f="json",
            orderByFields="OBJECTID",
            resultOffset=len(features),
            resultRecordCount=2000,
        )
        response = requests.get(url, params=params, timeout=90)
        response.raise_for_status()
        page = response.json()
        batch = page.get("features")
        if not batch or (
            features
            and batch[0]["attributes"]["OBJECTID"]
            <= features[-1]["attributes"]["OBJECTID"]
        ):
            raise ValueError("incomplete or repeated Sodir field-month page")
        features.extend(batch)
        if not page.get("exceededTransferLimit"):
            break
    (directory / "field_months.json").write_text(
        json.dumps({"features": features}), encoding="utf-8"
    )


def fetch(directory):
    """Save only regulator exports and price series, outside the checkout."""
    directory.mkdir(parents=True, exist_ok=True)

    def save(name, url, **params):
        response = requests.get(url, params=params, timeout=90)
        response.raise_for_status()
        (directory / name).write_bytes(response.content)

    for year in range(2007, 2027):
        name = f"ogora{year}delimit.zip"
        base = "https://www.data.bsee.gov/Production/Files/"
        if year == 2026:
            # BSEE serves HTML at the dated URL until the archive closes.
            dated = requests.get(base + name, timeout=90)
            if dated.ok and dated.content.startswith(b"PK"):
                (directory / name).write_bytes(dated.content)
            else:
                save(name, base + "ogoradelimit.zip")
        else:
            save(name, base + name)
    for series in ("AEXNOUS", "CPIAUCNS", "MHHNGSP", "MCOILBRENTEU", "PNGASEUUSDM"):
        save(
            f"{series}.csv",
            "https://fred.stlouisfed.org/graph/fredgraph.csv",
            id=series,
        )

    fetch_months(directory)
    queries = {
        "early": (7300, "prfMonth = 0 AND prfYear >= 1992 AND prfYear < 1997"),
        "yearly": (7300, "prfMonth = 0 AND prfYear >= 1997 AND prfYear <= 2010"),
        "yearly2": (7300, "prfMonth = 0 AND prfYear >= 2011 AND prfYear <= 2024"),
        "reserves": (7113, "fldVersion < 2012"),
        "reserves2": (7113, "fldVersion >= 2012 AND fldVersion <= 2024"),
    }
    for layer in (7100, 7102, 7110, 7112):
        queries[str(layer)] = (layer, "1=1")
    for name, (layer, where) in queries.items():
        url = f"https://factmaps.sodir.no/api/rest/services/DataService/Data/FeatureServer/{layer}/query"
        save(
            f"{name}.json",
            url,
            where=where,
            outFields="*",
            returnGeometry="false",
            f="json",
        )


def facts(directory, *names):
    rows = []
    for name in names:
        data = json.loads((directory / f"{name}.json").read_bytes())
        if data.get("exceededTransferLimit") or not data.get("features"):
            raise ValueError(f"incomplete Sodir export {name}")
        rows.extend(f["attributes"] for f in data["features"])
    return pd.DataFrame(rows)


def annual_prices(directory, region):
    def annual(file):
        frame = pd.read_csv(file, index_col=0, parse_dates=True).loc[:"2026-09"]
        return frame.iloc[:, 0].groupby(frame.index.year).mean()

    oil, gas = {
        "US Gulf": (Path("data/wti-monthly.csv"), directory / "MHHNGSP.csv"),
        "Norway": (directory / "MCOILBRENTEU.csv", directory / "PNGASEUUSDM.csv"),
    }[region]
    cpi = annual(directory / "CPIAUCNS.csv")
    factor = cpi.loc[2024] / cpi
    return pd.DataFrame(
        {
            "oil": annual(oil) * factor,
            "gas": annual(gas) * factor,
            "nok": factor / annual(directory / "AEXNOUS.csv"),
            "usd": factor,
        }
    )


def gulf_months(directory, codes, years=range(2007, 2027)):
    frames = []
    for year in years:
        path = directory / f"ogora{year}delimit.zip"
        # OGOR-A. Key includes interval, agreement and allocation suffix.
        rows = pd.read_csv(
            path,
            header=None,
            dtype=str,
            encoding="latin1",
            keep_default_na=False,
            names=[str(i) for i in range(19)],
        )
        rows = rows[rows["13"].isin(codes)]
        rows = check_production_duplicates(
            rows, key="0 8 1 2 15 17 18 4".split(), source=path.name
        )
        production = rows[["5", "6"]].astype(float)
        if not np.isfinite(production.to_numpy()).all():
            raise ValueError(f"missing oil or gas in {year}")
        summed = production.groupby([rows["13"], rows["2"]]).sum()
        summed = summed.reset_index()
        summed.columns = ["code", "month", "oil", "gas"]
        summed["month"] = pd.PeriodIndex(summed.month, freq="M")
        if not (summed.month.dt.year == year).all():
            raise ValueError(f"wrong archive year {year}")
        frames.append(summed)
    data = pd.concat(frames, ignore_index=True)
    data[["oil", "gas"]] /= 1e6
    data["liquids"] = data.oil
    return data


def products(rows):
    """Net saleable volumes in million bbl and million Mcf."""
    oil = rows.prfPrdOilNetMillSm3 * OilUnits.SM3_TO_BBL
    other = rows.prfPrdNGLNetMillSm3 + rows.prfPrdCondensateNetMillSm3
    return pd.DataFrame(
        dict(
            oil=oil,
            liquids=oil + other * OilUnits.SM3_TO_BBL,
            gas=rows.prfPrdGasNetBillSm3 * GasUnits.SM3_TO_SCF,
        )
    )


def first_approvals(plans, operators, areas):
    """Prior fields of the operator of record at the first PDO in the same sea."""
    dates = plans.groupby("fldNpdidField").fldPudApproved.min().dropna()
    joined = operators.join(dates, on="fldNpdidField")
    active = joined[
        (joined.fldOperatorFrom <= joined.fldPudApproved)
        & (joined.fldOperatorTo.fillna(np.inf) >= joined.fldPudApproved)
    ]
    result = dates.to_frame()
    result["operator"] = active.set_index(
        "fldNpdidField", verify_integrity=True
    ).cmpNpdidCompany
    result["area"] = areas
    result["experience"] = (
        result.groupby(["area", "operator"]).fldPudApproved.rank(method="min") - 1
    )
    result["approval"] = pd.to_datetime(dates, unit="ms").dt.year
    return result


# Sodir Development text. These named locations are also the receiving
# fields. Other nearby platforms and pipeline lengths are not distances.
HOSTS = {
    "Norne": ["ALVE", "URD", "MARULK"],
    "Heimdal": ["SKIRNE", "VALE", "ATLA"],
    "Alvheim": ["BØYLA", "VOLUND", "VILJE", "TYRVING", "SKOGUL"],
    "Njord": ["HYME", "FENJA", "BAUGE"],
    "Ula": ["OSELVAR", "ODA"],
    "Åsgard": ["YTTERGRYTA", "MORVIN", "TRESTAKK"],
    "Grane": ["BREIDABLIKK", "SVALIN"],
    "Gjøa": ["NOVA"],
    "Ivar Aasen": ["HANZ"],
    "Oseberg": ["TUNE"],
    "Kristin": ["MARIA"],
    "Jotun": ["JETTE"],
}


def norwegian_factors(directory, fields):
    listing = facts(directory, 7100).set_index("fldNpdidField", verify_integrity=True)
    factors = first_approvals(
        facts(directory, 7112), facts(directory, 7110), listing.fldMainArea
    )
    fields = fields.set_index("field_id", verify_integrity=True)
    factors = fields.join(factors)
    # Current activity. A shut-down field's sales after its last report are zero.
    factors["status"] = listing.fldCurrentActivitySatus.reindex(factors.index)
    descriptions = facts(directory, 7102)
    for heading in ("Reservoir", "Development"):
        section = descriptions[descriptions.fldDescriptionHeading == heading]
        text = section.set_index(
            "fldNpdidField", verify_integrity=True
        ).fldDescriptionText
        if heading == "Reservoir":
            factors["reservoir"] = text.str.extract(
                r"(Jurassic|Triassic|Cretaceous|Paleocene|Eocene|Miocene|Permian|Oligocene)",
                expand=False,
            )
        else:
            for host, names in HOSTS.items():
                selected = text.reindex(factors.index[factors.field_name.isin(names)])
                distance = selected.str.extract(
                    rf"(\d+|five|six|ten) kilomet(?:er|re)s? [a-z]+ of (?:the )?{host}",
                    expand=False,
                )
                factors.loc[selected.index, "distance"] = pd.to_numeric(
                    distance.replace({"five": "5", "six": "6", "ten": "10"})
                )
    # End of approval year only. Never substitute #2956's 2025 hindsight figures.
    reserves = facts(directory, "reserves", "reserves2")
    reserves = reserves.set_index(
        ["fldNpdidField", "fldVersion"], verify_integrity=True
    )
    keys = pd.MultiIndex.from_arrays([factors.index, factors.approval])
    size = reserves.fldRecoverableOE.reindex(keys).to_numpy() * OilUnits.SM3_TO_BBL
    factors["size"] = np.where(size > 0, size, np.nan)
    factors["host"] = factors.host_kind.replace(
        {"subsea_only": None, "semisub_fps": "semi", "fixed_jacket": "fixed"}
    )
    return factors


def norway_months(raw):
    monthly = products(raw)
    monthly["code"] = raw.prfNpdidInformationCarrier.astype(str)
    monthly["month"] = pd.PeriodIndex.from_fields(
        year=raw.prfYear, month=raw.prfMonth, freq="M"
    )
    return monthly[monthly.month <= pd.Period("2026-09")]


def matched_projects(directory, promised, register, norway, markets, norwegian_months):
    """The original promise panel. Never divide by a revised reserve."""
    gulf = register[register.REGION.str.startswith("US GOM")].copy()
    gulf["experience"] = gulf.groupby("OPERATOR").FID_YEAR.rank(method="min") - 1
    staging = pd.read_csv(COST / "staging/europe-2016-2026.csv")
    projects = pd.concat([register, staging], ignore_index=True)
    projects = projects[projects.PROJECT.isin(promised.project)].set_index(
        "PROJECT", verify_integrity=True
    )
    gulf = gulf.set_index("PROJECT")

    codes = promised.codes.str.split("+").explode()
    if codes.duplicated().any():
        raise ValueError("approval panels share a field")
    us = gulf_months(directory, codes)
    monthly = pd.concat([us, norwegian_months], ignore_index=True)
    monthly = monthly[monthly.month <= pd.Period("2026-09")]
    for record in promised.itertuples():
        if record.field == "Utgard":  # Norwegian production vs UK + Norwegian promise
            continue
        project = projects.loc[record.project]
        start = pd.Period(record.first_production, freq="M").year
        size = record.promised_million
        row = dict(
            field=record.codes,
            name=record.field,
            size=size,
            depth=project.WATER_DEPTH_M,
            host=record.host_group,
            wells=project.WELL_COUNT / size,
            start=start,
        )
        if record.country == "USA":
            approval = int(project.FID_YEAR)
            row.update(
                region="US Gulf", experience=gulf.at[record.project, "experience"]
            )
            if record.project == "Ballymore":
                row["distance"] = project.SURF_KM  # Only this route is the tieback.
        else:
            source = norway.loc[int(record.codes)]
            approval = int(source.approval)
            row.update(
                region="Norway",
                experience=source.experience,
                reservoir=source.reservoir,
                distance=source.distance,
            )
            if pd.isna(row["depth"]):
                row["depth"] = source.water_depth_m
        prices = markets[row["region"]]
        row.update(
            approval=approval, lead=start - approval, price=prices.at[approval, "oil"]
        )
        windows = {
            age: production_window(monthly, record.codes, record.first_production, age)
            for age in (1, 5, 10)
        }
        for age, window in windows.items():
            row[f"share{age}"] = share(window, size, record.volume_unit)

        # Reverse the equipment escalator to recover the stated USD amount
        # before using the common CPI basis. A floor is not a point budget.
        if pd.notna(record.cost_2026_usd_m) and record.field not in {
            "Atlantis",
            "Eirin",
            "Hanz",
        }:
            if record.country == "USA" and pd.notna(size) and not project.cost_group_n:
                raise ValueError(f"{record.project} is outside #2955's US cost groups")
            budget = record.cost_2026_usd_m / record.escalation_factor
            budget *= prices.at[record.cost_base_year, "usd"]
            row["cost"] = budget / size
            for age, key in [(1, "budget"), (5, "budget5")]:
                window = windows[age]
                if window is not None:
                    volumes = window.groupby(window.index.year).sum()
                    npvs = paired_npv(
                        approval, volumes, pd.Series({approval: budget}), prices
                    )
                    if npvs:
                        row[key + "_fixed"], row[key + "_real"] = npvs
                        if age == 5:
                            row["positive_budget5_fixed"] = int(npvs[0] > 0)
                            row["positive_budget5_real"] = int(npvs[1] > 0)
        yield row


STATUSES = ("Producing", "Shut down", "Approved for production")


def equal_window(monthly, field, start, approval, costs, prices, status):
    """Change only the sales horizon. An incomplete field retains its calendar row.

    field is a positive Sodir field ID (integer or decimal text). start and
    approval are integer years from 1992 to 2020. status is one of STATUSES,
    the field's current activity in Sodir layer 7100. For a shut-down field,
    months after its last report count as zero sales; a gap before the last
    report still leaves the window incomplete. monthly comes from
    norway_months, costs is annual and prices is indexed by year.
    """
    try:
        ValidationRules.validate_data_type(field, "field", DataType.INTEGER)
        ValidationRules.validate_range(field, "field", min_value=1)
        for key, value in (("start", start), ("approval", approval)):
            ValidationRules.validate_data_type(value, key, DataType.INTEGER)
            ValidationRules.validate_allowed_values(value, key, list(range(1992, 2021)))
        ValidationRules.validate_data_type(status, "status", DataType.STRING)
        ValidationRules.validate_allowed_values(status, "status", list(STATUSES))
    except ValidationError as exc:
        raise ValueError("invalid 60-month window input") from exc
    if (
        not isinstance(monthly, pd.DataFrame)
        or not {"code", "month", "oil", "liquids", "gas"}.issubset(monthly.columns)
        or not isinstance(costs, pd.Series)
        or not isinstance(prices, pd.DataFrame)
        or not {"oil", "gas"}.issubset(prices.columns)
    ):
        raise ValueError("expected monthly, cost and price tables")
    result = dict(
        calendar_months=np.nan,
        spend60_fixed=np.nan,
        spend60_real=np.nan,
        positive60_fixed=np.nan,
        positive60_real=np.nan,
    )
    rows = monthly[monthly.code == str(field)]
    producing = (rows.liquids > 0) | (rows.gas > 0)
    first = rows.loc[producing & (rows.month.dt.year == start), "month"].min()
    if pd.isna(first):
        return result
    result["calendar_months"] = 61 - first.month
    last, end = rows.month.max(), first + 59
    if status == "Shut down" and last < end:
        ceased = pd.period_range(last + 1, end, freq="M")
        rows = pd.concat(
            [
                rows,
                pd.DataFrame(
                    dict(code=str(field), month=ceased, oil=0.0, liquids=0.0, gas=0.0)
                ),
            ],
            ignore_index=True,
        )
    window = production_window(rows, str(field), str(first), 5)
    if window is None:
        return result
    pair = paired_npv(approval, window.groupby(window.index.year).sum(), costs, prices)
    if pair is not None:
        result.update(
            spend60_fixed=pair[0],
            spend60_real=pair[1],
            positive60_fixed=int(pair[0] > 0),
            positive60_real=int(pair[1] > 0),
        )
    return result


def investment_panel(directory, norway, spend, prices, monthly=None):
    """Field-matched reported investment, never combined with approval budgets."""
    raw = facts(directory, "early", "yearly", "yearly2")
    raw = raw[raw.prfInformationCarrierKind == "FIELD"].set_index(
        ["prfNpdidInformationCarrier", "prfYear"], verify_integrity=True
    )
    output = products(raw)
    capex = spend[spend.in_history].set_index(
        ["field_id", "year"], verify_integrity=True
    )
    for field, r in norway.iterrows():
        # The European gas series starts in 1992. Exclude pre-approval test starts and
        # windows that run beyond the final year of reported investment.
        if not (1992 <= r.approval <= r.first_production_year <= 2020):
            continue
        start = int(r.first_production_year)
        end = start + 4
        if pd.isna(r.first_spend_year) or r.first_spend_year > end:
            continue
        years = range(int(r.first_spend_year), end + 1)
        costs = capex.loc[field].nominal_mnok.reindex(years) * prices.nok.reindex(years)
        volumes = output.loc[field].reindex(range(start, end + 1))
        pair = paired_npv(int(r.approval), volumes, costs, prices)
        if pair is None:
            continue
        yield dict(
            field=str(field),
            name=r.field_name,
            region="Norway",
            size=r["size"],
            depth=r.water_depth_m,
            host=r.host,
            distance=r.distance,
            approval=r.approval,
            start=start,
            lead=start - r.approval,
            experience=r.experience,
            reservoir=r.reservoir,
            price=prices.at[r.approval, "oil"],
            spend_fixed=pair[0],
            spend_real=pair[1],
            positive_fixed=int(pair[0] > 0),
            positive_real=int(pair[1] > 0),
            **(
                equal_window(
                    monthly, field, start, int(r.approval), costs, prices, r.status
                )
                if monthly is not None
                else {}
            ),
        )


def build(directory, promised):
    register, fields, spend = branch_tables()
    markets = {r: annual_prices(directory, r) for r in ("US Gulf", "Norway")}
    norway = norwegian_factors(directory, fields)
    monthly = norway_months(facts(directory, "field_months"))
    projects = pd.DataFrame(
        matched_projects(directory, promised, register, norway, markets, monthly)
    )
    reported = pd.DataFrame(
        investment_panel(directory, norway, spend, markets["Norway"], monthly)
    )
    # How much does using US rather than European prices change the
    # positive count for the same fields? Henry Hub starts in 1997.
    sensitivity = pd.DataFrame(
        investment_panel(directory, norway, spend, markets["US Gulf"])
    )
    overlap = sensitivity.merge(
        reported, on="field", validate="one_to_one", suffixes=("_us", "_eu")
    )
    print(
        "Norway sensitivity",
        len(overlap),
        "fields, positive with US / European prices",
        overlap.positive_real_us.sum(),
        overlap.positive_real_eu.sum(),
    )
    # Keep original project features on overlap. Norwegian reserve editions
    # are available as size proxies only in the reported investment panel.
    return (
        projects.set_index("field", verify_integrity=True)
        .combine_first(reported.set_index("field", verify_integrity=True))
        .reset_index()
    )


def equal_month_scores(data, *, permutations=49999):
    """Repeat the family, substituting 60-month sales only for reported spend."""
    replacements = {
        f"{measure}_{scenario}": data[f"{measure}60_{scenario}"]
        for measure in ("spend", "positive")
        for scenario in ("fixed", "real")
    }
    return evaluate(data.assign(**replacements), OUTCOMES, permutations=permutations)


def coverage_lines(data: pd.DataFrame):
    """Format the study's calendar lengths and two paired coverage samples.

    Each observed field has 49–60 whole calendar months and numeric 0/1
    outcomes for both prices. The 60-month sample may omit incomplete fields.
    Missing pairs denote excluded rows. Both samples must have observations.
    """
    windows = (
        ("60 months from startup", "positive60"),
        ("Startup year plus four", "positive"),
    )
    flags = [
        f"{prefix}_{price}" for _, prefix in windows for price in ("real", "fixed")
    ]
    if (
        not isinstance(data, pd.DataFrame)
        or not data.columns.is_unique
        or not {"calendar_months", *flags}.issubset(data.columns)
    ):
        raise ValueError("expected a field table with all coverage columns")

    for key in ["calendar_months", *flags]:
        allowed = list(range(49, 61)) if key == "calendar_months" else [0, 1]
        values = data[key].dropna()
        if values.empty:
            raise ValueError(f"empty coverage sample for {key}")
        try:
            for value in values:
                ValidationRules.validate_data_type(value, key, DataType.FLOAT)
                ValidationRules.validate_allowed_values(value, key, allowed)
        except ValidationError as exc:
            raise ValueError(f"invalid coverage value for {key}") from exc

    calendar = data.calendar_months.notna()
    if (
        not calendar.equals(data.positive_real.notna())
        or (data.positive60_real.notna() & ~calendar).any()
    ):
        raise ValueError("missing calendar lengths in coverage sample")
    lengths = data.calendar_months.dropna()
    yield f"{lengths.min():g} to {lengths.max():g} months (median {lengths.median():g})"
    yield "| Sales window | Historical prices | Approval-year prices |"
    yield "|---|---:|---:|"
    for title, prefix in windows:
        real, fixed = data[f"{prefix}_real"], data[f"{prefix}_fixed"]
        if not real.notna().equals(fixed.notna()):
            raise ValueError("unpaired price paths in coverage sample")
        n = real.count()
        yield f"| {title} | {int(real.sum())}/{n} | {int(fixed.sum())}/{n} |"


def check_coverage(data: pd.DataFrame, report: str) -> None:
    """Check a coverage_lines sample against the study's Markdown text."""
    try:
        ValidationRules.validate_data_type(report, "report", DataType.STRING)
    except ValidationError as exc:
        raise ValueError("expected coverage report text") from exc
    lengths, *table = coverage_lines(data)
    lines = report.splitlines()
    if not re.search(rf"\b{re.escape(lengths)}", report):
        raise ValueError(f"rebuilt coverage differs from report: {lengths}")
    headers = [i for i, line in enumerate(lines) if line.startswith("| Sales window |")]
    if len(headers) != 1:
        raise ValueError("expected one coverage table")
    start = headers[0]
    if lines[start : start + len(table)] != table:
        raise ValueError("rebuilt coverage differs from the published price table")


def main():
    """Read a study directory and optional --fetch and --check flags."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument(
        "--check",
        action="store_true",
        help="check the published price headings, coverage rows and window lengths",
    )
    args = parser.parse_args()
    promised = pd.read_csv(COST / "promised_delivered.csv")
    if args.fetch:
        fetch(args.directory)
    data = build(args.directory, promised)
    scores = evaluate(data, OUTCOMES)
    data.to_csv(args.directory / "outcomes.csv", index=False)
    scores.to_csv(args.directory / "comparisons.csv")
    equal_month_scores(data).to_csv(args.directory / "comparisons60.csv")
    print_summary(data, OUTCOMES)
    print(scores.p.count(), "comparisons")
    print(scores.loc[scores.verdict == "shown"].to_string())
    print(*coverage_lines(data), sep="\n")
    if args.check:
        report = Path("docs/modules/cost/FIELD_SUCCESS.md").read_text(encoding="utf-8")
        check_coverage(data, report)
    historical = data.positive_real.dropna()
    print(
        "Calendar power at OR 0.28",
        coverage_power(len(historical), int(historical.sum()), scores.p.count(), 0.28),
    )


def print_summary(data, outcomes):
    for group, rows in [("All", data), *data.groupby("region")]:
        for key in outcomes:
            values = rows[key].dropna()
            print(group, key, len(values), "fields", end=" ")
            if len(values) >= MIN_FIELDS:
                print(
                    "median", round(values.median(), 4), "positive", (values > 0).sum()
                )
            else:
                print()


if __name__ == "__main__":
    main()
