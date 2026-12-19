# UNIT_RATES: schema and status

**Dataset:** `data/modules/cost/curated/unit_rates.csv`
**Loader:** `worldenergydata.cost.unit_rates` (validates on every read)
**Issue:** [#1922](https://github.com/vamseeachanta/worldenergydata/issues/1922), parent [#1038](https://github.com/vamseeachanta/worldenergydata/issues/1038)
**Tests:** `tests/unit/cost/test_unit_rates.py` (pins a sample of rows)

Unit rates for bottom-up offshore estimates: steel plate, line pipe, pipelay
and SURF installation per km, subsea hardware per unit, heavy-lift and pipelay
vessel day rates, and floater hull and topsides per tonne. Public sources only.

## The rules

1. **Stored as published.** `RATE_VALUE`, `RATE_LOW` and `RATE_HIGH` are in the
   currency (`CURRENCY`) and money year (`MONEY_YEAR`) of the source. Nothing in
   these columns is escalated or converted.
2. **Conversion is a separate, visible column set.** `CONVERTED_*` hold the same
   figure in another money year, with the index (`CONVERSION_INDEX`), its source
   URL (`CONVERSION_INDEX_SOURCE`) and the factor (`CONVERSION_FACTOR`) used.
   The loader recomputes the factor from the held index rows and rejects a row
   whose factor or converted value does not match. No FX rate is applied, and
   the index must be in the row's own currency (the `CURRENCY` of the index
   rows in `cost_component_timeseries.csv`): US CPI cannot escalate a GBP or
   EUR rate. With only US indices held, a non-USD row has blank `CONVERTED_*`
   columns.
3. **Ranges, not invented points.** `VALUE_KIND` says what the source gives:

   | `VALUE_KIND` | Filled columns | Typical source |
   |---|---|---|
   | `point` | `RATE_VALUE` | "The contract is worth 1.9 billion USD" |
   | `range` | `RATE_LOW`, `RATE_HIGH` | contractor band words ("large" = USD 500-1,000 million) |
   | `lower_bound` | `RATE_LOW` | "over $750 million", Subsea7 "major" (USD 750 million+) |
   | `upper_bound` | `RATE_HIGH` | a value combined with other projects |

   A band word or an "over" figure is never collapsed to its midpoint.
4. **Every valued row has a locator.** `SOURCE_URL` (https), `PAGE_REFERENCE`
   (page, table or "press release body") and `ACCESSED_DATE`.
5. **`SCOPE` says what the rate covers.** A lump-sum EPCI award divided by its
   line length is not a pipelay rate: it carries engineering, procurement, risers
   and umbilicals too. See the vocabulary below.
6. **A figure not yet read is a `todo` row.** It names the candidate source and
   carries no value.

## Columns

| Column | Meaning |
|---|---|
| `RATE_ID` | Unique key, lower-case with hyphens |
| `CATEGORY` | `steel_plate`, `line_pipe`, `installation`, `subsea_hardware`, `vessel_day_rate`, `floater` |
| `ITEM` | What one unit is, as specific as the source allows |
| `UNIT` | `per_tonne`, `mm_per_km`, `mm_each`, `per_day`, `per_short_ton` |
| `CURRENCY` | ISO 4217 code of the source |
| `MONEY_YEAR` | Money year of the published figure (the award or report year for nominal figures) |
| `YEAR` | Year the figure refers to |
| `VALUE_KIND` | `point`, `range`, `lower_bound`, `upper_bound` (blank on `todo`) |
| `RATE_VALUE`, `RATE_LOW`, `RATE_HIGH` | The rate as published or as derived from published figures |
| `SCOPE` | See vocabulary |
| `SCOPE_NOTE` | Free text: what is inside the number |
| `REGION`, `COUNTRY` | Where the work is; `COUNTRY` is ISO 3166 alpha-2 or `XX` for global |
| `SOURCE_CONTEXT` | Project or market the figure comes from. Deliberately not named `PROJECT`, so this file stays out of the project register and its crosswalk |
| `PROVENANCE` | `reported`, `derived`, `todo` |
| `DERIVATION` | Formula with inputs, required for `derived` |
| `EVIDENCE` | `read_at_source`, or the curated repo file whose cited row supplied the inputs (for example `contract_awards.csv`) |
| `SOURCE_TITLE`, `SOURCE_URL`, `PAGE_REFERENCE`, `QUOTED_TEXT`, `ACCESSED_DATE` | Locator. `QUOTED_TEXT` is required for `read_at_source` |
| `CONVERTED_VALUE`, `CONVERTED_LOW`, `CONVERTED_HIGH` | Same figures escalated by `CONVERSION_FACTOR` |
| `CONVERTED_CURRENCY`, `CONVERTED_MONEY_YEAR` | Target of the conversion |
| `CONVERSION_INDEX` | Component name of the index in `cost_component_timeseries.csv` (for example `index_cpi`) |
| `CONVERSION_INDEX_SOURCE` | Source URL of that index |
| `CONVERSION_FACTOR` | index(target year) / index(money year), 4 decimals |
| `CONFIDENCE` | `high`, `medium`, `low` |
| `NOTES` | Caveats |

### `SCOPE` vocabulary

| Value | Covers |
|---|---|
| `supply_only` | Material or equipment ex works; no installation |
| `install_only` | Transport and installation of client-supplied items |
| `epci_line` | Lump-sum EPCI of lines (flowlines, risers, umbilicals, structures), divided by stated line length |
| `epci_spsurf` | One contract covering subsea production systems and SURF, divided by the stated count or length |
| `sps_package` | Trees with manifolds and controls, divided by tree count |
| `fabrication` | Hull or topsides construction, divided by stated weight |
| `vessel_charter` | Vessel day rate |
| `unstated` | The source does not say whether installation is included |

## Evidence

`read_at_source` means the figure was read at `SOURCE_URL` on `ACCESSED_DATE`
and `QUOTED_TEXT` holds the words. A repo file name in `EVIDENCE` means the
inputs come from a row in that curated file, which already cites the same
`SOURCE_URL`; the loader checks that the URL is present there. The first seed
of this file (December 2026) was built in a session whose network did not
reach public source hosts, so every valued row has repo-file evidence and every
steel and line-pipe row is still `todo`. Source titles copied from those files
have em and en dashes replaced by a colon or hyphen, because the repo's CSVs
forbid them; no other text was changed.

## Conversion

The seed escalates USD nominal figures to 2024 USD with US CPI-U
(`index_cpi`, FRED `CPIAUCSL`, calendar-year means held in
`cost_component_timeseries.csv`). 2024 is the latest full year held: the 2025
and 2026 means are partial. CPI is a general price index, not a construction
index. It is used because it is the only full-span index held; swap in a PPI
by naming its component in `CONVERSION_INDEX`.

## Status (seed)

| Category | Valued rows | `todo` rows | Notes |
|---|---|---|---|
| `installation` | 11 | 0 | SURF EPCI awards with stated line length |
| `subsea_hardware` | 6 | 3 | Tree packages with stated counts; umbilical and manifold rates still todo |
| `floater` | 3 | 0 | Hull and topsides EPC awards with stated weight |
| `steel_plate` | 0 | 3 | USGS, BLS and company sources listed, not yet read |
| `line_pipe` | 0 | 4 | Tenaris, Vallourec, USITC and Commerce sources listed, not yet read |
| `vessel_day_rate` | 0 | 2 | Heavy-lift and pipelay rates appear only where a filing states one |

## Use

```python
from worldenergydata.cost import unit_rates as ur

rows = ur.load_rates()
km = ur.select(rows, category="installation", unit="mm_per_km", currency="USD", scope="epci_line")
```

`select` requires category, unit, currency and scope, so a caller cannot mix a
per-km EPCI rate with a supply-only price by leaving a filter out.

```bash
python -m worldenergydata.cost.unit_rates   # validate and summarise
```
