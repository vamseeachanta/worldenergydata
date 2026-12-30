# LNG export terminals

The [project table](megaprojects_lng_export_terminals.csv) supplies the capital cost chart and the export pipeline. Its 66 records include 30 unstarted phases with a dated investment decision and five proposals with a dated target. The [source register](megaprojects_lng_export_terminals_sources.csv) links each observation to public evidence.

## 1. Coverage on 16 December 2026

**Table 1. Records by project status**

| Status | Rows | Treatment |
|---|---:|---|
| operating | 26 | Historical reference |
| partially_operating | 3 | Exclude whole-phase capacity from the pipeline |
| under_construction | 26 | 24 with a dated decision, two without |
| sanctioned | 6 | Decision reported, construction progress unconfirmed |
| pre_fid | 5 | Target only |

The pipeline includes all seven decisions named in the December IEA update [1]. Coverage outside that list is best effort. The construction screen also uses the IGU train inventory [2], operator announcements and filings. An export permit alone does not establish sanction. Woodfibre and Ust-Luga remain visible in the table without a verified FID date. Freeport, Elba Island and Cove Point also lack verified FID dates. Neither financial close nor regulatory approval supplies a substitute date.

Each row covers a project or separately funded phase. Where reports combine trains, use the combined row once. Southern Energy reports a combined plan for two vessels. Some rows include commissioning while commercial operation is pending. See the notes before summing production by year. No import terminals are included.

## 2. Schema and interpretation

**Table 2. Input fields**

| Columns | Meaning |
|---|---|
| `LNG_PROJECT_ID`, `LNG_PROJECT`, `COUNTRY`, `OPERATOR` | Stable key, project name, host country and operator or development partners. |
| `CAPACITY_MTPA`, `TRAINS` | Million tonnes per year for this scope and count of liquefaction trains. Count modular trains individually. Vessel count alone does not establish train count. |
| `CONCEPT`, `DEVELOPMENT_TYPE` | Onshore, nearshore or floating. Nearshore includes fixed gravity based units at the shoreline. Floating applies to moored FLNG. Greenfield or brownfield describes site reuse independently. |
| `FID_DATE`, `FID_YEAR`, `TARGET_FID_DATE` | Public final investment decision or announcement date, its year, and a separate proposal target. Keep source precision as YYYY, YYYY-MM or YYYY-MM-DD. Targets can expire. |
| `STARTUP_PLANNED`, `STARTUP_EXPECTED`, `STARTUP_ACTUAL` | Original schedule, latest public forecast and observed first LNG or cargo. Planned and actual use year or month precision. Notes identify first gas, contractual completion or commercial start where used. |
| `ANNOUNCED_COST_*`, `LATEST_COST_*` | `MM` in millions, `CURRENCY` as a three-letter code, `MONEY_YEAR` as nominal reporting year, `IS_ESTIMATE` for approximations, secondary estimates, ranges and financing proxies. Latest is a separate observation. |
| `COST_SCOPE`, `COST_SCOPE_CLASS` | Read inclusions before comparing. Classes are `integrated_upstream`, `liquefaction_plant`, `epc_only` and `unknown`. Financing packages can include interest, pipelines and reserves. |
| `STATUS`, `REPORTED_ON_BUDGET`, `NOTES` | The schema also allows `suspended`. Use the budget flag only for a reported outcome without an exact latest cost. Notes explain timing, scope and uncertainty. |

All 66 rows have capacity and concept. Train count is available for 55, original schedule for 33, actual start for 29 and expected start for 32. There are 41 announced costs and 12 later amounts. A blank means unknown, inapplicable or outside the quoted scope.

### 2.1 Derived values

`COST_PER_TPA` divides millions of currency by Mtpa, preferring latest over announced. `COST_PER_TPA_CURRENCY` and `COST_PER_TPA_BASIS` identify that choice. No exchange rates or inflation adjustments are applied.

`COST_GROWTH_PCT` is 100 times (latest / announced minus one) for like currencies. `COST_GROWTH_BASIS` distinguishes provisional cases, numeric comparisons and a reported on-budget outcome recorded as zero. Currency movements, scope changes and estimates can affect apparent growth. `SCHEDULE_SLIP_MONTHS` compares actual with the original plan. `SLIP_PRECISION` is month when both months are known, otherwise year, using 12 times the year difference.

### 2.2 Website outputs

**Figure 1. Reported capital cost per tonne per annum of capacity, by project and year of FID**

`lng_figure_1.csv` contains 22 ordered observations. `FIGURE_1_ORDER` selects and sorts projects. `FIGURE_1_LATEST` selects later markers. Each point defaults to the row's USD amount and capacity. Paired `FIGURE_1_*` minimum and maximum fields override capacity in Mtpa or FID and later cost in USD millions for the comparison described by `FIGURE_1_BASIS`. Divide lower cost by upper capacity and upper cost by lower capacity. Equal endpoints draw a point. Missing later endpoints draw nothing.

For example, LNG Canada uses the USD plant estimates even though the project headline is CAD. Golden Pass uses sanction capacity of 16 Mtpa. Prelude uses guidance and an implied partner estimate. Corpus Christi Stage 3 infers a project total from a loan share. Keep those qualifications with the graphic. Plaquemines Phase 2 gives 7,800 / (20 minus 13.33) = 1,169 USD per tpa rounded to whole dollars [3]. The approximate chart label of 1,170 rounds to tens.

`lng_sanctioned.csv` includes unstarted phases with an actual decision. Review any suspended rows separately. `lng_pre_fid.csv` includes only named proposals with targets. Do not combine the two as committed supply.

## 3. Review and refresh

The review corrected Cameron to its 13.5 Mtpa sanction design, distinct from 12 Mtpa export capability [4]. It corrected Cove Point's reported plant cost to about USD 4 billion and removed Woodfibre's ambiguous dollar amounts. It recovered Angola, Peru and Greater Tortue decisions, Sabine Pass Train 5 and Corpus Christi Stage 3 first production, the Coral South budget and the two Corpus Christi Stage 1 train capacities. It separated CP2 and Plaquemines train counts by phase [3, 5]. Pluto Train 2 excludes existing throughput. Nigeria's increase includes debottlenecking.

Recheck operator updates, annual reports and regulator filings at each decision, cost revision, commissioning or cargo. Preserve original plans. On sanction, replace the target with the reported date and year. Add source rows under the same ID. Record the publisher, URL, available publication date, access date, supported input names separated by semicolons and an optional short quotation. `ACCESS_RESULT` records whether the page opened during review. An opened page may still lack individual figures. Of 223 citations, 48 were unavailable. The generated `source_review.csv` lists affected fields and URLs across both tables, including cases with a second citation.

Run from the repository root in the project Python environment with the cost package available. The executable schema and public loaders are in [megaprojects.py](../../../../packages/worldenergydata-cost/src/worldenergydata/cost/megaprojects.py).

```sh
python -m worldenergydata.cost.megaprojects --root . --write
python -m pytest --noconftest tests/unit/cost/test_megaprojects.py
python scripts/cost/export_megaprojects.py /tmp/megaprojects
```

## 3a. Cost gap search, 29 December 2026

Rows with a published cost rose from 44 to 56 of 66, and rows with a later or final cost from 16 to 25.

- **New costs (12):** Sabine Pass Train 6, Corpus Christi Stage 3 and Trains 8 and 9, Sabine Pass Expansion Phase 1 and North Field South. Each is the EPC contract price (`epc_only`) from operator filings or a QatarEnergy statement. Calcasieu Pass uses the owner's 2025 prospectus total, because no cost was published at its 2019 decision. Cap Lopez and Marsa LNG are plant figures from the owner and the Oman News Agency. Coral North, Papua LNG and Abadi LNG are integrated upstream values from the Mozambique government, TotalEnergies and Indonesia's energy ministry. Woodfibre LNG has only the owner's 2025 update (USD 8.8 bn) as a latest cost.
- **Later costs (9):** Corpus Christi Stage 3 and Sabine Pass Train 6 after change orders; Port Arthur Phases 1 and 2 and Rio Grande Trains 4 and 5, restated in third quarter 2026 filings; APLNG at AUD 24.7 bn (Origin, 2013 and 2014); and Peru LNG's USD 3.8 bn total at its 2010 inauguration. Woodfibre is counted here too.
- **Left blank (10 without cost):** Greater Tortue Phase 1, LNG Canada Phase 2, Argentina LNG, Southern Energy, North Field West, Ust-Luga, Rio Grande Train 6, Ksi Lisims, Rovuma LNG and Sabah ZLNG. The figures found were partner shares, lifetime totals that include upstream or pipelines, contractor revenue bands, or press figures without an owner or government quote.
- **Not set, so cost and financing are not mixed:** Rio Grande Phase 1's filings give USD 18.0 bn of total expected capital cost, but the row's announced figure is the USD 18.4 bn financing package. Plaquemines Phases 1 and 2, CP2 Phases 1 and 2 and Commonwealth LNG also record a financing package as a proxy. Venture Global's filings give cost only for two phases combined, so no like-for-like latest cost exists.

## 4. References

1. [IEA, Global LNG Capacity Tracker](https://www.iea.org/data-and-statistics/data-tools/global-lng-capacity-tracker), accessed 16 December 2026.
2. [IGU, World LNG Report 2026, appendices 1 and 2](https://device.report/m/2194e8bd0d3d71c271bcddabe3cdf13bf8425cc62a1c17e7bac0d29ed1b26bc1.pdf), accessed 16 December 2026.
3. [Venture Global, Plaquemines progress filing with DOE](https://www.energy.gov/sites/default/files/2026-10/VG%20Plaquemines%20October%202026%20DOE%20Progress%20Report.pdf), accessed 16 December 2026.
4. [Sempra, 2014 annual filing](https://www.sec.gov/Archives/edgar/data/86521/000008652115000011/ex_13.htm), accessed 16 December 2026.
5. [Venture Global, CP2 design by phase](https://www.sec.gov/Archives/edgar/data/2007855/000095012324007356/filename1.htm) and [Plaquemines application](https://www.energy.gov/sites/default/files/2026-02/Ex.%2010%20Plaquemines%20LNG%20second%20uprate%20application.pdf#page=9), accessed 16 December 2026.
