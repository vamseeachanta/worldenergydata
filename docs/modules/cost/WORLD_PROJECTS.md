# World projects table

**The table contains 257 project records across 43 country entries.**
Of the 166 records with a published cost, 163 have a US dollar value.
Sources reported 108 costs in USD. The build converted 55 others at annual
average exchange rates. It joins six duplicate pairs among 80 register rows
and 183 staging rows.
It retains all 263 source keys for [#2954](https://github.com/vamseeachanta/worldenergydata/issues/2954), step 1.

Seven programme totals can cover several investment decisions or overlap
individual phases. The decision year (`FID_YEAR`) is blank on 64 records.
The record count cannot establish how many decisions were made.

```bash
python -m worldenergydata.cost.world_projects            # rebuild the three tables
python -m worldenergydata.cost.world_projects --check    # fail if a committed table is stale
```

## Inputs and outputs

| File (under `data/modules/cost/`) | Role |
|---|---|
| `curated/sanctioned_projects.csv` | Input: the curated register, read through `escalation.build_projects`, so statement years match `sanctioned_projects_2026.csv` |
| `staging/*-2016-2026.csv` | Input: the four regional lists, read through `sanctioned_register.load_register` |
| `curated/fx_annual_rates.csv` | Input: yearly exchange rates (see below) |
| `world/world_projects.csv` | Generated project, phase and programme records |
| `world/world_project_joins.csv` | Output: each duplicate joined, and each near match kept apart, with the reason |
| `world/world_project_ids.csv` | Output: the id ledger, source row to `PROJECT_ID` (append-only) |

Table 1. The inputs are not changed. A number is edited only in its source table,
and the build is then run again. Current readers of `sanctioned_projects.csv` and
`sanctioned_projects_2026.csv` are not affected.

## Rules

- **Record scope.** The inferred `RECORD_SCOPE` groups 7 programme records,
  64 separately named phases and 186 other projects. Programme wording in the
  name or cost scope, a budget for both phases, or an explicit combined
  investment across decisions takes precedence over phase tags. The default
  `project` label makes no claim about the number of decisions.
  [Reliance and BP](https://www.ril.com/sites/default/files/2023-01/Media-Release-RIL-BP-11062019.pdf)
  give about USD 5,000 million for KG-D6 (WP-00036) across sanctions in
  2017, 2018 and 2019. The [Petrobras filing](https://www.sec.gov/Archives/edgar/data/1119639/000129281422001285/pbraform20f_2021.htm)
  covers Mero 1–4 (WP-00113). Exclude such totals from single-decision
  comparisons and never add them to overlapping rows such as Mero 3 and 4.
- **Phase tags.** Explicit phase, stage and step labels and standalone suffixes
  such as Mero 3 identify phases. Field and block identifiers such as B-147,
  KG-DWN-98/2 Cluster-2 and [BM-C-33](https://www.equinor.com/news/20230508-final-investment-decision-bm-c-33-brazil)
  stay in the name.
- **Duplicates.** Two rows join only when the country, the name, the
  phase and the decision (FID) year all agree. If either year is unknown, the
  rows are not joined. Before names are compared, update tags such as
  `(cost update 2024)`, bracketed text, `incl. ...` clauses and common words
  (project, development, field, gas) are removed. `A / B` gives two names.
  The register takes priority. Staging can supply missing fields or a missing
  cost with its currency, year and scope together. `FILLED_FROM` identifies
  each staging contribution. `VALUE_CONFLICTS` lists differing nonblank
  values in register then staging order, including differences in wording.
- **Well plans and start dates.** The total, producers and injectors come from
  one source. A more complete plan must agree with every held well value.
  For WP-00048, [Vår Energi’s original plan](https://varenergi.no/news/plan-to-extend-production-from-the-balder-area-in-the-north-sea-to-2045/)
  had 13 producers and one injector. The [revision](https://varenergi.no/news/update-on-balder-x-project/)
  has 14 producers and one injector, matching the register total of 15.
  The build reads the explicit breakdown in the register notes and checks the sum.
  Staging replaces a forecast only when its notes identify the superseded
  year and operator confirmation of the replacement. Balder’s 2024 forecast
  gave way to [first oil in June 2025](https://varenergi.no/en/operations/our-key-hubs/balder-area/).
- **Permanent IDs.** `world_project_ids.csv` maps every source key to its
  `PROJECT_ID`. Before assigning new IDs, both rebuild and `--check` compare
  the ledger with every existing project row and both sides of each join
  report row. A missing or changed assignment stops the build before writing.
  Restore a damaged ledger from version control. Only a first build without
  either generated table can start with an empty ledger. A new project gets
  the next ID above the highest stored number. A new source for a known
  project shares its ID. Conflicting IDs or a split that would give one ID
  to separate records require a reviewed correction.
- **Cost as published.** `COST_PUBLISHED_MM`, `COST_CURRENCY`,
  `COST_STATEMENT_YEAR` and `COST_SCOPE` / `COST_BASIS` are kept as the source
  gives them. `COST_STATEMENT_YEAR_BASIS` is `stated`, `held_decision` (from
  `sanctioned_project_cost_years.csv`) or `fid_year_fallback`, the same choice
  the escalation code makes. `COST_USD_MM_STATED` keeps a USD figure that the
  source itself printed beside a local-currency figure. If `CAPEX_LOCAL` is
  blank, marked `not public` or absent, the loader uses any stated USD
  amount as the published cost in USD. No exchange rate applies.
- **US dollars.** A USD cost is copied (`published_usd`). Any other currency is
  converted at the yearly average rate of its statement year
  (`fx_annual_average`). `FX_USD_PER_UNIT`, `FX_SERIES`, `FX_SOURCE_URL` and
  `FX_ACCESSED_DATE` record the rate used. `COST_USD_MM_2026` restates the USD
  value to 2026 with the existing `CostEscalator`. For the 67 costs sourced
  from the register, the result matches `CAPEX_USD_MM_2026` in
  `sanctioned_projects_2026.csv`. Balder’s sanctioned cost comes from staging.
- **Scope inputs.** `gross_or_net(text, basis)` and `includes_lng_plant(text)`
  accept strings that can be encoded as UTF-8 and contain no NUL. Both
  classifiers accept blanks. With no evidence they return an empty string
  and `False`, respectively. Both flags are inferred from the source text.
- **Gross or net.** `COST_GROSS_NET` is `gross`, `net`, or blank when the source
  does not say, or says both. The staging `CAPEX_SCOPE` column is read first,
  then the basis text if the scope is silent. A percentage by itself says
  nothing about the cost basis. The builder ignores percentage modifiers
  before removing denied alternatives. A leading named share still counts as
  net when the source says "100% gross cost not public" or "gross (100%)
  cost not public". "Gross cost not net" stays gross. "Net basis not
  established" and "gross = net" give no basis. An exclusion about another
  asset, as in "gross cost not including the leased FPSO", leaves gross intact.
  In the regression test, adding "not 100% gross" to the scope of WP-00116
  preserves the stated net basis.
  [BHP’s filing](https://www.sec.gov/Archives/edgar/data/811809/000119312519013343/d689954d6k.htm)
  identifies the AUD 200 million West Barracouta investment as BHP’s share.
  WP-00154 records
  [Woodside’s second quarter 2018 report](https://www.woodside.com/docs/default-source/investor-documents/quarterly-and-half-yearly-pdfs-and-data-tables/19-07-2018-second-quarter-2018-report6e46e0809497497ba5e529698ccf1359.pdf).
  PDF page 5 (printed page 4) gives the Pluto water handling cost of about
  USD 130 million. PDF page 18 (printed page 17) says figures represent
  Woodside’s share unless stated otherwise. The table therefore counts
  WP-00154 as net. Of the 166 published costs, 137 are gross, 6 are net and
  23 are unclassified.
- **LNG plant.** The builder uses the project name only if neither the cost
  scope nor the basis mentions a plant. For example, "excludes the FLNG unit"
  overrides "Coral South FLNG" in the name. The builder sets
  `COST_INCLUDES_LNG_PLANT` to `True` when a clause mentions
  liquefaction, an LNG train or plant, an FLNG unit or mtpa capacity and no
  negative wording (`excl`, `exclude`, `not`, `no`, `n't`, `without`,
  `except`, `outside`) governs it. Clauses end at `;`, `|` or a full stop that
  is neither a decimal point nor the point of `excl.`, `incl.`, `approx.` or
  `No. 3`. Parenthetical capacities stay with the plant through any trailing
  exclusion. Both "no LNG plant (3.8 mtpa)" and "LNG plant (3.8 mtpa)
  excluded" leave the flag false. An exclusion list extends across commas
  until an explicit inclusion. A contrast with another asset starts a new
  clause, so "includes the LNG plant but not the export pipeline" sets the
  flag. An aside such as "(not the upstream)" also leaves an included plant
  intact. A separate included train still counts. Ten costs are marked.
  Barossa excludes the Darwin LNG life extension and is unmarked.
- **Blank stays blank.** A value the source does not give is left empty. No
  estimate fills a gap. The builder rejects malformed or nonfinite numeric
  cells and nonpositive FX rates. The staging loader accepts finite,
  nonnegative decimals such as `.5`, `1.`, `+0.5` and `1,234.5`. Optional absent quantities,
  blank cells and `not public` in the regional lists contribute no coverage.

## Exchange rates

Board of Governors of the Federal Reserve System, G.5A Foreign Exchange Rates
(annual averages of daily noon buying rates in New York), 2016-2025. The values
are taken from the FRED copies of the series (AEXUSAL, AEXUSEU, AEXUSUK,
AEXINUS, AEXNOUS), accessed on 29 December 2026. All 50 values were checked
against the G.5A release tables of
[2 January 2019](https://www.federalreserve.gov/releases/g5a/20190102/default.htm),
[3 January 2022](https://www.federalreserve.gov/releases/g5a/20220103/default.htm)
and the [current release](https://www.federalreserve.gov/releases/g5a/current/default.htm)
(5 January 2026). For early rupee rates the 2019 release rounds to two
decimals. [FRED AEXINUS](https://fred.stlouisfed.org/data/AEXINUS.txt) gives the
full precision. Each rate is stored in the direction the Board publishes it:
USD per unit for AUD, EUR and GBP, and units per USD for INR and NOK. The code
inverts INR and NOK. The 2026 annual average is not yet published, so the three
Norwegian costs stated in 2026 NOK have no USD value. `COST_USD_NOTE` gives this
reason.

Converting first and then escalating with US indices is a method choice. It
does not track cost inflation in the local currency.

## Duplicates joined

| Kept (register) | Joined (staging) | Why | Cost |
|---|---|---|---|
| Barossa | Barossa (cost update 2024) | Same name, country (Australia), no phase, FID 2021; the staging row says it updates the register row | Kept: USD 3,600 MM (2021). The listed USD 4,600 MM is the upper end of the [2024 range of USD 4,500–4,600 MM](https://www.offshore-mag.com/regional-reports/australia-new-zealand/article/14304103/legal-challenges-raise-costs-of-barossa-offshore-gas-project) |
| Scarborough (incl. Pluto Train 2) | Scarborough Energy Project incl. Pluto Train 2 (cost update 2024) | Same name, Australia, FID 2021; marked as an update | Kept: USD 12,000 MM. Listed: USD 12,500 MM (2024) |
| Mozambique LNG (Area 1) | Mozambique LNG (Area 1) (cost update 2025) | Same name, Mozambique, FID 2019; marked as an update | Staging row has no number |
| Bonga North | Bonga North (curated evidence update) | Same name, Nigeria, FID 2024; marked as an evidence update | Neither row has a number |
| Balder X / Balder Future | Balder Future (Balder X) - original PDO estimate | Same name (Balder Future), Norway, FID 2019; marked as an update | Register has only the revised USD 4,300 MM (actual column). Its sanctioned cost is filled with the original NOK 19,600 MM (2019) |
| Sangomar Phase 1 | Sangomar Phase 1 (cost update 2024) | Same name, Senegal, Phase 1, FID 2020; marked as an update | Staging row gives a range only, no number |

Table 2. `world_project_joins.csv` lists the same six rows. It also lists 35
near matches that were kept apart, each with its reason: Liza 1 and 2, Atlantis 1
and 3, Shenandoah and Shenandoah South, Troll Phase 3 stages, WDDM phases, and
others. Baleine Phase 3 stays apart from the Baleine programme row (phase
1-3, FID 2022), although its own notes call it an update. It is a separate
decision (FID 2026), so a Baleine total must not add the two.

## Coverage

Table 3 counts, for each country, the projects that have a cost (published,
in any currency), a recoverable volume, a water depth, and all three.

| Country | Projects | Cost | Volume | Depth | All three |
|---|---:|---:|---:|---:|---:|
| Norway | 52 | 44 | 32 | 22 | 17 |
| USA | 23 | 19 | 15 | 18 | 10 |
| Australia | 17 | 15 | 3 | 5 | 2 |
| Mexico | 17 | 1 | 1 | 5 | 1 |
| Brazil | 16 | 10 | 5 | 11 | 5 |
| Angola | 13 | 6 | 2 | 5 | 1 |
| United Kingdom | 12 | 9 | 11 | 7 | 5 |
| Egypt | 11 | 3 | 2 | 3 | 1 |
| Israel | 9 | 9 | 2 | 2 | 1 |
| Guyana | 7 | 7 | 5 | 1 | 1 |
| India | 7 | 7 | 1 | 7 | 1 |
| Indonesia | 7 | 3 | 0 | 3 | 0 |
| Malaysia | 6 | 2 | 0 | 2 | 0 |
| Azerbaijan | 5 | 4 | 1 | 4 | 1 |
| Nigeria | 5 | 2 | 2 | 3 | 1 |
| Gabon | 4 | 1 | 1 | 1 | 0 |
| Qatar | 4 | 1 | 0 | 0 | 0 |
| United Arab Emirates | 4 | 1 | 0 | 0 | 0 |
| Ghana | 3 | 2 | 1 | 2 | 1 |
| Mozambique | 3 | 3 | 0 | 0 | 0 |
| Thailand | 3 | 3 | 1 | 0 | 0 |
| Vietnam | 3 | 1 | 1 | 2 | 0 |
| Equatorial Guinea | 2 | 1 | 0 | 1 | 0 |
| Ivory Coast | 2 | 2 | 0 | 1 | 0 |
| Romania | 2 | 2 | 1 | 0 | 0 |
| Saudi Arabia | 2 | 0 | 0 | 0 | 0 |
| Trinidad and Tobago | 2 | 1 | 0 | 0 | 0 |
| Argentina | 1 | 1 | 0 | 1 | 0 |
| Canada | 1 | 0 | 0 | 1 | 0 |
| China | 1 | 0 | 0 | 1 | 0 |
| Denmark | 1 | 1 | 1 | 0 | 0 |
| Falkland Islands | 1 | 0 | 0 | 0 | 0 |
| Italy | 1 | 0 | 0 | 0 | 0 |
| Libya | 1 | 0 | 0 | 0 | 0 |
| Mauritania / Senegal | 1 | 0 | 0 | 1 | 0 |
| Netherlands | 1 | 1 | 0 | 0 | 0 |
| Philippines | 1 | 0 | 0 | 0 | 0 |
| Republic of the Congo | 1 | 1 | 0 | 1 | 0 |
| Russia | 1 | 0 | 0 | 0 | 0 |
| Senegal | 1 | 1 | 1 | 0 | 0 |
| Suriname | 1 | 1 | 1 | 0 | 0 |
| Timor-Leste | 1 | 1 | 1 | 0 | 0 |
| Turkey | 1 | 0 | 0 | 0 | 0 |
| **All 43 countries** | **257** | **166** | **91** | **110** | **48** |

Table 3. Generated by `coverage_markdown()`; a test keeps this table equal to
the data.

### Against the counts in the issue

| Item | Issue (dry run) | This table | Note |
|---|---:|---:|---|
| Register rows | 83 | 80 | `sanctioned_projects_2026.csv` has 83 rows for 80 projects; 3 rows are extra actual-cost rows |
| Projects | about 250 | 257 | |
| Countries | 43 | 43 | "Mauritania / Senegal" (Greater Tortue) counts as its own entry |
| With a cost | about 160 | 166 | 163 have a USD value |
| Cost and volume | about 80 | 78 | |
| Cost, volume and depth | about 50 | 48 | |
| All three, outside Norway | 31 | 31 | Norway has 17 |

Table 4. The issue's numbers came from a loose name match; this table uses the
stricter rule above.

## Limits

The build assumes the remaining historical disclosures as recorded in the
source tables. Regeneration checks the transformation. It does not independently
verify every historical disclosure.

- The duplicate rule is strict. Two rows for one decision with different names
  (for example a field name against a block name) stay apart, and are found
  only by review of `world_project_joins.csv`.
- Fields are not yet linked to a field register; that is step 3.
- Costs remain as wide as their sources: programme totals, phase costs and
  partner shares sit side by side. Use `COST_GROSS_NET`, `COST_SCOPE` and
  `COST_INCLUDES_LNG_PLANT` before comparing them.

## Continual improvement

Record well breakdowns, production dates and programme membership in structured
source columns so future updates need less interpretation of source text.
