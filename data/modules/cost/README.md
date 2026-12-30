# `cost` data module

**Issue:** [#844](https://github.com/vamseeachanta/worldenergydata/issues/844) — living cost-basis time-series for field-development economics.

The cost components used in offshore field economics, traced **through time**, with
a source citation on every figure. Built to supersede the single-point cost deck in
`docs/modules/bsee/analysis/production/FDAS_V30/lease_assumptions.xlsx`, which is a
frozen assumption set rather than a sourced, time-varying basis.

## Datasets

| File | What it is |
|---|---|
| [`promised_delivered.csv`](promised_delivered.csv) | Public field approvals and production through September 2026. See [host medians, exclusions and checks](../../../docs/modules/cost/PROMISED_DELIVERED.md). |
| [`curated/abex_observations.csv`](curated/abex_observations.csv) | Deepwater BSEE lease estimates, UKCS benchmarks and field observations. See [sources and monthly refresh](curated/ABEX.md) and the [estimator comparison](../../../reports/cost/abex_comparison.md). |
| [`curated/field_opex_observations.csv`](curated/field_opex_observations.csv) | Field, hub and basin operating costs from public disclosures, with source page, quote, currency, money year, asset and cost scope, and reported or derived (with derivation). Re-validated on read by `worldenergydata.cost.field_opex`. Holds candidate-source TODO rows only so far. See [schema and status](curated/FIELD_OPEX.md). |
| [`curated/unit_rates.csv`](curated/unit_rates.csv) | Unit rates for line pipe, steel, installation per km, subsea hardware per unit and floaters per tonne, stored as published with a separate CPI-escalated column set (index, source and factor named). Ranges stay ranges. Re-validated on read by `worldenergydata.cost.unit_rates`. See [schema and status](curated/UNIT_RATES.md). |
| `curated/cost_component_timeseries.csv` | `year × cost-component × band` — rig and vessel day rates, SURF lump-sum awards, and the CPI/PPI/oil reference series. One row per (year, component, source). |
| `curated/sanctioned_projects.csv` | Deepwater projects with disclosed FID CAPEX and scope — the **top-down anchor** the bottom-up component series is cross-checked against. |
| `curated/COST_COMPONENT_TIMESERIES.md` | Provenance doc for the component series. |
| `curated/SANCTIONED_PROJECTS.md` | Provenance doc for the project table. |
| `staging/<region>-2016-2026.csv` | Sanctioned-project cost register 2016-2026 in four region tranches (Americas, Asia-Pacific/Caspian, Europe, Africa/Middle East), with cost-driving quantities. Loaded and checked by `worldenergydata.cost.sanctioned_register`; see the [schema](../../../docs/modules/cost/SANCTIONED_REGISTER_2016_2026.md). |
| `curated/sanctioned_project_cost_years.csv` | Reviewed statement/historical cost-year decisions with verbatim held evidence. |
| `curated/sanctioned_projects_2026.csv` | **Derived view**, not a disclosure input: original nominal fields plus 2026 USD, index path, factor, trace and input digests; separate sanctioned and actual/revised rows. |
| `world/world_projects.csv` | **Generated** world projects table (#2954): project, phase and programme records from `sanctioned_projects.csv` and the four staging lists, with a permanent `PROJECT_ID`, the cost as published and a USD value at the published yearly rate. Rebuild with `python -m worldenergydata.cost.world_projects`; never edit by hand. See [method and coverage](../../../docs/modules/cost/WORLD_PROJECTS.md). |
| `world/world_project_joins.csv` | **Generated**: each duplicate joined into one project and each near match kept apart, with the reason, both costs and conflicting values. |
| `world/world_project_ids.csv` | **Generated**, append-only: source row (`table:project`) to `PROJECT_ID`. An id is never reused. |
| `curated/fx_annual_rates.csv` | Federal Reserve G.5A annual average exchange rates, 2016-2025, for AUD, EUR, GBP, INR and NOK, in the publisher's quote direction; read by `world_projects`. |
| `curated/project_field_crosswalk.csv` | Cost project locators linked to held field-development catalog IDs, or explicit unmatched reasons. |
| `curated/project_field_crosswalk.manifest.json` | Input set and LF-normalized SHA-256 provenance for the identity crosswalk. |
| [`curated/megaprojects_lng_export_terminals.csv`](curated/megaprojects_lng_export_terminals.csv) | Megaprojects reference class: 38 LNG export projects (FID 2005 or later) with announced and latest cost, cost per tpa and schedule slip; one cited source table. See [scope and gaps](curated/MEGAPROJECTS_LNG_EXPORT_TERMINALS.md). |
| [`curated/lng_trade_observations.csv`](curated/lng_trade_observations.csv) | LNG exports after the terminal: US and world volumes, destinations, prices, shipping, contract fees and operator O&M. One cited figure per row, sources in `lng_trade_sources.csv`; `python -m worldenergydata.cost.lng_trade OUT/` validates and exports `lng_trade.json`. |
| [`curated/megaprojects_data_center_campuses.csv`](curated/megaprojects_data_center_campuses.csv) | Megaprojects reference class: 104 large AI data center campuses in 21 countries and 4 programmes with stage (pre-FID to operating) and its evidence, capacity, announced capex, cost per MW, builder, power notes and approximate map coordinates; one cited source table. See [scope and gaps](curated/MEGAPROJECTS_DATA_CENTER_CAMPUSES.md). |
| [`curated/data_center_load_statements.csv`](curated/data_center_load_statements.csv) | Ten quoted IT, facility or compute megawatt statements that do not fit one row of the campus table (part of a site, another scope, or ended). |
| [`curated/ai_campus_economics_inputs.csv`](curated/ai_campus_economics_inputs.csv) | Cited inputs for the NPV and IRR of a representative 1 GW AI campus, with `ai_campus_economics_sources.csv`. See [basis and gaps](curated/AI_CAMPUS_ECONOMICS.md). |
| [`curated/ai_campus_operator_cases.csv`](curated/ai_campus_operator_cases.csv) | Derived: return of the same campus with the CoreWeave and Nebius prices and contract lengths, beside the base case. See [the cases](curated/AI_CAMPUS_ECONOMICS.md#the-return-with-other-operators-prices). |

The [project/field crosswalk guide](../../../docs/modules/cost/PROJECT_FIELD_CROSSWALK.md)
defines join keys, one-to-many links, evidence, limitations and refresh steps.
Validate it offline with `python scripts/cost/validate_project_field_crosswalk.py`.

## The one rule

> **A figure without a source is a TODO row, not a guess.**

This is enforced by the schema (`worldenergydata.cost.timeseries.schema.CostObservation`),
not by discipline. A `todo` row **cannot** carry a value; a `sourced` row **cannot**
lack a citation. The CSVs are re-validated on read, so they can safely be hand-edited
in a spreadsheet — a row with a number but no source will fail loudly on the next build
rather than quietly entering the deck.

## Columns you must not ignore

**`PROVENANCE`** — `sourced` / `fitted` / `allocated` / `assumed` / `todo`. Only
`sourced` rows were read off a citable page. Everything else is derived, and says so.

**`FIGURE_TYPE`** — the difference between a contractor's backlog-weighted
`fleet_average` and a market-clearing `single_fixture`. These diverge violently in a
downturn: Transocean's ultra-deepwater fleet average read **$484k in Q1-2016 while its
own new fixtures were signing at $170k**, because stacked rigs are excluded from the
average and legacy contracts persist for years. **Never average across figure types.**

**`CURRENCY`** — mostly USD, but the Seabrokers North Sea spot rates are **GBP** and are
stored unconverted (no source states an FX rate; inventing one would inject an unsourced
number). Filter on this column before aggregating.

**`PRICE_BASIS` / `BASIS_YEAR`** — `nominal` (money-of-the-day) vs `real` (deflated).
A `real` figure without a basis year is meaningless, so the schema forbids it.

## Refresh

This is a **living** dataset. See
[`docs/modules/cost/REFRESH_PROCEDURE.md`](../../../docs/modules/cost/REFRESH_PROCEDURE.md)
for sources, cadence and the re-run command.

```bash
uv run python -m worldenergydata.cost.timeseries.refresh            # monthly: re-pull the FRED reference rows only
uv run python -m worldenergydata.cost.timeseries.refresh --check    # offline: fail when the pull is older than 45 days
uv run python -m worldenergydata.cost.escalation --output data/modules/cost/curated/sanctioned_projects_2026.csv
uv run python scripts/cost/build_cost_basis_report.py    # rebuild the report
```

## Constant 2026 USD view

The method and held source limitations are documented in
[`ESCALATION.md`](../../../docs/modules/cost/ESCALATION.md). The 2026 indices are
partial-year means, so the derived view is provisional. Nominal CSVs remain
unchanged.

The derived row key is `(PROJECT, NOMINAL_COST_COLUMN)`. Select the sanctioned or
actual/revised cost column before joining or aggregating; a PROJECT-only join
duplicates costs. Existing source readers continue using their named inputs.

Regenerate from the repository root with installed namespace members:

```bash
python -m worldenergydata.cost.escalation --output data/modules/cost/curated/sanctioned_projects_2026.csv
```

## Report

`reports/cost/cost_basis_timeseries.html` — single-file, no external fetches, with the
trend charts, the inflation-normalization and back-allocation formula cards, and
colour-coded provenance.
