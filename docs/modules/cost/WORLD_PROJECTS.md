# World projects table

Issue: [#2954](https://github.com/vamseeachanta/worldenergydata/issues/2954), step 1.

**The table has 257 investment decisions in 43 countries.** 166 have a published
cost, and 163 of those also have a US dollar value. It is built by a script from
the 80 projects in the curated register and the 183 rows in the four regional
staging lists. Six rows were duplicates and were joined. No source row was lost.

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
| `world/world_projects.csv` | Output: one row per investment decision |
| `world/world_project_joins.csv` | Output: each duplicate joined, and each near match kept apart, with the reason |
| `world/world_project_ids.csv` | Output: the id ledger, source row to `PROJECT_ID` (append-only) |

Table 1. The inputs are not changed. A number is edited only in its source table,
and the build is then run again. Current readers of `sanctioned_projects.csv` and
`sanctioned_projects_2026.csv` are not affected.

## Rules

- **One row per investment decision.** The phases of one field are separate
  projects. Phase tags are read from `Phase N`, `Stage N`, `Step N` or a final
  number in the name, so Liza Phase 1 and Liza Phase 2, and Mero 3 and Mero 4,
  stay apart.
- **Duplicates.** Two rows are one decision only when the country, the name, the
  phase and the decision (FID) year all agree. If either year is unknown, the
  rows are not joined. Before names are compared, update tags such as
  `(cost update 2024)`, bracketed text, `incl. ...` clauses and common words
  (project, development, field, gas) are removed. `A / B` gives two names.
  When rows are joined, the register row is kept. A blank field in it is filled
  from the joined row, and `FILLED_FROM` names the field and its source row. A
  value the kept row already holds is never overwritten. If the kept row has no
  cost, the joined row's cost is taken whole (amount, currency, year and scope
  together).
- **Permanent id.** `PROJECT_ID` (`WP-00001` onwards) is stored in
  `world_project_ids.csv` against every source row of the project. A rebuild
  reuses the stored ids, a new row gets the next free number, and an id is never
  reused.
- **Cost as published.** `COST_PUBLISHED_MM`, `COST_CURRENCY`,
  `COST_STATEMENT_YEAR` and `COST_SCOPE` / `COST_BASIS` are kept as the source
  gives them. `COST_STATEMENT_YEAR_BASIS` is `stated`, `held_decision` (from
  `sanctioned_project_cost_years.csv`) or `fid_year_fallback`, the same choice
  the escalation code makes. `COST_USD_MM_STATED` keeps a USD figure that the
  source itself printed beside a local-currency figure.
- **US dollars.** A USD cost is copied (`published_usd`). Any other currency is
  converted at the yearly average rate of its statement year
  (`fx_annual_average`). `FX_USD_PER_UNIT`, `FX_SERIES`, `FX_SOURCE_URL` and
  `FX_ACCESSED_DATE` record the rate used. `COST_USD_MM_2026` restates the USD
  value to 2026 with the existing `CostEscalator`; for the register rows it
  equals `CAPEX_USD_MM_2026` in `sanctioned_projects_2026.csv`.
- **Gross or net.** `COST_GROSS_NET` is `gross`, `net`, or blank when the source
  does not say, or says both. The staging `CAPEX_SCOPE` column is read first,
  then the basis text. Phrases such as "gross not stated" or "gross = net" are
  ignored. Gross and net figures are never combined: a joined row's cost
  replaces a cost only as a whole. 138 costs are gross, 5 are net, and 23 are
  unstated.
- **LNG plant.** `COST_INCLUDES_LNG_PLANT` is `True` when the cost text puts
  liquefaction, an LNG train or plant, an FLNG unit or mtpa capacity inside the
  cost, and the clause does not exclude it. Ten costs are marked. Barossa is not
  marked, because its cost excludes the Darwin LNG life extension.
- **Blank stays blank.** A value the source does not give is left empty. No
  estimate fills a gap.

## Exchange rates

Board of Governors of the Federal Reserve System, G.5A Foreign Exchange Rates
(annual averages of daily noon buying rates in New York), 2016-2025. The values
are taken from the FRED copies of the series (AEXUSAL, AEXUSEU, AEXUSUK,
AEXINUS, AEXNOUS), accessed on 29 December 2026. All 50 values were checked
against the G.5A release tables of
[2 January 2019](https://www.federalreserve.gov/releases/g5a/20190102/default.htm),
[3 January 2022](https://www.federalreserve.gov/releases/g5a/20220103/default.htm)
and the [current release](https://www.federalreserve.gov/releases/g5a/current/default.htm)
(5 January 2026). Each rate is stored in the direction the Board publishes it:
USD per unit for AUD, EUR and GBP, and units per USD for INR and NOK. The code
inverts INR and NOK. The 2026 annual average is not yet published, so the three
Norwegian costs stated in 2026 NOK have no USD value. `COST_USD_NOTE` gives this
reason.

Converting first and then escalating with US indices is a method choice. It
does not track cost inflation in the local currency.

## Duplicates joined

| Kept (register) | Joined (staging) | Why | Cost |
|---|---|---|---|
| Barossa | Barossa (cost update 2024) | Same name, country (Australia), no phase, FID 2021; the staging row says it updates the register row | Kept: USD 3,600 MM (2021). Listed: USD 4,600 MM (2024 revision) |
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

- The duplicate rule is strict. Two rows for one decision with different names
  (for example a field name against a block name) stay apart, and are found
  only by review of `world_project_joins.csv`.
- Fields are not yet linked to a field register; that is step 3.
- Costs remain as wide as their sources: programme totals, phase costs and
  partner shares sit side by side. Use `COST_GROSS_NET`, `COST_SCOPE` and
  `COST_INCLUDES_LNG_PLANT` before comparing them.
