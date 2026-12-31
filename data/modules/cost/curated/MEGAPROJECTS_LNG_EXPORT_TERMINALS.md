# LNG export terminals

The [project table](megaprojects_lng_export_terminals.csv) supplies the capital cost chart and the export pipeline. Its 66 records include 31 unstarted phases with a dated investment decision and four proposals with a dated target. The [source register](megaprojects_lng_export_terminals_sources.csv) links each observation to public evidence.

## 1. Coverage on 30 December 2026

**Table 1. Records by project status**

| Status | Rows | Treatment |
|---|---:|---|
| operating | 26 | Historical reference |
| partially_operating | 3 | Exclude whole-phase capacity from the pipeline |
| under_construction | 26 | 24 with a dated decision, two without |
| sanctioned | 7 | Decision reported, construction progress unconfirmed |
| pre_fid | 4 | Target only |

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
| `ANNOUNCED_COST_*`, `LATEST_COST_*` | `MM` in millions, `CURRENCY` as a three-letter code, `MONEY_YEAR` as nominal reporting year, `IS_ESTIMATE` for approximations, secondary estimates and ranges. Keep loans, debt, equity, grants, financing costs, construction interest, allowances for funds used during construction (AFUDC) and debt service reserves in `NOTES` when they describe only part of the cost. To describe a total, put the financing treatment directly after it, as in "Total project cost including financing costs", "Capital cost excluding interest during construction" or "Whole plant including debt service reserve". The checks read hyphens and repeated whitespace as spaces. Latest is a separate observation. |
| `COST_SCOPE`, `COST_SCOPE_CLASS` | Read inclusions before comparing. Classes are `integrated_upstream`, `liquefaction_plant`, `epc_only` and `unknown`. |
| `FINANCING_COSTS` | Whether the cost includes financing costs (interest during construction and fees): `included`, `excluded` or `not_stated`. Set for every row with a cost, blank without one. An explicit project total that includes or excludes financing, interest or AFUDC requires the matching flag. A grant or reserve in the total does not establish interest treatment. |
| `STATUS`, `REPORTED_ON_BUDGET`, `NOTES` | The schema also allows `suspended`. Use the budget flag only for a reported outcome without an exact latest cost. Notes explain timing, scope and uncertainty. |

All 66 rows have capacity and concept. Train count is available for 55, original schedule for 33, actual start for 29 and expected start for 33. There are 46 announced costs and 27 later amounts (52 rows with either). A blank means unknown, inapplicable or outside the quoted scope.

### 2.1 Derived values

`COST_PER_TPA` divides millions of currency by Mtpa, preferring latest over announced. `COST_PER_TPA_CURRENCY` and `COST_PER_TPA_BASIS` identify that choice. No exchange rates or inflation adjustments are applied.

`COST_GROWTH_PCT` is 100 times (latest / announced minus one) for like currencies. `COST_GROWTH_BASIS` distinguishes provisional cases, numeric comparisons and a reported on-budget outcome recorded as zero. Currency movements, scope changes and estimates can affect apparent growth. `SCHEDULE_SLIP_MONTHS` compares actual with the original plan. `SLIP_PRECISION` is month when both months are known, otherwise year, using 12 times the year difference.

For Papua LNG, the USD 14 billion estimate covers the whole development. The denominator is 4 Mtpa of new capacity, giving 14,000 / 4 = USD 3,500 per tpa. The 6 Mtpa nominal total includes 2 Mtpa of access to existing trains.

### 2.2 Website outputs

**Figure 1. Reported capital cost per tonne per annum of capacity, by project and year of FID**

`lng_figure_1.csv` contains 18 ordered observations. `FIGURE_1_ORDER` selects and sorts projects. `FIGURE_1_LATEST` selects later markers. Each point defaults to the row's USD amount and capacity. Paired `FIGURE_1_*` minimum and maximum fields override capacity in Mtpa or FID and later cost in USD millions for the comparison described by `FIGURE_1_BASIS`. Divide lower cost by upper capacity and upper cost by lower capacity. Equal endpoints draw a point. Missing later endpoints draw nothing.

For example, LNG Canada uses the USD plant estimates even though the project headline is CAD. Golden Pass uses sanction capacity of 16 Mtpa. Prelude uses guidance and an implied partner estimate. Corpus Christi Stage 3 uses its EPC contract price at FID (USD 5,484 million / 10 Mtpa = 548 USD per tpa), which excludes owner costs and the pipeline. No point is derived from a loan. Keep those qualifications with the graphic. Rio Grande Phase 1 gives 18,000 / 17.6 = 1,023 USD per tpa rounded to whole dollars [6]. The approximate chart label of 1,020 rounds to tens. Its cost includes financing costs (`FINANCING_COSTS` is `included`).

`lng_sanctioned.csv` includes unstarted phases with an actual decision. Review any suspended rows separately. `lng_pre_fid.csv` includes only named proposals with targets. Do not combine the two as committed supply.

## 3. Review and refresh

The review corrected Cameron to its 13.5 Mtpa sanction design, distinct from 12 Mtpa export capability [4]. It corrected Cove Point's reported plant cost to about USD 4 billion and removed Woodfibre's ambiguous dollar amounts. It recovered Angola, Peru and Greater Tortue decisions, Sabine Pass Train 5 and Corpus Christi Stage 3 first production, the Coral South budget and the two Corpus Christi Stage 1 train capacities. It separated CP2 and Plaquemines train counts by phase [3, 5]. Pluto Train 2 excludes existing throughput. Nigeria's increase includes debottlenecking.

Recheck operator updates, annual reports and regulator filings at each decision, cost revision, commissioning or cargo. Preserve original plans. On sanction, replace the target with the reported date and year. Add source rows under the same ID. Record the publisher, URL, available publication date, access date, supported input names separated by semicolons and an optional short quotation. `ACCESS_RESULT` records whether the page opened during review. An opened page may still lack individual figures. Of 269 citations, 219 were opened and 50 were unavailable. The generated `source_review.csv` lists affected fields and URLs across both tables, including cases with a second citation.

Supply CSV dictionaries with text keys and values. Use empty strings for blanks. Each reported cost must be positive and finite, with a three-letter currency code, a four-digit reporting year from 2000 through the current year and a lowercase `true` or `false` estimate flag. A cost needs a descriptive scope and a financing flag. Leave the related metadata blank when an amount is missing.

Run from the repository root in the project Python environment with the cost package available. The executable schema and public loaders are in [megaprojects.py](../../../../packages/worldenergydata-cost/src/worldenergydata/cost/megaprojects.py).

```sh
python -m worldenergydata.cost.megaprojects --root . --write
python -m pytest --noconftest tests/unit/cost/test_megaprojects.py
python scripts/cost/export_megaprojects.py "${TMPDIR:-/tmp}/megaprojects"
```

## 3a. Cost gap search, 29 December 2026

Rows with a published cost rose from 44 to 56 of 66, and rows with a later or final cost from 16 to 25.

- **New costs (12):** Sabine Pass Train 6, Corpus Christi Stage 3 and Trains 8 and 9, Sabine Pass Expansion Phase 1 and North Field South. Each is the EPC contract price (`epc_only`) from operator filings or a QatarEnergy statement. Calcasieu Pass uses the owner's 2025 prospectus total (USD 10 bn) as a later cost, because no cost was published at its 2019 decision; it has no announced cost and no growth. Cap Lopez and Marsa LNG are plant figures from the owner and the Oman News Agency. Coral North, Papua LNG and Abadi LNG are integrated upstream values from the Mozambique government, TotalEnergies and Indonesia's energy ministry. Woodfibre LNG has only the owner's 2025 update (USD 8.8 bn) as a latest cost.
- **Later costs (9):** Corpus Christi Stage 3 and Sabine Pass Train 6 after change orders; Port Arthur Phases 1 and 2 and Rio Grande Trains 4 and 5, restated in third quarter 2026 filings; APLNG at AUD 24.7 bn (Origin, 2013 and 2014); and Peru LNG's USD 3.8 bn total at its 2010 inauguration. Woodfibre is counted here too.
- **Second reader, round 2 (30 December 2026):** Peru LNG's announced figure (an undated encyclopedia value equal to the 2010 total) is blanked, so no 0.0 % growth is derived from one figure used twice; its scope now names the plant, pipeline and marine terminal. Calcasieu Pass moves to the later cost and leaves Figure 1, whose 2019 point was a financing amount. Figure 1 has 18 points.
- **Left blank (10 without cost):** Greater Tortue Phase 1, LNG Canada Phase 2, Argentina LNG, Southern Energy, North Field West, Ust-Luga, Rio Grande Train 6, Ksi Lisims, Rovuma LNG and Sabah ZLNG. The figures found were partner shares, lifetime totals that include upstream or pipelines, contractor revenue bands, or press figures without an owner or government quote.
- **Not set at the time, so cost and financing were not mixed:** on 29 December Rio Grande Phase 1 and Commonwealth LNG carried a financing package as the announced figure, and Plaquemines Phases 1 and 2 and CP2 Phases 1 and 2 used one as a proxy. Section 3b replaces or blanks all six; no row now records a financing package as a cost.

## 3b. Financing review, 30 December 2026

A loan is not a cost. Six rows had recorded a financing package as the project cost. Rows with a published cost fall from 56 to 52 of 66; rows with a later cost rise from 25 to 26 (27 after round 2, when Calcasieu Pass moves to the later cost).

- **Owner cost found (2):** Rio Grande Phase 1 now uses NextDecade's total expected capital cost of USD 18.0 bn, including financing costs, from its 2023 annual report and restated in the third quarter 2026 10-Q [6]. The separate USD 18.4 bn financing package combined debt and equity. Commonwealth LNG uses Caturus's own FID figure of a USD 13 bn project [7]; it replaces the USD 9.75 bn financing.
- **Left blank (4):** Plaquemines Phases 1 and 2 and CP2 Phases 1 and 2. Venture Global states cost only for two phases together: Plaquemines USD 23.3 to 23.8 bn (2024 annual report) and CP2 USD 32.5 to 33.5 bn (2025 annual report), both including financing costs [8]. The financing amounts (USD 13.2, 7.8, 15.1 and 8.6 bn) are kept in `NOTES`. Plaquemines Phases 1 and 2 and CP2 Phase 1 leave Figure 1.
- **Totals that include financing:** Cameron Trains 1 to 3, Corpus Christi Stage 1, Rio Grande Trains 4 and 5, Calcasieu Pass, Freeport, Port Arthur Phase 1, Cedar LNG and Rio Grande Phase 1 now carry `FINANCING_COSTS` = `included`. All other rows with a cost say `not_stated`.

## 4. References

1. [IEA, Global LNG Capacity Tracker](https://www.iea.org/data-and-statistics/data-tools/global-lng-capacity-tracker), accessed 16 December 2026.
2. [IGU, World LNG Report 2026, appendices 1 and 2](https://device.report/m/2194e8bd0d3d71c271bcddabe3cdf13bf8425cc62a1c17e7bac0d29ed1b26bc1.pdf), accessed 16 December 2026.
3. [Venture Global, Plaquemines progress filing with DOE](https://www.energy.gov/sites/default/files/2026-10/VG%20Plaquemines%20October%202026%20DOE%20Progress%20Report.pdf), accessed 16 December 2026.
4. [Sempra, 2014 annual filing](https://www.sec.gov/Archives/edgar/data/86521/000008652115000011/ex_13.htm), accessed 16 December 2026.
5. [Venture Global, CP2 design by phase](https://www.sec.gov/Archives/edgar/data/2007855/000095012324007356/filename1.htm) and [Plaquemines application](https://www.energy.gov/sites/default/files/2026-02/Ex.%2010%20Plaquemines%20LNG%20second%20uprate%20application.pdf#page=9), accessed 16 December 2026.
6. [NextDecade, 2023 annual report (Form 10-K)](https://www.sec.gov/Archives/edgar/data/1612720/000162828024010236/next-20231231.htm) and [third quarter 2026 10-Q](https://www.sec.gov/Archives/edgar/data/1612720/000161272026000062/next-20260930.htm), accessed 30 December 2026.
7. [Caturus, final investment decision for Commonwealth LNG](https://caturus.com/caturus-announces-final-investment-decision-for-9-5-mtpa-commonwealth-lng-export-facility-in-cameron-la/), 15 May 2026, accessed 30 December 2026.
8. [Venture Global, 2024 annual report (Form 10-K)](https://www.sec.gov/Archives/edgar/data/2007855/000200785525000010/vginc10-kxye2024.htm) and [2025 annual report (Form 10-K)](https://www.sec.gov/Archives/edgar/data/2007855/000200785526000013/vg-20251231.htm), accessed 30 December 2026.

## Continual improvement

Check each phase against later owner filings for a project cost, financing treatment and start date. Keep the published precision of each estimate.
