# Seasonal Intervention Risk Windows — Hurricane Season × WAR × Operations

*Issue #427 · child of #423 · sibling of #403 / #416 · data as of 2026-07-05 · aggregate-only · **descriptive only (small N, no significance test)***

## TL;DR

- **177 WAR-derived operation records** carry a parseable activity start date across the local BSEE sample CSVs.

- **71 (40%)** fall inside the Atlantic hurricane season (Jun 1 - Nov 30); **25 (14%)** fall in the climatological peak (Aug - Oct).

- **106 (60%)** fall in the lower-storm-risk off-season (Dec–May) — the window where weather-driven deferral and evacuation risk is lowest.

- **Lowest-storm-risk months with observed activity (data):** Mar (26), Dec (23), Jan (21).

## Data vs assumptions — hard separation

| Element | Type | Source |
|---|---|---|
| Monthly/seasonal activity counts | **DATA** | local BSEE WAR CSVs (below) |
| Activity-type split | **DATA** | `WELL_ACTIVITY_CD` in the same CSVs |
| Hurricane-season window (Jun–Nov) & peak (Aug–Oct) | **ASSUMPTION (public)** | NOAA/NHC climatology |

> **No HSE-incident-by-season cut** is included: the assembled `data/modules/hse/hse_incidents.db` is a **0-byte stub** and no raw BSEE INCINV file (`mv_acc_investigations.txt`) is present locally. The acceptance criterion asking for a statistically-sane (#416 Bonferroni p<0.0125) HSE-rate recommendation **cannot be met from local data**; this memo therefore reports the WAR operations-timing cut only, descriptively. (See #426 scope-down note.)

## Local data sources (DATA)

| Source | Path | Rows | Parseable dates |
|---|---|---:|---:|
| `well_activity_summary` | `data/modules/bsee/current/operations/well_activity_summary.csv` | 100 | 100 |
| `war_detail_608124003301` | `docs/modules/bsee/analysis/rig_days/war_data_608124003301.csv` | 32 | 32 |
| `war_detail_608124009500` | `docs/modules/bsee/analysis/rig_days/war_data_608124009500.csv` | 45 | 45 |

## Monthly distribution overlaid on hurricane season (DATA + overlay)

| Month | Records | Share | Hurricane season | Peak |
|---|---:|---:|:--:|:--:|
| Jan | 21 | 12% | — |  |
| Feb | 13 | 7% | — |  |
| Mar | 26 | 15% | — |  |
| Apr | 10 | 6% | — |  |
| May | 13 | 7% | — |  |
| Jun | 23 | 13% | 🌀 yes |  |
| Jul | 10 | 6% | 🌀 yes |  |
| Aug | 6 | 3% | 🌀 yes | ● peak |
| Sep | 10 | 6% | 🌀 yes | ● peak |
| Oct | 9 | 5% | 🌀 yes | ● peak |
| Nov | 13 | 7% | 🌀 yes |  |
| Dec | 23 | 13% | — |  |
| **Total** | **177** | | | |

## Seasonal roll-up (DATA)

| Meteorological season | Records | Share |
|---|---:|---:|
| Winter | 57 | 32% |
| Spring | 49 | 28% |
| Summer | 39 | 22% |
| Fall | 32 | 18% |

## Activity-type mix inside vs outside hurricane season (DATA)

| Activity | Meaning | In season | Off season | Total |
|---|---|---:|---:|---:|
| `COM` | Borehole Completed | 21 | 33 | 54 |
| `DRL` | Drilling Active | 28 | 22 | 50 |
| `PA` | Permanently Abandoned | 11 | 10 | 21 |
| `TA` | Temporarily Abandoned | 2 | 16 | 18 |
| `PND` |  | 0 | 12 | 12 |
| `CHZ` |  | 8 | 3 | 11 |
| `WO` |  | 0 | 6 | 6 |
| `REC` |  | 1 | 2 | 3 |
| `(blank)` |  | 0 | 1 | 1 |
| `ST` | Borehole Side Tracked | 0 | 1 | 1 |

## Wave climate by month (DATA, NDBC)

Mean over stations 42001, 42002, 42003, 42040 of each buoy's monthly significant-wave-height percentiles (`data/modules/metocean/first_set_percentiles.csv`; NOAA NDBC historical standard meteorological archives (https://www.ndbc.noaa.gov/historical_data.shtml), GoM buoys; public domain.)

| Month | Hs p50 (m) | Hs p90 (m) | Stations |
|---|---:|---:|---:|
| Jan | 1.26 | 2.43 | 4 |
| Feb | 1.22 | 2.27 | 4 |
| Mar | 1.17 | 2.29 | 4 |
| Apr | 1.09 | 2.01 | 4 |
| May | 0.89 | 1.61 | 4 |
| Jun | 0.71 | 1.39 | 4 |
| Jul | 0.54 | 1.04 | 4 |
| Aug | 0.52 | 1.13 | 4 |
| Sep | 0.70 | 1.68 | 4 |
| Oct | 1.06 | 2.19 | 4 |
| Nov | 1.19 | 2.29 | 4 |
| Dec | 1.22 | 2.38 | 4 |

Mean monthly p50 Hs: 0.78 m in hurricane season, 1.14 m off season. Figures are rounded ROUND_HALF_UP to 0.01 m from the exact decimal mean.

## Near-surface current by month (DATA, NDBC)

Mean over stations 42049, 42050, 42051 of each buoy's monthly current-speed percentiles at 2 m depth (`data/modules/metocean/ndbc_tabs_current_monthly.csv`; TABS buoys (Texas A&M GERG for the Texas General Land Office), distributed by the NOAA NDBC historical ADCP archive (https://www.ndbc.noaa.gov/data/historical/adcp/). Permission to publish these derived percentiles is assumed. NDBC file terms remain unconfirmed. Upper Texas-Louisiana shelf buoys 42049, 42050 and 42051 were chosen, 2010-2021; TABS buoys 42044, 42045 and 42048 were not processed, and 42043 is left out because its 2011 file holds multi-day runs near 2 m/s that look like a sensor fault. No reading is screened: readings up to 6.7 m/s, including runs of several hours, remain, and dropping readings above 2.5 m/s moves no monthly mean by more than 0.002 m/s.)

| Month | Speed p50 (m/s) | Speed p90 (m/s) | Stations |
|---|---:|---:|---:|
| Jan | 0.21 | 0.47 | 3 |
| Feb | 0.24 | 0.52 | 3 |
| Mar | 0.23 | 0.49 | 3 |
| Apr | 0.26 | 0.56 | 3 |
| May | 0.20 | 0.45 | 3 |
| Jun | 0.21 | 0.49 | 3 |
| Jul | 0.16 | 0.37 | 3 |
| Aug | 0.13 | 0.31 | 3 |
| Sep | 0.17 | 0.45 | 3 |
| Oct | 0.19 | 0.45 | 3 |
| Nov | 0.18 | 0.39 | 3 |
| Dec | 0.18 | 0.42 | 3 |

Mean monthly p50 speed: 0.17 m/s in hurricane season, 0.22 m/s off season.

## Lower-risk operating windows (read-through)

- The Atlantic hurricane season (Jun 1 - Nov 30; source: NOAA National Hurricane Center — official Atlantic hurricane season (Jun 1-Nov 30) and climatological peak (mid-Aug to mid-Oct). Public knowledge.) concentrates storm-evacuation, weather-deferral, and crew-fatigue overlap risk in Jun–Nov, peaking Aug - Oct.

- **Off-season (Dec–May)** carried **106 of 177 (60%)** observed operation starts in this sample — the descriptively lower-storm-risk scheduling window.

- **Operational decision support:** where intervention scope is schedulable, front-loading discretionary work into the Dec–May off-season (and avoiding the Aug–Oct peak) reduces exposure to storm-driven deferral. This is a **directional, descriptive** recommendation — the local sample is too small (N≈177) to attach a quantified HSE-rate delta or a significance test.

## Caveats

- **Small N / sample extracts.** The local BSEE operations CSVs are truncated samples, not the full census; counts are illustrative of method, not a population estimate.

- **WAR_START_DT = reporting-period start**, a close proxy for when the operation was active that week; it is not a precise incident timestamp.

- **No HSE incident data** locally (0-byte db stub; no raw INCINV) — the incident-rate-by-season half of #427's scope is deferred to when INCINV lands.

- **Typical conditions only**: monthly p50/p90 Hs and current speed describe typical seas, not hurricane extremes; calm summer months still carry the storm risk above. The currents are shelf buoys at 2 m depth and do not show deepwater Loop Current events.

## Cross-links

- #403 — hurricane-mooring infrastructure (metocean/storm window source).

- #416 — Phase-1A WAR loaders + INCINV classification (loader reuse target).

- #423 — marketing-pipeline umbrella (parent).

## Reproduce

```
PYTHONPATH=src python3 reports/gtm/seasonal_intervention_risk_windows.py
```
Deterministic: emits the `.json` sidecar (all figures), this `.md`, and the `.html`. Every number above is in the JSON.

*Generated 2027-01-01T14:04:43Z · data as of 2026-07-05 · aggregate-only.*
