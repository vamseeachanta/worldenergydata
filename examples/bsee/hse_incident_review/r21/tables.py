"""HSE2 r2.1 series extension: write the tables behind the r2.1 article from the incident workbooks (via the build
cache), the committed labels and the BSEE performance-measure values typed in below.

Run from the repository root:
    python examples/bsee/hse_incident_review/r21/tables.py --raw <folder with the 13 workbooks> [--cache <records.json>]

Writes output/series_1999_2024.csv, output/mechanism_counts.json, output/mechanism_by_outcome_2013_2024.csv and
output/coded_causes.json. Every typed-in value names the public document it was read from; URLs and SHA-256
digests are in data/sources_r21.csv.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
EX = HERE.parent
sys.path.insert(0, str(EX))
from build import load_records  # noqa: E402  the r2.0 workbook reader and cache
from worldenergydata.hse import incident_review as ir  # noqa: E402

# Work hours, all filers of Form MMS-131 / BSEE-0131, hours.
# 2007-2017: Summary of Results for OCS Performance Measures 2007-2017, "Overall Hours Worked".
# 2018-2021: performance data table 2010-2021 (26 Oct 2022), "Overall Hours Worked".
# 2022-2024: calendar year 2024 performance slides, slide 8 (millions, one decimal), as in data/work_hours.csv.
HOURS = {2007: 90838869, 2008: 73487292, 2009: 52088496, 2010: 94378882, 2011: 124954163, 2012: 122042755,
         2013: 115838225, 2014: 126533156, 2015: 106659872, 2016: 78349792, 2017: 68158237, 2018: 69193228,
         2019: 71169369, 2020: 50400226, 2021: 60153374, 2022: 71.8e6, 2023: 72.4e6, 2024: 70.0e6}
# DART (days away, restricted or transfer) cases per 200,000 hours, operators that filed the form.
# 1999-2009: OCS Performance Measures 2015 Index Charts (June 2016), slide 3, "Lost Workday" line, data labels.
# 2010-2024: calendar year 2024 performance slides, slide 13, "DART Rate w/o COVID" data labels.
DART200K = {1999: 0.95, 2000: 0.75, 2001: 0.53, 2002: 0.51, 2003: 0.56, 2004: 0.59, 2005: 0.46, 2006: 0.62, 2007: 0.52,
            2008: 0.38, 2009: 0.25, 2010: 0.45, 2011: 0.43, 2012: 0.39, 2013: 0.33, 2014: 0.33, 2015: 0.27, 2016: 0.28,
            2017: 0.32, 2018: 0.31, 2019: 0.30, 2020: 0.31, 2021: 0.27, 2022: 0.15, 2023: 0.32, 2024: 0.32}
DART200K_WITH_COVID = {2020: 0.56, 2021: 0.81, 2022: 1.00}  # same slide, "DART Rate w/ COVID"
# Filers: 2015 Index Charts, slide 2 (participants; share of OCS BOE produced, %).
FILERS = {1999: (67, 84.6), 2000: (49, 85), 2001: (37, 81.7), 2002: (41, 73.7), 2003: (36, 73.9), 2004: (38, 76.2),
          2005: (40, 75.7), 2006: (28, 63.8), 2007: (33, 70.9), 2008: (22, 57.3), 2009: (17, 47.2), 2010: (91, 84.5)}
# Occupational fatalities, calendar year 2024 performance slides, slide 12: under BSEE purview, and additional
# occupational fatalities in OCS operations (diving, helicopter, lifeboat; COVID-19 in 2021).
OCC = {2010: (11, 1), 2011: (2, 0), 2012: (2, 1), 2013: (2, 0), 2014: (1, 0), 2015: (1, 0), 2016: (1, 0), 2017: (1, 0),
       2018: (1, 0), 2019: (2, 4), 2020: (3, 1), 2021: (2, 3), 2022: (1, 0), 2023: (0, 0), 2024: (1, 2)}
# Check: DART cases in the 2007-2017 summary divided by hours give the published rates.
DART_CASES = {2007: 234, 2008: 140, 2009: 64, 2010: 214, 2011: 271, 2012: 235, 2013: 193, 2014: 207, 2015: 143,
              2016: 109, 2017: 109}
LABEL_FILES = ["data/lost_time_mechanism_labels.csv", "data/other_recordable_mechanism_labels.csv",
               "data/lost_time_mechanism_labels_2013_2014.csv", "data/other_recordable_mechanism_labels_2013_2014.csv"]
WINDOWS = {"2013_2014": range(2013, 2015), "2015_2024": range(2015, 2025), "2013_2024": range(2013, 2025)}


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args(argv)
    for y, n in DART_CASES.items():
        assert abs(round(n / HOURS[y] * 2e5, 2) - DART200K[y]) < 0.011, y
    records, _ = load_records(args.raw, args.cache)
    out = EX / "output"
    years = tuple(range(2013, 2025))
    annual = ir.annual_table(records, years)
    fatal = read_csv(EX / "data/fatal_review.csv")
    wr = {y: 0 for y in years}
    med = dict(wr)
    for r in fatal:
        (wr if r["work_related"] == "yes" else med)[int(r["date"][:4])] += int(r["persons"])
    wb_hours = {int(r["year"]): float(r["total_million_hours"]) for r in read_csv(EX / "data/work_hours.csv")}
    rows = []
    for y in range(1999, 2025):
        row = {"year": y, "work_hours_million": f"{HOURS[y] / 1e6:.1f}" if y in HOURS else "",
               "filers": FILERS.get(y, ("", ""))[0], "filers_share_of_boe_pct": FILERS.get(y, ("", ""))[1],
               "dart_per_200k_hours_excl_covid": f"{DART200K[y]:.2f}",
               "dart_per_million_hours_excl_covid": f"{DART200K[y] * 5:.2f}",
               "dart_per_200k_hours_incl_covid": f"{DART200K_WITH_COVID[y]:.2f}" if y in DART200K_WITH_COVID else "",
               "occupational_deaths_bsee_purview": OCC.get(y, ("", ""))[0],
               "occupational_deaths_additional": OCC.get(y, ("", ""))[1],
               "workbook_incidents": "", "workbook_lost_time_plus_restricted_per_million_hours": "",
               "workbook_work_related_deaths": "", "workbook_medical_or_non_occupational_deaths": ""}
        if y in years:
            a = annual[y]
            row.update(workbook_incidents=a["incidents"],
                       workbook_lost_time_plus_restricted_per_million_hours=(
                           f"{(a['lost_time_persons'] + a['restricted_persons']) / wb_hours[y]:.3f}"),
                       workbook_work_related_deaths=wr[y], workbook_medical_or_non_occupational_deaths=med[y])
        rows.append(row)
    with (out / "series_1999_2024.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    labels = {}
    for path in LABEL_FILES:
        labels.update({r["record_key"]: r["mechanism"] for r in read_csv(EX / path)})
    mech, causes = {}, {}
    for name, yrs in WINDOWS.items():
        rs = [r for r in records if r.year in yrs]
        m = ir.mechanism_by_outcome(rs, labels, outcomes=("lost_time", "other_injury"))
        deaths = Counter()
        for r in fatal:
            if r["work_related"] == "yes" and int(r["date"][:4]) in yrs:
                deaths[r["mechanism"]] += int(r["persons"])
        mech[name] = {"lost_time": dict(m["lost_time"]), "other_injury": dict(m["other_injury"]),
                      "deaths": {k: deaths.get(k, 0) for k in ir.MECHANISM_NAMES}}
        for outcome in ("all", "lost_time"):
            g = rs if outcome == "all" else [r for r in rs if r.outcome == outcome]
            causes[f"{name}_{outcome}"] = {"incidents": len(g), "no_coded_cause": sum(not r.coded_cause for r in g),
                                           "multiple": sum(sum(r.causes.values()) > 1 for r in g),
                                           **{k: sum(r.causes[k] for r in g) for k in ir.CAUSE_FIELDS}}
    (out / "mechanism_counts.json").write_text(json.dumps(mech, indent=1) + "\n", encoding="utf-8")
    (out / "coded_causes.json").write_text(json.dumps(causes, indent=1) + "\n", encoding="utf-8")
    with (out / "mechanism_by_outcome_2013_2024.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["window", "mechanism", "other_recordable_incidents", "lost_time_incidents", "work_related_deaths"])
        for name in mech:
            for k in ir.MECHANISM_NAMES:
                w.writerow([name.replace("_", " to "), k, mech[name]["other_injury"][k], mech[name]["lost_time"][k],
                            mech[name]["deaths"][k]])
    print("wrote", out / "series_1999_2024.csv", out / "mechanism_counts.json", out / "coded_causes.json")


if __name__ == "__main__":
    main()
