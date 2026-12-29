"""Why the EIA wind capacity series sits below the US Department of Energy totals.

For a year-end the gap is the DOE total less the EIA total. This module finds the
projects that the US Wind Turbine Database (USWTDB) dates by that year-end and EIA
dates later, and takes their capacity off the gap. What is left is reported as left.

Rule for a project at year-end Y, matched on the EIA plant code:

* USWTDB has turbines with a project year of Y or earlier;
* EIA has no unit in service by Y and no retired unit at that plant code;
* EIA has units with an operating year after Y;
* counted MW is the smaller of the two capacities, and at least 5 MW.

USWTDB lists only turbines standing today, so the rule misses projects rebuilt since.
For 2001 and 2005 the list is taken from the EIA-860 annual files instead (``EARLY``).

    python -m worldenergydata.wind.capacity_gap EIA_DIR DATA_DIR

``EIA_DIR`` holds ``october_generator2026.xlsx`` and ``december_generatorYYYY.xlsx``
for 2020 to 2023 from https://www.eia.gov/electricity/data/eia860m/. It writes
``us_wind_capacity_gap_projects.csv`` and ``us_wind_capacity_gap_by_year.csv``.
Nothing is fetched.
"""

import sys
import zipfile
from math import isfinite
from numbers import Real
from pathlib import Path

import pandas as pd

INVENTORY = "october_generator2026.xlsx"
SERIES = "us_wind_capacity_eia_vs_doe_2000_2026.csv"
PROJECTS = "us_wind_capacity_gap_projects.csv"
BY_YEAR = "us_wind_capacity_gap_by_year.csv"
MIN_MW = 5.0
GAP_YEARS = (2000, 2001, 2005, 2020, 2021, 2022, 2023)
NOT_LISTED = "not in the file"

#: Read by hand from the EIA-860 annual files. Counted at EIA nameplate, because some of
#: these projects have been rebuilt and USWTDB no longer holds the first turbines.
#: (year, plant code, project, EIA in service, EIA MW, what the EIA file for the year says)
EARLY = (
    (2001, 55992, "Desert Sky", "2002-01", 160.5, "not in the 2001 file"),
    (
        2001,
        55742,
        "Montfort Wind Energy Center",
        "2002-06",
        30.0,
        "1.5 MW in service in the 2001 file; all 30 MW dated 2002-06 from the 2002 file on",
    ),
    (
        2001,
        55871,
        "Klondike Wind Power",
        "2002-01",
        24.5,
        "proposed, under construction, more than 50 percent complete (V)",
    ),
    (
        2005,
        56240,
        "Buffalo Gap Wind Farm",
        "2006-04",
        120.6,
        "proposed, built but not in commercial operation (TS), first planned for 2005-12",
    ),
    (
        2005,
        56301,
        "Wolverine Creek",
        "2006-02",
        64.5,
        "proposed, built but not in commercial operation (TS), first planned for 2005-12",
    ),
    (
        2005,
        56300,
        "Jersey-Atlantic Wind Farm",
        "2006-03",
        7.5,
        "proposed, more than 50 percent complete (V), first planned for 2005-12",
    ),
)
PROJECT_COLUMNS = [
    "year",
    "eia_plant_code",
    "project",
    "state",
    "uswtdb_mw_by_year_end",
    "eia_in_service",
    "eia_mw",
    "counted_mw",
    "eia_file_at_the_time",
]


def read_tab(path: Path, sheet: str) -> pd.DataFrame:
    """One EIA-860M tab. The header row is the first one that names the plant ID."""
    raw = pd.read_excel(path, sheet_name=sheet, header=None)
    heads = [i for i in range(6) if "Plant ID" in raw.iloc[i].astype(str).tolist()]
    if not heads:
        raise ValueError(f"{path.name} {sheet}: no header row with Plant ID")
    out = raw.iloc[heads[0] + 1 :].copy()
    out.columns = [str(c).strip() for c in raw.iloc[heads[0]]]
    for col in out.columns:
        if col.endswith((" ID", "(MW)", "Year", "Month")) and col not in (
            "Generator ID",
            "Entity ID",
        ):
            out[col] = pd.to_numeric(out[col], errors="coerce")
    return out.dropna(subset=["Plant ID"])


def read_uswtdb(path: Path) -> pd.DataFrame:
    """Project year, plant code, state and capacity of each standing turbine."""
    with zipfile.ZipFile(path) as archive:
        (member,) = [n for n in archive.namelist() if n.lower().endswith(".csv")]
        with archive.open(member) as handle:
            return pd.read_csv(
                handle,
                usecols=["eia_id", "t_state", "p_name", "p_year", "t_cap"],
                encoding="latin-1",
            )


def wind_units(path: Path) -> pd.DataFrame:
    """Operating and retired wind units in the 50 states."""
    tabs = []
    for sheet in ("Operating", "Retired"):
        tab = read_tab(path, sheet)
        tabs.append(tab[tab["Technology"].astype(str).str.contains("Wind Turbine")])
    units = pd.concat(tabs, ignore_index=True)
    units = units[units["Plant State"] != "PR"]
    return pd.DataFrame(
        {
            "plant": units["Plant ID"].astype(int),
            "name": units["Plant Name"].str.strip(),
            "state": units["Plant State"],
            "mw": units["Nameplate Capacity (MW)"],
            "year": units["Operating Year"],
            "month": units["Operating Month"],
            "retired": units["Retirement Year"],
        }
    )


def _valid_capacity(value, *, allow_zero=False):
    return (
        isinstance(value, Real)
        and not isinstance(value, bool)
        and isfinite(value)
        and (value >= 0 if allow_zero else value > 0)
    )


def late_projects(
    units: pd.DataFrame, turbines: pd.DataFrame, year: int
) -> pd.DataFrame:
    """Projects that USWTDB dates by ``year`` and EIA dates later (rule in the module text)."""
    standing = turbines[(turbines["p_year"] <= year) & turbines["eia_id"].notna()]
    capacities = standing.astype({"eia_id": int}).groupby("eia_id")["t_cap"]
    rows = []
    for plant, group in units.groupby("plant"):
        if plant not in capacities.groups or group["retired"].notna().any():
            continue
        if group[["year", "month"]].isna().to_numpy().any():
            raise ValueError(f"Incomplete operating date for plant {plant}")
        if (group["year"] <= year).any():
            continue
        kw = capacities.get_group(plant)
        if not all(map(_valid_capacity, kw)) or not all(
            map(_valid_capacity, group["mw"])
        ):
            raise ValueError(f"Invalid capacity for plant {plant}")
        uswtdb_mw = kw.sum() / 1000
        eia_mw = group["mw"].sum()
        counted = min(uswtdb_mw, eia_mw)
        if counted < MIN_MW:
            continue
        first = group.sort_values(["year", "month"]).iloc[0]
        rows.append(
            {
                "year": year,
                "eia_plant_code": plant,
                "project": first["name"],
                "state": first["state"],
                "uswtdb_mw_by_year_end": uswtdb_mw,
                "eia_in_service": f"{int(first['year'])}-{int(first['month']):02d}",
                "eia_mw": eia_mw,
                "counted_mw": counted,
            }
        )
    return pd.DataFrame(rows, columns=PROJECT_COLUMNS[:-1])


def status_at_the_time(path: Path, year: int) -> dict[int, str]:
    """What the December file said about each wind plant: Planned or Operating tab."""
    out = {}
    tab = read_tab(path, "Operating")
    tab = tab[tab["Technology"].astype(str).str.contains("Wind Turbine")]
    for plant, group in tab.groupby("Plant ID"):
        first = group.sort_values(["Operating Year", "Operating Month"]).iloc[0]
        out[int(plant)] = (
            f"Operating tab, December {year}: in service "
            f"{int(first['Operating Year'])}-{int(first['Operating Month']):02d}; "
            "EIA moved the date later afterwards"
        )
    tab = read_tab(path, "Planned")
    # The Technology cell is blank for some planned units, so use the energy source.
    tab = tab[tab["Energy Source Code"].astype(str).str.strip() == "WND"]
    for plant, group in tab.groupby("Plant ID"):
        order = ["Planned Operation Year", "Planned Operation Month"]
        first = group.sort_values(order).iloc[0]
        out[int(plant)] = (
            f"Planned tab, December {year}: {str(first['Status']).strip()}; planned for "
            f"{int(first[order[0]])}-{int(first[order[1]]):02d}"
        )
    return out


def gap_by_year(series: pd.DataFrame, projects: pd.DataFrame) -> pd.DataFrame:
    """Gap, capacity of the projects EIA dates later, and what is left, per year."""
    if projects.duplicated(["year", "eia_plant_code"]).any():
        raise ValueError("Duplicate year and EIA plant code")
    if not all(map(_valid_capacity, projects["counted_mw"])):
        raise ValueError("Invalid counted project MW")
    counted = projects.groupby("year")["counted_mw"].agg(["sum", "count"])
    rows = []
    for year in GAP_YEARS:
        s = series.loc[year]
        if not _valid_capacity(s["doe_total_mw"]) or not _valid_capacity(
            s["eia_total_mw"], allow_zero=True
        ):
            raise ValueError(f"Invalid total MW for {year}")
        gap = s["doe_total_mw"] - s["eia_total_mw"]
        later, n = counted.loc[year] if year in counted.index else (0.0, 0)
        left = gap - later
        pct = 100 * left / s["doe_total_mw"]
        if n == 0:
            finding = "not established"
        elif abs(pct) <= 1:
            finding = "explained to within 1 %"
        else:
            finding = "partly explained"
        rows.append(
            {
                "year": year,
                "gap_mw": round(gap, 1),
                "projects_eia_dates_later": int(n),
                "later_mw": round(later, 1),
                "left_mw": round(left, 1),
                "left_pct_of_doe": round(pct, 2),
                "finding": finding,
            }
        )
    return pd.DataFrame(rows)


def build(eia_dir: Path, data_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    units = wind_units(eia_dir / INVENTORY)
    turbines = read_uswtdb(data_dir / "uswtdbCSV.zip")
    turbines = turbines[~turbines["t_state"].isin(["PR", "GU"])]
    states = units.drop_duplicates("plant").set_index("plant")["state"]
    early = [
        dict(
            zip(
                PROJECT_COLUMNS,
                (y, plant, name, states[plant], None, start, mw, mw, said),
            )
        )
        for y, plant, name, start, mw, said in EARLY
    ]
    frames = [pd.DataFrame(early, columns=PROJECT_COLUMNS)]
    for year in (y for y in GAP_YEARS if y >= 2020):
        found = late_projects(units, turbines, year)
        said = status_at_the_time(eia_dir / f"december_generator{year}.xlsx", year)
        found["eia_file_at_the_time"] = [
            said.get(p, f"{NOT_LISTED} of December {year}")
            for p in found["eia_plant_code"]
        ]
        frames.append(found.sort_values("counted_mw", ascending=False))
    projects = pd.concat([f.astype(object) for f in frames], ignore_index=True)
    projects["counted_mw"] = projects["counted_mw"].astype(float)
    series = pd.read_csv(data_dir / SERIES, index_col="year")
    return projects, gap_by_year(series, projects)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    eia_dir, data_dir = Path(argv[0]), Path(argv[1])
    projects, years = build(eia_dir, data_dir)
    projects.to_csv(data_dir / PROJECTS, index=False, lineterminator="\n")
    years.to_csv(data_dir / BY_YEAR, index=False, lineterminator="\n")
    print(years.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
