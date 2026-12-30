# Sanctioned-project cost register, 2016-2026

Issue: [#1897](https://github.com/vamseeachanta/worldenergydata/issues/1897).

This register lists offshore field developments sanctioned from 2016 to 2026,
one staging file per region tranche. Each row gives the cost as announced and
the physical quantities that drive cost. The generated world projects table
([WORLD_PROJECTS.md](WORLD_PROJECTS.md)) merges the tranches with the curated
`sanctioned_projects.csv`, which itself is left unchanged.

| Tranche key | File | Rows | Rows with CAPEX |
|---|---|---:|---:|
| `americas` | `data/modules/cost/staging/americas-2016-2026.csv` | 33 | 8 |
| `asia-pacific-caspian` | `data/modules/cost/staging/asia-pacific-caspian-2016-2026.csv` | 43 | 27 |
| `europe` | `data/modules/cost/staging/europe-2016-2026.csv` | 66 | 55 |
| `africa-middle-east` | `data/modules/cost/staging/africa-middle-east-2016-2026.csv` | 41 | 11 |

Table 1. Row counts are pinned in `tests/unit/cost/test_sanctioned_register.py`.
A change to a tranche must update that test in the same commit.

## Loading

```python
from worldenergydata.cost.sanctioned_register import load_register, summarize, largest

rows = load_register(".")                     # all four tranches
summarize(rows)                               # rows, with_capex, with_fid_year, second_source
largest(rows, "africa-middle-east", 10)       # the ten largest USD-stated figures
```

`python -m worldenergydata.cost.sanctioned_register [ROOT]` prints the summary.
The loader raises `RegisterError` and lists every broken rule in a file. It
does not stop at the first one.

## The rules

1. **Blank means not public.** For CAPEX, years and quantities, an empty cell
   or the text `not public` reads as `None`. The loader requires finite numbers
   for these fields. Zero CAPEX and zero quantities stay zero. Nothing in these
   files is estimated, converted, grossed up from an equity share or derived
   from another quantity.
2. **A figure needs a source.** A row with CAPEX must have `QUOTED_TEXT`,
   `CAPEX_STATEMENT_YEAR`, `CAPEX_SCOPE` and `CAPEX_BASIS`. `CAPEX_LOCAL` needs
   `CURRENCY`.
3. Every row needs a `SOURCE_URL` starting with `http://` or `https://` and
   containing a hostname. The URL must have no whitespace or credentials.
   `ACCESSED_DATE` must be a real calendar date in `YYYY-MM-DD` form.
   `PAGE_REFERENCE` is required and gives a printed page, a section, or
   `see quoted_text` when the quote finds the place.
4. `FID_YEAR` is in 2016-2026 or blank. A contract-award year or a
   development-licence year is not an FID year. Those dates go in `NOTES`.
5. `CONFIDENCE` is `high`, `medium` or `low`.
6. `PROJECT` is unique across all four tranches. The test also checks this.
7. Columns outside the list below are rejected. This catches an unsourced
   `ESTIMATED_*` column before it enters the data.

## Columns

| Column | Meaning |
|---|---|
| `PROJECT` | Project or phase name. This is the key across all tranches. |
| `OPERATOR`, `PARTNERS` | Operator, and partners with shares where the source gives them. |
| `REGION`, `COUNTRY` | Basin or sub-region, and country. |
| `FID_YEAR`, `FIRST_OIL_YEAR` | The sanction year, and the actual first production year. A guided year is left blank and noted. |
| `CAPEX_LOCAL`, `CURRENCY` | CAPEX as announced, in millions of the stated currency. |
| `CAPEX_STATEMENT_YEAR` | The money year of the figure. The loader exposes it as `money_year`. |
| `SANCTIONED_CAPEX_USD_MM` | Filled only when the source states USD. It is never an FX conversion made here. |
| `ACTUAL_COST_USD_MM` | Outturn or revised cost, where stated. |
| `CAPEX_SCOPE`, `CAPEX_BASIS` | Gross or net, the phase, and what the figure covers, in the source's terms. |
| `SCOPE_IS_OFFSHORE_ONLY` | `False` when the figure includes onshore plant, such as an LNG train or a gas plant. Back-allocation skips these rows. |
| `DEVELOPMENT_TYPE`, `HOST_TYPE` | For example `subsea_tieback`, `new_host_fixed`, FPSO or FLNG. |
| `WATER_DEPTH_M` | Water depth in metres. A range is left blank, with the range in `NOTES`. |
| `WELL_COUNT`, `PRODUCER_WELLS`, `INJECTOR_WELLS` | Wells in the sanctioned scope. |
| `SUBSEA_TREES`, `MANIFOLDS` | Equipment counts. A tree count is never inferred from a well count. |
| `SURF_KM`, `UMBILICAL_KM`, `TIEBACK_KM` | Flowline, umbilical and tieback lengths in km. Export pipelines are noted separately. |
| `RISER_COUNT`, `RISER_TYPE` | Riser count, and type (SCR, SLWR, flexible or hybrid). |
| `TOPSIDES_WEIGHT_T` | Topsides dry weight in tonnes. The column is optional: only the Africa and Middle East file carries it, and no value is public there yet. |
| `PEAK_PRODUCTION_BOEPD`, `RECOVERABLE_RESOURCE_MMBOE` | As stated. Nameplate capacity is not peak production. |
| `USD_PER_BOE` | Only when both inputs are stated in USD. |
| `SOURCE_TITLE`, `SOURCE_URL`, `PAGE_REFERENCE`, `QUOTED_TEXT`, `ACCESSED_DATE` | The source, the place in it, and the verbatim figure text. |
| `SOURCE_PRIORITY` | `press_release`, `regulator_document`, `sec_filing`, `trade_press`, and so on. |
| `NOTES` | Field-level sources (`FIELD=url`), scope caveats and second-source checks. |

Table 2. `CAPEX_LOCAL` and `CURRENCY` are missing from the Americas file.
In every tranche, a missing, blank or `not public` local amount makes the
loader use any stated USD amount as `capex_announced` with currency `USD`,
even when the local currency column is populated.

## Second-source checks

The issue asks for a second-source check on the ten largest projects in each
tranche. A row counts as checked only when `NOTES` record a URL in the form
`second_source=https://...`. A note such as `SECOND_SOURCE=none found` does not
count. `largest()` ranks USD-stated figures only, so NOK-, GBP-, AUD- or
EUR-stated rows are not ranked against them. No conversion is made.

| Tranche | Largest USD rows | With a second-source URL |
|---|---:|---:|
| americas | 8 | 5 |
| asia-pacific-caspian | 10 | 10 |
| europe | 10 | 10 |
| africa-middle-east | 10 | 9 |

Table 3. Status on 24 December 2026. Still open: Mero initial development,
Shenandoah South and Buckskin Phase 1A (americas) and the Tamar drilling phase
(africa-middle-east). No independent source matching their cost was found.

## Africa and Middle East tranche

The rows come from the earlier research branch for this tranche (closed PR
#1906). Seven rows are left out because the Europe tranche already holds
the same projects:

- Karish North
- Tamar Optimization Phase 1 (Europe row: Tamar Expansion Phase 1)
- Katlan Phase 1
- Leviathan Expansion Stage One
- NEA/NI
- Zohr Phase 1
- Structures A&E

On Zohr, the closed branch had an operator-attributed figure of about
USD 4 billion for the first phase, from a Reuters article of 19 April 2016. The
Europe row leaves CAPEX blank because it judged its source to be trade press.
That conflict is left for the merge into the curated table.

Of the 11 rows with CAPEX, Baleine Phase 3 updates an existing curated row, so
**10 rows are new sanctioned phases with CAPEX**. The issue asks for 25. The
larger 2016-2026 Africa and Middle East projects are already in the curated
table with sourced CAPEX: Coral South FLNG, Leviathan Phase 1, Karish & Tanin,
Zinia Phase 2, Mozambique LNG, Sangomar Phase 1, North Field East, the Baleine
programme, Kaminho and Coral North FLNG. Five East Mediterranean phases with
CAPEX sit in the Europe tranche. Together that is 25 sanctioned Africa and
Middle East phases with sourced CAPEX across the three tables, but not 25 in
this file.

Projects still to source for this tranche are listed with no values, because
none could be read from a fetched page in this run: Agogo Integrated West Hub,
Greater Tortue Ahmeyim Phase 1, Congo LNG phases 1 and 2, Baleine Phases 1
and 2, Hail and Ghasha, and Bonga North. Bonga North's cost was not announced
at FID.
