# Field operating costs (OPEX)

[Observations](field_opex_observations.csv) · Loader:
`worldenergydata.cost.field_opex` · Issue
[#1923](https://github.com/vamseeachanta/worldenergydata/issues/1923)

Operating costs of fields, hubs, platforms and wells as published in company
annual reports, 10-K and 20-F filings, regulator data and government studies.
Each figure keeps the currency and money year of its source. No exchange
rate or escalation is applied, and nothing is estimated.

## Status

The table holds **no values yet**. It holds 8 `todo` rows that name
candidate sources: five NSTA UKCS unit-operating-cost publications (2019,
2020, 2021, 2023, 2024) and one Kosmos Energy 2018 annual report page with
regional figures. They have not been read. The session that built this table
could not reach `www.sec.gov`, `www.nstauthority.co.uk` or
`editor.nstauthority.co.uk`, so it could not check any number against its page.
The acceptance target of at least 40 field-year rows across three regions is
still open.

To fill a row, open the source, copy the figure and its sentence into the
row, set `PROVENANCE` to `reported` or `derived`, and run the check below.

```sh
uv run python -m worldenergydata.cost.field_opex
uv run pytest tests/unit/cost/test_field_opex.py
```

## Columns

| Column | Rule |
|---|---|
| `OBSERVATION_ID` | Unique, stable slug. |
| `FIELD` | Field, hub, platform or reporting unit as the source names it. Required. |
| `OPERATOR` | Operator or reporting company, if named. |
| `REGION`, `COUNTRY` | Required. Country is ISO 3166-1 alpha-2. |
| `HOST_TYPE` | For example FPSO, TLP, spar, fixed, subsea tie-back. Optional. |
| `WATER_DEPTH_M` | Optional, metres, not negative. |
| `YEAR` | The year the cost was incurred (fiscal year if the source reports one; say so in `NOTES`). |
| `OPEX_VALUE` | The figure as written in the source, without thousands separators. |
| `OPEX_LOW`, `OPEX_HIGH` | A range given by the source. Both or neither. `OPEX_VALUE` may be blank when only a range is given and must lie inside it otherwise. |
| `UNIT` | `per_boe`, `mm_per_year`, `per_well_per_year` or `per_day`. Currency is separate. |
| `CURRENCY` | ISO 4217, as published (USD, GBP, NOK, ...). |
| `MONEY_YEAR` | Money year of the figure. A `nominal` figure is in the money of its own `YEAR`. |
| `PRICE_BASIS` | `nominal` or `real`. |
| `ASSET_SCOPE` | What the figure covers physically: `field`, `platform`, `hub`, `well`, `company_segment`, `country` or `basin`. |
| `COST_SCOPE` | What it covers financially: `lifting`, `production`, `incl_transport`, `incl_lease` or `total_opex`. Mandatory for valued rows, because lifting and production cost differ. A `todo` row may leave it blank. |
| `PRODUCTION_BOEPD` | Production the cost relates to, if the source gives it. |
| `PROVENANCE` | `reported`, `derived` or `todo`. |
| `DERIVATION` | For `derived` rows, the formula with every input and its locator. Blank otherwise. |
| `SOURCE_TITLE`, `SOURCE_URL` | Required; https only. |
| `PAGE_REFERENCE` | Page, table, figure or note. Required for valued rows. |
| `QUOTED_TEXT` | The sentence or table cells read. For `reported` rows it must contain each stored number exactly as written (commas ignored). |
| `ACCESSED_DATE` | Full ISO date the source was read; not in the future. |
| `CONFIDENCE` | `high`, `medium` or `low` (the disclosure-ingest vocabulary). |
| `NOTES` | Caveats: part years, equity accounting, definitions. |

The loader rejects a row that breaks any rule above, a duplicate ID, the same
asset, year, scopes and locator twice, a header that differs from the schema,
en or em dashes, and surrounding whitespace. `select()` returns only valued
rows and requires one unit, currency, cost scope and price basis, so
incompatible figures cannot be mixed by omission.

## Cost scope definitions

- `lifting`: cost to operate and maintain wells and facilities, excluding
  transport, tariffs, royalties and production taxes.
- `production`: production (lifting) costs as defined in SEC Regulation S-X
  Rule 4-10(a)(20) and FASB ASC 932; may include production taxes. Record
  what the source includes in `NOTES`.
- `incl_transport`: production cost including transport and tariffs.
- `incl_lease`: including a lease and operate charge, for example a leased FPSO.
- `total_opex`: the source's total operating cost without a narrower definition.

## Related series already held

The only OPEX index the repository holds is IHS `index_uoci` in
[`cost_component_timeseries.csv`](cost_component_timeseries.csv): 11 index
anchors for 2009 to 2013 and 2019 to 2020, with a hard gap for 2014 to 2018
recorded in [`COST_COMPONENT_TIMESERIES.md`](COST_COMPONENT_TIMESERIES.md).
It is an index, not a cost, and is not copied here.

## Not in this slice

- The monthly SODIR/NSTA refresh. The Norwegian Offshore Directorate field
  schema held here carries yearly investments but no operating cost, and NSTA
  field-level operating cost has not been confirmed as published in a
  machine-readable form with suitable reuse terms (see the issue stop note).
- Replacing the uncited FieldEcon, cash-flow and NPV defaults. That needs values first.

## Terms of use

Not yet checked for the candidate sources. Before a value is added, record
the source's reuse terms here as `ABEX.md` does. The NSTA User Agreement
recorded in `ABEX.md` requires the attribution "Contains information provided
by the North Sea Transition Authority and/or other third parties." and
specifies non-commercial exploitation.
