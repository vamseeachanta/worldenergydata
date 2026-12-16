# Megaprojects: large data center campuses

[Table](megaprojects_data_center_campuses.csv) · [Sources](megaprojects_data_center_campuses_sources.csv) · Loader: `worldenergydata.cost.megaprojects`

**Accessed:** 2026-12-15. **Rows:** 29 campuses. **Source rows:** 55.

A reference class of public announcements for large data center campuses
since 2020, mostly AI training and inference campuses. It supports the
Megaprojects article series alongside the
[LNG export terminal table](MEGAPROJECTS_LNG_EXPORT_TERMINALS.md).

## Scope

* Campuses announced in 2020 or later with a stated plan of roughly 100 MW or
  more, or an investment of roughly 2 billion USD equivalent or more.
* 16 rows in the United States and 13 elsewhere (UAE, Norway, United
  Kingdom, India, Portugal, Sweden, France, Saudi Arabia, Kenya, Malaysia).
* One row per campus. Where one campus has two names (Stargate Shackelford
  County is Vantage Frontier; Stargate Dona Ana County is Project Jupiter) it
  is counted once. One aggregate row (Anthropic with Fluidstack) covers a
  multi-site pledge and is labelled as such.
* Only public material: company releases, state and county releases,
  regulator filings and trade press. A blank field means not public or not
  found.

## Field definitions

| Field | Meaning |
|---|---|
| `CAMPUS_ID` | Stable lowercase key, joins to the sources table. |
| `CAMPUS`, `OWNER` | As announced. Developer, tenant and partner roles are in `OWNER` or `NOTES`. |
| `LOCATION`, `STATE_OR_REGION`, `COUNTRY` | City or county, state or region, country. |
| `PLANNED_CAPACITY_MW` | Planned capacity as stated, in MW. |
| `CAPACITY_BASIS` | `IT` when the source says IT or critical IT load; `facility` when it states total facility or grid supply; `unspecified` when it says only MW or GW. Blank when capacity is blank. |
| `ANNOUNCED_CAPEX_MM` | Announced investment, millions of `CAPEX_CURRENCY`. No currency conversion anywhere. |
| `CAPEX_MONEY_YEAR` | Year the figure was stated; nominal. |
| `CAPEX_IS_ESTIMATE` | `true` for a third party estimate, an "up to", "more than" or "about" figure, a sum of stated parts, or a figure seen only in a summary. `false` for a specific company or government figure. |
| `CAPEX_SCOPE` | What the figure covers, as far as the source says. Multi-site and multi-year pledges are flagged here. |
| `POWER_SOURCE_NOTES` | Utility, on-site generation, nuclear or renewable arrangements as reported. |
| `ANNOUNCEMENT_DATE` | First public announcement, `YYYY-MM` or `YYYY-MM-DD`. |
| `STATUS`, `STATUS_AS_OF` | `announced`, `under_construction`, `partially_operating`, `operating`, `paused` or `cancelled`, and the month of the source that supports it. |
| `NOTES` | Caveats and conflicts between sources. |

### Derived column

| Field | Rule |
|---|---|
| `COST_PER_MW_MM` | `ANNOUNCED_CAPEX_MM / PLANNED_CAPACITY_MW`, millions of `CAPEX_CURRENCY` per MW, two decimals. Computed on whatever `CAPACITY_BASIS` the row carries. Blank when either input is blank. |

Computed by `derive_data_center` in the loader and recomputed by the tests.
Example: Vantage Lighthouse, 15,000 USD million over 902 MW of IT load gives
16.63 USD million per MW.

## Reading the numbers

* **Only 12 rows have a cost per MW.** Most hyperscaler announcements give
  dollars or megawatts, rarely both for the same scope.
* **Check `CAPEX_SCOPE` before comparing.** Some figures include servers and
  chips (Meta Prometheus, an Epoch AI estimate; Fluidstack France), which
  can multiply the cost per MW several times over a building and power
  figure. Others are multi-year pledges covering several sites or energy
  infrastructure (Google India, Brookfield Sweden).
* **Check `CAPACITY_BASIS`.** IT load is smaller than facility or grid
  supply, so cost per MW of IT is higher than cost per MW of grid capacity.
  Most rows are `unspecified`.
* **Currencies are not converted.** Six non-USD rows (GBP, EUR, SEK, MYR)
  carry cost per MW in their own currency.
* **Figures excluded on purpose:** Abilene's phase two financing
  (financing, not cost), Project Jupiter's 165 billion USD bond authorization
  (a 30 year maximum, not a build cost), the Pennsylvania 20 billion USD
  pledge (two campuses, not split), Stargate Norway's 1 billion USD (first
  20 MW only) and the Kenya 1 billion USD package (not only the data
  center). Each is described in `CAPEX_SCOPE`.

## Known gaps

* **No cost:** Stargate Abilene, Project Jupiter, Stargate Michigan, AWS
  Salem Township, Stargate UAE, Stargate Norway, Nscale Loughton, Reliance
  Jamnagar, Microsoft and G42 Kenya.
* **No capacity:** xAI Southaven, Microsoft Fairwater, the three AWS
  campuses in Mississippi, North Carolina and Indiana, Google West Memphis,
  Anthropic with Fluidstack, Project Jupiter and HUMAIN with AirTrunk.
* **Conflicting capacity:** QTS Cambois is 720, 750 or 1,100 MW depending on
  source (the table carries the 1,100 MW planning filing); Brookfield Sweden
  750 MW or 1 GW.
* **Weak sourcing.** Several pages refused automated access; rows with a
  blank `QUOTE` were confirmed only from search summaries and should be
  re-read before a figure is quoted in print. Fluidstack France and HUMAIN
  with AirTrunk rest on summaries of the primary release.
* **Stale status:** Fluidstack France (2025-02), Brookfield Sweden (2025-06),
  Kenya (2024-05), STACK Johor (2025-08) and HUMAIN (2025-10) have no later
  status source.
* **Not covered:** xAI Colossus in Memphis (no public cost, capacity or
  dated announcement), Stargate Lordstown and Milam County, Empyrion Johor,
  and most Chinese campuses.

## Refresh

Edit the CSVs by hand, add a source row for every changed figure, then run
`python -m worldenergydata.cost.megaprojects --write` and
`pytest tests/unit/cost/test_megaprojects.py`.
