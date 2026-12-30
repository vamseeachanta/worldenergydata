# Offshore field development from the public register

**Lowest whole-project error** — Median USD/boe (17.1% median error on 17 projects).
**Lowest error for 2020 and later** — Log-linear regression (20.3% median error on 3 projects).
The time split alone cannot establish that the regression generalises.
Ballymore is the only scored tieback across both tests. Its errors cannot establish accuracy for other tiebacks.

The full-sample baseline is **16.64 USD/boe** with a nominal
80% range of **11.19–24.73 USD/boe**.
At an illustrative 1,500 m and 300 MMboe this gives **3.36–7.42
billion 2026 USD**. The leading concept is `new_host_fpso`. The schedule proxy is 3 years (n=5).
This report provides no investment advice.

## Held-out results

Each cost column gives **median absolute percentage error / observed coverage
of the nominal 80% interval**. The last two columns give **top-1 / top-3**
development-type hit rates. All methods use the same scored projects.
Over $5bn uses observed gross cost in 2026 USD. Subgroups can overlap.

| Test | Scored / eligible | USD/boe | By type | Regression | Frequency | Neighbours |
|---|---:|---:|---:|---:|---:|---:|
| Whole project | 17/21 | 17.1% / 88.2% | 22.0% / 82.4% | 19.9% / 82.4% | 29.4% / 47.1% | 58.8% / 82.4% |
| Whole project · Over $5bn | 9/10 | 10.8% / 77.8% | 6.0% / 77.8% | 11.1% / 77.8% | 22.2% / 33.3% | 77.8% / 100.0% |
| Whole project · Tiebacks | 1/2 | 45.5% / 100.0% | 260.3% / 0.0% | 94.5% / 0.0% | 0.0% / 0.0% | 0.0% / 0.0% |
| 2020+ | 3/5 | 55.2% / 33.3% | 59.6% / 33.3% | 20.3% / 66.7% | 0.0% / 66.7% | 66.7% / 66.7% |
| 2020+ · Over $5bn | 1/3 | 84.4% / 0.0% | 59.6% / 0.0% | 19.4% / 100.0% | 0.0% / 100.0% | 100.0% / 100.0% |
| 2020+ · Tiebacks | 1/1 | 55.2% / 0.0% | 260.3% / 0.0% | 124.5% / 0.0% | 0.0% / 0.0% | 0.0% / 0.0% |

- Whole project median absolute schedule error was 1 year (n=15).
- Whole project withheld Tamar (Phase 1) because volume_mmboe=1667.0 outside [69, 1000].
- Whole project withheld Kraken because depth_m=110.0 outside [115, 2900].
- Whole project withheld Greater Enfield because volume_mmboe=69.0 outside [120, 1667].
- Whole project withheld BM-C-33 (Raia Manta/Raia Pintada) because depth_m=2900.0 outside [110, 2500].
- 2020+ median absolute schedule error was 0.5 years (n=2).
- 2020+ withheld BM-C-33 (Raia Manta/Raia Pintada) because depth_m=2900.0 outside [110, 2134].
- 2020+ withheld Trion because depth_m=2500.0 outside [110, 2134].

## What went into the test

The published report uses `data/modules/cost/curated/sanctioned_projects.csv`.
The 80 rows include 67 USD sanction entries.
Of 49 usable costs, 21 also have positive depth and recoverable volume.
The time test fits on 16 projects with both years before 2020.

| First reason for excluding a cost | Projects |
|---|---:|
| Cost bound | 5 |
| Different stage or programme | 4 |
| Includes onshore scope | 8 |
| No positive USD sanction | 13 |
| Unknown ownership | 1 |

- The model table retains the register source and access date. Blank values stay unknown.
  Host classes are inferred from the development type and host description. The concept
  target is the register development type. A tieback retains its receiving host class.
- Only gross offshore point estimates qualify. Project-wide commitments without explicit
  gross wording are flagged as inferred. The table preserves references to shares and
  leases within gross totals. Lease treatment, phase scope and resource definitions vary.
  Register midpoints and resource limits serve as volume proxies throughout.
- For Atlanta, the gross-cost inference uses [Enauta’s full-field approval](https://api.mziq.com/mzfilemanager/v2/d/58581687-ef6b-4185-99f8-7189e4d08a71/3a656281-59e9-d1f0-6c77-746d7af946c7?origin=1)
  of 22 February 2022, checked 30 December 2026. The approved investment included
  the production unit. The charter option described a separate cost scenario.
- The existing escalation calculation uses `sanctioned_project_cost_years.csv` and
  `cost_component_timeseries.csv` beside the register. Statement years take precedence.
  Missing statement years fall back to sanction year. The 2026 indices are provisional.
  Other disclosures and index values are taken as supplied in the curated files.
- Each outer test removes a project from every calculation. The time test trains on
  sanctions and cost years before 2020 and scores sanctions from 2020. Only earlier
  starts enter its schedule estimate. Missing sanction years exclude projects from
  both sides of the time split. These are retrospective tests. The register
  cannot establish when every physical input became available.
- The frequency baseline ranks training types by count, breaking ties alphabetically.
  The three nearest projects by Euclidean distance in log depth and log volume vote on the concept.
  Proximity breaks ties and fills the remaining ranks. Only the top choice feeds the
  cost and schedule medians for that type and the regression. The regression fits log cost on log
  depth, log volume and training type indicators. It never sees the held-out type.
- Per-boe cost is the median training ratio times volume. For each method, leave
  each training project out again and rank the absolute log errors on in-range cases.
  Use rank `ceil(0.8 × (n + 1))` to expand and contract the prediction on the log
  scale. The full fit has 17 calibration errors. Cross-fitted
  ranges have no guaranteed coverage. Coordinate ranges cannot ensure joint support.

## Cost per recoverable barrel of oil equivalent

Each cell includes all eligible cost and volume pairs, even if depth is missing.
The register includes resource bounds and midpoints. These ratios are indicative.

| Register region | Development type | Projects | Median 2026 USD/boe |
|---|---|---:|---:|
| Australia - Carnarvon | subsea_tieback | 1 | 34.94 |
| Brazil - Campos | new_host_fixed | 1 | 14.99 |
| Brazil - Campos | new_host_fpso | 1 | 12.06 |
| Brazil - Campos | new_host_tlp | 1 | 16.64 |
| Brazil - Campos pre-salt | new_host_fpso | 1 | 9.35 |
| Brazil - Santos pre-salt | new_host_fpso | 1 | 9.92 |
| Caspian | new_host_fixed | 1 | 23.69 |
| Danish North Sea | new_host_fixed | 1 | 21.29 |
| Guyana - Stabroek | new_host_fpso | 4 | 14.39 |
| Mediterranean | new_host_fixed | 1 | 2.08 |
| Mexico - Perdido | new_host_semi | 1 | 15.62 |
| Norwegian North Sea | new_host_fixed | 1 | 24.35 |
| Suriname | new_host_fpso | 1 | 14.23 |
| UK North Sea | new_host_fixed | 1 | 27.21 |
| UK North Sea | new_host_fpso | 1 | 25.67 |
| UK West of Shetland | new_host_fpso | 1 | 16.12 |
| US GOM - Green Canyon | new_host_semi | 1 | 15.34 |
| US GOM - Green Canyon | new_host_tlp | 2 | 18.02 |
| US GOM - Keathley Canyon | new_host_semi | 1 | 14.46 |
| US GOM - Mississippi Canyon | new_host_spar | 1 | 22.13 |
| US GOM - Mississippi Canyon | subsea_tieback | 1 | 11.79 |
| US GOM - Walker Ridge | new_host_semi | 1 | 18.24 |
| US GOM - Walker Ridge | new_host_tlp | 1 | 24.32 |
| West Africa | new_host_fpso | 3 | 22.94 |

## Sanction and actual columns

Both columns are populated on 2 projects.
Amounts below are in 2026 USD millions.
An asterisk marks an assumed money year. Changes compare unrounded column values.
These columns can include first-oil disclosures and revisions.
They cannot establish a final overrun rate.

| Project | Sanction column (year) | Actual column (year) | Change |
|---|---:|---:|---:|
| Jubilee Phase 1 | 4,013 (2010) | 4,093 (2009*) | +2.0% |
| Kraken | 3,517 (2013) | 3,130 (2017) | -11.0% |

- Jubilee Phase 1 uses a first-oil disclosure in the sanction column.
- Jubilee Phase 1 has an assumed actual price year that precedes the sanction column year.
- Kraken uses a first-oil revision in the actual column.
- Balder X / Balder Future has an actual or revised cost but no USD sanction.

## Sanction to first production

The median was 4 years across 62 register projects.
This uses first-oil year less sanction year across all scopes, including first gas.
It excludes 2026 and later starts. Earlier dates can still include plans.

| Development type | Projects | Median years |
|---|---:|---:|
| new_host_fixed | 14 | 5 |
| new_host_fpso | 23 | 3 |
| new_host_semi | 8 | 4.5 |
| new_host_spar | 2 | 3.5 |
| new_host_tlp | 5 | 4 |
| subsea_tieback | 10 | 3 |

## Reproduce

From the repository root, run `python -m worldenergydata.cost.calibration.field_report`.
Run `python -m worldenergydata.cost.calibration.field_register` to print the project
table as CSV. The model cost column leaves every excluded cost blank. The nominal
columns preserve the original USD millions. Money years marked as assumed use the
sanction year. The derived cost columns use 2026 USD millions.

For a new offshore field, supply metres and million barrels of oil equivalent.
Both inputs must be positive finite real numbers within the training ranges.
Omit `cutoff` for all years or supply a nonnegative whole year. Python and NumPy
numeric scalars are accepted. The function names any input
outside its range and returns no forecast for that field.

```python
from worldenergydata.cost.calibration.field_register import load_register
from worldenergydata.cost.calibration.field_development import forecast

projects = load_register()
result = forecast(projects, depth_m=1500, volume_mmboe=300)
print(result.concepts, result.ranges["per_boe"], result.years)
```

## Continual improvement

Collect dated startup confirmations and final gross costs. Repeat the time test
as independent projects accrue, particularly tiebacks and deepwater developments.
