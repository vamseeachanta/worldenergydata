# Scope cross-check against held industry ranges

Issue [#1900](https://github.com/vamseeachanta/worldenergydata/issues/1900).
Module: `worldenergydata.cost.scope_crosscheck`. CLI: `worldenergydata cost-crosscheck`.
HTTP: `POST /api/cost-crosscheck`. Tests: `tests/unit/cost/test_scope_crosscheck.py`.

The cross-check takes a scope (wells, trees, manifolds, SURF km, umbilical km,
risers, tieback km, host tonnes) and, if you have them, quoted costs. For each
element it returns the span of published figures the repository holds, the rows
that make up that span, and where the quote falls within it. If the repository
does not hold enough figures for an element, the element returns
`"status": "no reference range"` and gives the reason. It does not estimate one.

The tool has no cost model of its own. It reads three datasets that are already
on main:

| Dataset | File | Used for |
|---|---|---|
| Unit rates (#1922) | `data/modules/cost/curated/unit_rates.csv` | Element unit costs: SURF EPCI per km, SPS per tree, manifold, umbilical per km, riser, host per tonne |
| Sanctioned-project register (#1897) | `data/modules/cost/staging/*-2016-2026.csv` | Project CAPEX per well, and the quantity ranges (wells, trees, manifolds, SURF km, umbilical km, risers, tieback km) |
| Field OPEX (#1923) | `data/modules/cost/curated/field_opex_observations.csv` | OPEX per boe |

The BSEE investigation-report index (#1931) is a safety dataset, not a cost
dataset, so the cross-check does not use it. The project-level benchmark check
[`cost-check`](SCOPE_CHECK.md) is a separate tool. It reads
`reports/cost/unit_cost_benchmarks.csv`, and its output is not mixed into this one.

## Use

```python
from worldenergydata.cost.scope_crosscheck import cross_check

result = cross_check(scope)            # reads the datasets under the current directory
result = cross_check(scope, root=repo)  # or under a named repository root
```

```sh
worldenergydata cost-crosscheck examples/cost_crosscheck_invented_scope.json --root .
python -m worldenergydata.cost.scope_check_http --root . --port 8080
curl -H 'Content-Type: application/json' \
  --data-binary @examples/cost_crosscheck_invented_scope.json \
  http://127.0.0.1:8080/api/cost-crosscheck
```

`examples/cost_crosscheck_invented_scope.json` is an **invented** four-well
subsea tieback. It is a demonstration, not a bid. The CLI prints JSON. On
invalid input it prints `{"error": ...}` and exits with code 1. The HTTP
endpoint returns 400 for invalid input and 415 for a body that is not JSON. If a
dataset cannot be read, that is not an error: the dataset is marked
`unavailable` under `datasets`, and each element that needs it returns
`no reference range`.

## Input

Schema: [scope_crosscheck_input.schema.json](scope_crosscheck_input.schema.json).

| Key | Meaning |
|---|---|
| `development_type` | The register's `DEVELOPMENT_TYPE` label, for example `subsea_tieback`. This is the only key that register rows are matched on. |
| `region`, `host_type`, `water_depth_m`, `fid_year`, `award_year`, `name`, `invented` | Copied into the output. These are not matching keys. |
| `quantities` | `wells`, `trees`, `manifolds` and `risers` are whole numbers. `surf_km`, `umbilical_km`, `tieback_km` and `host_tonnes` are numbers. |
| `quotes.<element>` | `{value, currency, money_year}`. CAPEX quotes are in millions of the currency. A quote needs the matching quantity: `project_capex` needs `wells`. |
| `quotes.opex_per_boe` | `{value, currency, money_year, cost_scope}`. The value is per boe. `cost_scope` is one of the OPEX table's scopes (`lifting`, `production`, ...). |

## Element rules

| Element | Rows used |
|---|---|
| `surf_km` | Unit rates `installation`, `mm_per_km`, `epci_line`, USD |
| `trees` | Unit rates `subsea_hardware`, `mm_each`, `sps_package`, item "subsea tree", USD |
| `manifolds` | Unit rates `subsea_hardware`, `mm_each`, `supply_only`, item "manifold", USD |
| `umbilical_km` | Unit rates `subsea_hardware`, `mm_per_km`, `supply_only`, item "umbilical", USD |
| `risers` | Unit rates `subsea_hardware`, `mm_each`, `unstated`, item "riser", USD |
| `host_tonnes` | Unit rates `floater`, `per_tonne`, `fabrication`, USD |
| `project_capex` | Register rows with the same `development_type` that have `SANCTIONED_CAPEX_USD_MM`, `CAPEX_STATEMENT_YEAR`, a `WELL_COUNT`, "gross" in `CAPEX_SCOPE`, and none of the excluded terms in `CAPEX_SCOPE` or `CAPEX_BASIS` (excluded, unqualified, net, gross/net, range, floor, lower or upper bound, no sanction, dated cost observation) |
| `opex_per_boe` | OPEX rows `per_boe`, same currency and `cost_scope`, `nominal` |

A range needs valued rows from at least **two independent sources**. For unit
rates and OPEX, a source is a distinct `SOURCE_URL`. For the register, it is a
distinct project. With fewer, the element returns `no reference range`, and
`candidate_rows` lists the valued rows it did find. `pending_sources` lists the
`todo` rows (sources that have been named but not yet read) that would fill
the gap once someone reads them.

Ranges overlap, so the tool **never sums** them. A SURF EPCI rate per km
already includes the risers and umbilicals in the same award, and a tree rate
includes the manifolds and controls.

## Range, percentiles and quote position

Each source row keeps its published figure and `VALUE_KIND`. The tool never
reduces a range or a one-sided bound to its midpoint. `range.low` is the
smallest published value or lower bound, and `range.high` is the largest
published value or upper bound. `open_ended_rows` counts the rows that are
bounded on one side only. P10, P50 and P90 are computed only when at least five
rows give a single (point) value, using inclusive linear interpolation. With
fewer than five, they are `null` and `percentile_basis` says why.

`scaled_range` is the per-unit span multiplied by the scope quantity, in USD MM
2026. Per-tonne rates are in USD and are divided by 10^6 when scaled.

`quote.position` gives:

* `unit_value`: the quote in USD 2026 divided by the quantity;
* `span_position`: `below span`, `within span` or `above span`;
* `row_positions`: how many source rows the quote is below, inside or above.
  A lower-bound row counts the quote as inside unless the quote is under the
  bound.
* `percentile_position`: the P10/P50/P90 bucket, when percentiles exist.

A quote in a currency other than USD is not compared (`not_compared`), because
no exchange rate is applied.

## Escalation basis

The tool restates each unit-rate and register row, and each CAPEX quote, from
its own money year to USD 2026 with
`CostEscalator.factor(year, 2026, public_only=True)`. That call reads the
50:50 BLS machinery and drilling PPI blend in
`data/modules/cost/curated/cost_component_timeseries.csv` (see
[ESCALATION.md](ESCALATION.md)). Every row records `escalation.factor` and
`escalation.index_used`. This is a different basis from the CPI-to-2024 figures
in the `CONVERTED_*` columns of `unit_rates.csv`, which this tool does not use.
OPEX rows are **not** restated, because no operating-cost index is held. An
OPEX range lists its `money_years`, and a quote in a different year is flagged
with a caveat.

## Status on main (December 2026)

These are the results for the invented demo scope against main:

| Element | Status |
|---|---|
| `surf_km` | Range from 10 SURF EPCI awards (3 point, 3 range, 3 lower bound, 1 upper bound) |
| `trees` | Range from 5 SPS awards |
| `host_tonnes` | Not in the demo scope, so no element is returned; a `host_tonnes`-only scope gives a range from 3 floater EPC awards on 2 source pages, low confidence (see Output) |
| `project_capex` (subsea tieback) | Range from 13 register projects; P10/P50/P90 given |
| `manifolds`, `umbilical_km` | No reference range; `sub-manifold-awards` and `sub-umbilical-awards` are `todo` |
| `risers` | No reference range; one source only |
| `opex_per_boe` | No reference range; all 8 OPEX rows are `todo` |

## Output

Top-level keys: `schema_version`, `scope`, `money_basis`, `elements`,
`quantity_checks`, `summary`, `datasets` and `limitations`. Each element has:
`element`, `dataset`, `status`, `reason` (when there is no range), `selection`,
`basis`, `rate_unit`, `range`, `scaled_range`, `source_rows`, `quote`,
`pending_sources` and `candidate_rows`. Each source row has its id, published
figure, restated figure, escalation step, `source_url`, `page_reference`,
`confidence` and notes. `datasets` gives each file's SHA-256 digest, with the
path shown relative to `data/`.

## MCP tool (`cost_scope_crosscheck`, #2377)

Module: `worldenergydata.cost.scope_crosscheck_mcp`. Tests:
`tests/unit/cost/test_scope_crosscheck_mcp.py`. Parity fixture:
`tests/fixtures/mcp/cost_scope_crosscheck.json` (`tool`, `input`,
`expected_output`, generated from the real function).

```python
from worldenergydata.cost.scope_crosscheck_mcp import MCP_INPUT_SCHEMA, mcp_tool

result = mcp_tool(scope)              # JSON object in, JSON object out
result = mcp_tool(scope, root=repo)   # reference data under a named root
```

`mcp_tool` checks the payload against `MCP_INPUT_SCHEMA` and then calls
`cross_check`. Its output holds the same keys as the CLI, plus `tool`,
`tool_version`, `function` (name and `schema_version`) and `source`. Keys are
sorted, and the output records no call time, so two calls on the same data return
the same JSON.

Inputs and units (every schema description names its unit):

| Field | Unit | Allowed range |
|---|---|---|
| `name`, `region`, `host_type`, `development_type` | text | nonempty |
| `water_depth_m` | m | 0 to 11,000 |
| `fid_year`, `award_year` | year | 1900 to 2200 |
| `quantities.wells`, `trees`, `manifolds`, `risers` | count (whole number) | 0 to 500, 500, 100, 200 |
| `quantities.surf_km`, `umbilical_km`, `tieback_km` | km | 0 to 1,000 |
| `quantities.host_tonnes` | t | 0 to 1,000,000 |
| `quotes.<element>.value` | USD million (millions of the quote currency) | 0 to 100,000 |
| `quotes.opex_per_boe.value` | USD/boe (quote currency per boe) | 0 to 1,000 |
| `quotes.*.money_year` | year | 1998 to 2026, the span of the held BLS PPI series |

The quantity and quote upper limits are plausibility limits that catch unit
slips. They are not taken from data, and they sit well above the largest values
in the register. Input outside a range, of the wrong type, or with an unknown key
is **refused**: `ScopeInputError` (a `ValueError`) is raised. Its `field`
attribute and the start of its message give the field path, for example
`quantities.wells`. Values are never clipped.

Escalation uses the public BLS PPI path only (`public_only=True`). After each
call the wrapper checks every `index_used` path and raises `RuntimeError` if any
series other than `index_ppi_machinery` or `index_ppi_drilling` appears. The
UCCI index is not redistributable and is never used.

`source.tables` lists, for each table read (`unit_rates`, `sanctioned_register`,
`field_opex`, `cost_indices`), the file paths with SHA-256 and repository address,
the source addresses (`SOURCE_URL`) of the rows the result cites, and their
retrieval dates from `ACCESSED_DATE`. Where a cited row has no recorded date,
`rows_without_retrieval_date` counts it and `retrieval_date_note` says so; no date
is supplied for it. On main, every `field_opex` row is a `todo` candidate with
no date. Index retrieval dates come from
`data/modules/cost/curated/reference_series.manifest.json`.

Licence: the rows are facts with citation from public company and regulator
disclosures, and no third-party table is copied. The reuse terms of the cited
sources are not recorded for these tables, so `licence` is `null` and
`licence_note` says why. The repository's MIT licence covers code only (see
`data/modules/cost/curated/ABEX.md`, "Terms of use").

On main, a `host_tonnes`-only scope returns a range: 3 floater rows from 2
source pages, low confidence. When fewer than two sources hold valued rows, it
returns `no reference range` with the reason. The tests check that case on a
copy of the data that keeps one source page.

Snapshot for an offline server (no network):

```sh
uv run python scripts/cost/build_cost_crosscheck_snapshot.py OUT_DIR \
  [--fixture tests/fixtures/mcp/cost_scope_crosscheck.json]
```

The snapshot script writes the unit-rate, OPEX and four register CSVs unchanged.
It writes `cost_component_timeseries.public_ppi.csv`, which holds only the two
BLS PPI series, and `snapshot.json`, which gives each file's SHA-256, row count,
source addresses, retrieval dates and licence note. `--fixture` regenerates the
parity fixture. Regenerate it whenever a reference table changes.
