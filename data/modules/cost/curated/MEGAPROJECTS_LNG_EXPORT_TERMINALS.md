# Megaprojects: LNG export terminals

[Table](megaprojects_lng_export_terminals.csv) · [Sources](megaprojects_lng_export_terminals_sources.csv) · Loader: `worldenergydata.cost.megaprojects`

The table covers 38 projects and 93 source records accessed on 15 and 16 December 2026.

A reference class of public cost and schedule figures for LNG export
(liquefaction) projects with a final investment decision (FID) in 2005 or
later. It supports the Megaprojects article series, which covers what these
projects cost, what goes into the cost, and what constrains them.

## Scope

* One row per phase or stage that took its own FID: Sabine Pass Trains 1 to
  4, Train 5 and Train 6 are three rows.
* 19 projects in North America (United States, Canada, Mexico) and 19
  elsewhere (Australia, Russia, Qatar, Africa, Asia, South America).
* Onshore plants and floating LNG (FLNG) are both in scope. Import
  (regasification) terminals are not.
* Only public material: operator releases, SEC filings, government pages and
  trade press. No figure is filled by assumption. A blank field means the
  figure was not public or was not found.

## Field definitions

| Field | Meaning |
|---|---|
| `LNG_PROJECT_ID` | Stable lowercase key, joins to the sources table. |
| `LNG_PROJECT`, `COUNTRY`, `OPERATOR` | As named in the sources. Operator at the time of the latest source; earlier operators in `NOTES`. |
| `CAPACITY_MTPA` | Nameplate liquefaction capacity of this phase, million tonnes per annum. |
| `TRAINS` | Number of liquefaction trains in this phase. Small modular units count as trains. |
| `DEVELOPMENT_TYPE` | `greenfield`, or `brownfield` for an expansion at an existing LNG site or the conversion of an import terminal. |
| `FID_YEAR` | Year of the final investment decision. Where there was no formal FID, `NOTES` says which event is used. |
| `STARTUP_PLANNED` | First LNG or first cargo as planned at FID, `YYYY` or `YYYY-MM`. |
| `STARTUP_ACTUAL` | First LNG production or first cargo, whichever the source states, `YYYY` or `YYYY-MM`. `NOTES` gives both when known. |
| `ANNOUNCED_COST_MM` | Cost stated at or near FID, millions of `ANNOUNCED_COST_CURRENCY`. |
| `ANNOUNCED_COST_CURRENCY`, `LATEST_COST_CURRENCY` | Three-letter currency codes for each amount. Where the operator published a conversion, `NOTES` identifies the original amount and the exchange rate. |
| `ANNOUNCED_COST_MONEY_YEAR` | Year the figure was stated. Figures are nominal (money of that year). Blank when the statement date is unknown. |
| `ANNOUNCED_COST_IS_ESTIMATE` | `true` for a third party or press estimate, an "about" or "more than" figure, a range midpoint, a financing package used as a cost proxy, or a figure seen only in a headline or search summary. `false` for a specific operator or filing figure. |
| `LATEST_COST_*` | Final or latest reported cost, same conventions. Blank when no figure distinct from the announced one is public. |
| `COST_SCOPE` | What the cost covers, in words. |
| `COST_SCOPE_CLASS` | `integrated_upstream` (fields, pipelines and plant), `liquefaction_plant` (plant, its storage and marine works, and any dedicated feed pipeline), `epc_only` (an EPC contract value), or `unknown`. |
| `STATUS` | `operating`, `partially_operating`, `under_construction` or `suspended`, as of the latest source. |
| `REPORTED_ON_BUDGET` | For an operating project with an announced budget and no exact latest cost, `true` means the operator reported completion on budget. Use `false` for an explicit overrun and leave blank without a reported outcome. |
| `NOTES` | Caveats, conflicts between sources, and where a figure rests on a weak source. |

### Derived columns

Computed by `derive_lng` in the loader, written to the CSV, and recomputed by
the tests. Recompute after editing with
`python -m worldenergydata.cost.megaprojects --write`.

| Field | Rule |
|---|---|
| `COST_PER_TPA` | Cost in millions divided by `CAPACITY_MTPA`, which gives currency units per tonne per annum of capacity, rounded to whole units. Uses the latest cost when public, otherwise the announced cost. Blank when cost or capacity is blank. |
| `COST_PER_TPA_CURRENCY` | Currency of the cost used. The loader applies no exchange rate. |
| `COST_PER_TPA_BASIS` | `latest` or `announced`. |
| `COST_GROWTH_PCT` | `(latest / announced - 1) * 100` for two amounts in the same currency. A cited on-budget outcome counts as 0.0% when the exact latest amount is unavailable. Otherwise blank. |
| `COST_GROWTH_BASIS` | `provisional` for any project still under construction, partially operating or suspended, even if growth is blank. Operating projects use `latest_vs_announced` for two amounts in the same currency or `reported_on_budget` for a 0.0% result based on the operator's statement. Blank if growth is unknown for an operating project. |
| `SCHEDULE_SLIP_MONTHS` | Months from `STARTUP_PLANNED` to `STARTUP_ACTUAL`. Exact when both are at month precision. When either is year only, 12 times the year difference. |
| `SLIP_PRECISION` | `month` or `year`, telling which rule was used. |

At Gorgon, Chevron translated its AUD 43 billion FID estimate to USD 37 billion
at the 11 September 2009 rate. Western Australia reported USD 54 billion at
first shipment. That gives USD 3,462 per tpa and 45.9% growth in USD, which
includes exchange rate effects.

## Reading the numbers

* **Compare within one `COST_SCOPE_CLASS`.** Australian, PNG and Russian rows
  carry upstream fields and pipelines (`integrated_upstream`) and sit
  between 1,076 and 4,048 USD per tpa. US plants that buy pipeline gas sit
  between 556 and 1,061 USD per tpa. That gap is mostly scope, not efficiency.
* **Financing is not cost.** Plaquemines, Rio Grande and CP2 figures are
  project financing packages, used as a proxy and flagged in `COST_SCOPE`.
* **Check the growth basis.** Exclude `provisional` rows from completed-project
  comparisons. Even for an operating plant, the latest figure can be a budget
  revision. The estimate flags describe the source and precision of a figure.
  For example, Woodside's Q2 2024 estimate implies 4.2% provisional growth
  for Scarborough.
* **Freeport** budgeted USD 12.5 billion for all three trains, including
  owner's costs and interest during construction. The separate USD 3 billion
  funding package is excluded. The USD 13.5 billion facility figure at full
  operation gives 8.0% growth.
* **Yamal** reached full capacity on budget according to NOVATEK. Its 0.0%
  records that statement. The latest amount stays blank and cost per tpa
  uses the USD 26.9 billion FID budget.
* **Nominal money.** No escalation has been applied. A 2009 dollar and a 2025
  dollar sit in the same column; use `ANNOUNCED_COST_MONEY_YEAR` to escalate.
* **Year precision slip** is coarse: planned 2016 and actual October 2018 both
  read as a 24 month slip.

## Known gaps

* **Weak sourcing.** About half the cost figures rest on trade press or search
  summaries because the primary page refused automated access (HTTP 403 or
  429). Those rows are marked `true` in the estimate flag and say so in
  `NOTES`. Rows with a blank `QUOTE` in the sources table were not read in
  full and should be re-checked against the page before a figure is quoted in
  print. Peru LNG's cost rests only on an encyclopedia entry.
* **No cost at all:** Sabine Pass Train 6, Corpus Christi Stage 3, Calcasieu
  Pass, Greater Tortue Ahmeyim Phase 1.
* **No capacity:** Corpus Christi Stage 1 (filings give only a three train
  total), CP2 Phase 1 (sources conflict), Scarborough and Pluto Train 2,
  Nigeria LNG Train 7.
* **No FID year:** Angola LNG, Peru LNG, Greater Tortue Ahmeyim.
* **Planned start-up** is blank for most rows, so schedule slip is available
  for only 14 rows.
* **Primary filings not mined.** Cheniere and Sempra 10-K cost tables, DOE and
  FERC dockets would settle several US rows.
* **Not covered:** Pluto Train 1, Sabine Pass Stage 5, Snohvit (FID before
  2005), Sakhalin 2 (FID before 2005), and most Qatari and Malaysian trains,
  whose costs are not published.
* **Status dates** run to December 2026 at the latest; check Golden Pass,
  Port Arthur, Rio Grande and Woodfibre before publishing.

## Refresh

Edit the CSVs by hand, add a source row for every changed figure, then run
`python -m worldenergydata.cost.megaprojects --write` and
`pytest tests/unit/cost/test_megaprojects.py`.
