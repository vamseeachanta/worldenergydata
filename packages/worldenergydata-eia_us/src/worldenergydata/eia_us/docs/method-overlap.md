# EIA US method overlap and synthetic adapter boundary

The [local implementation map](implementation-map.json) covers all **53**
source-defined functions and methods in `eia_us` at
`7bc414e460b47aeea3ff8249312635b8fdb89822` (28 December 2026).
The separate production adapter generates synthetic rows. Its success gives
no evidence about the series client, loaders or live retrieval.

## Reconciliation for #1608

The original pack used `285d65c40896b17ccf44568e59f5b789d59c943e`.
The map introduced in #1642 used `f82ff2f186158d6f3fa4c457d4049f7ec08c1aeb`
and listed 50 package definitions, including 40 public names. Comparing
qualified names and paths against main finds three additions in
`production/_inputs.py` and no removals. Main already listed `parse_month`,
`parse_label` and `parse_quantity` but lacked their line ranges and file
digests. All 53 rows now have evidence at one revision. Of these, 43 have
names without a leading underscore. Constructors, private helpers and
properties count once each. Generated dataclass methods and local functions
inside methods are excluded.

The quarantine note in `f8d3e8ee` described 260 and 257 as method counts.
The corresponding test compared `row["line"]` with `node.lineno`.
The map put the outside method `ArpsDeclineCurve._rate_fn` at line **260**.
In the quarantine tree that definition started at **257**, three lines earlier.
It starts at **397** at the reviewed main revision. A method inventory of
257 or 260 is **not established** by either tree.

## Family inventory and counted search

Each family has a curated scope and case-sensitive signals. The table follows
the section 9 ranking by decreasing package rows, preserving map order on
ties. The first three families count. The other two received the same search.
Outside symbols describe related implementations, delegates and helpers.
They do not contribute to the ranking.

| Family | Package methods | Counted | Package hits | Repository files | Outside symbols |
| --- | ---: | --- | ---: | ---: | ---: |
| Normalisation and aggregation | 27 | Yes | 13 | 79 | 15 |
| Retrieval and cache | 13 | Yes | 8 | 18 | 4 |
| Decline fitting, forecasting and diagnostics | 7 | Yes | 8 | 39 | 14 |
| Fiscal arithmetic | 4 | No | 5 | 9 | 3 |
| Production crosschecks | 2 | No | 2 | 3 | 0 |

The generator runs each stored `search_signals[].pattern` with Python
`re.finditer` on all 14 package Python files. No pattern matched the package
suffix `eia_us` case-insensitively, so none was excluded. It groups lines by
enclosing method, class or module in `search.package_hits`. Of the 29 hits
in the counted families, 15 are registered methods, 11 are class references
or declarations and 3 are imports or documentation references. The latter
include a state loader docstring that names the series parser. No additional
unlisted calculation was found.

The repository search uses each family's `search.command` across tracked
Python including scripts, templates and tests. It records 148 family/file
matches across 139 files. Expanded signals include the shared decline rate
and the synthetic adapter. The previous map had 100 family/file matches,
including 46 unreviewed outside hits. The refreshed results distinguish test
consumers, package hits, callers, references and reviewed overlap files.
`symbols` identifies the enclosing definitions for outside matches.
`overlaps` pins 36 reviewed outside methods by family, source range and
file digest. These bounded searches cannot establish algorithmic uniqueness.

## What computes the result

- **Retrieval and cache.** `EIAApiClient.fetch_series` separates live and
  mock cache keys. It parses synthetic records inline and sends live requests
  through `_fetch_live`. The weekly feed client and bulk reader in `eia`
  have separate retrieval paths. The scheduler calls `EIAIngestionSync.run_all`.
- **Normalisation and aggregation.** Basin, Alaska and country loaders use
  shared input checks. The state loader validates its own units and sums
  monthly volumes. Alaska weights daily rates by calendar days before summing.
  Both preserve unknown totals. The country loader ranks maxima. DPR delegates
  loading to `BasinProductionLoader.load` and computes its own summaries.
  The outside loaders use different record layouts and aggregation rules.
- **Decline.** The package evaluates `arps_hyperbolic` locally. The model
  applies a horizon-independent terminal switch. `ShaleDeclineResult.predict`
  delegates to that model. `ShaleDeclineAnalyzer.fit` supplies bounds to
  SciPy, raises `DeclineFitError` on optimizer failure and evaluates RMSE
  and R-squared before the forecast switch. The production rate selector,
  FDAS and the current dashboard call shared rates in `common.decline`.
  Both dashboard imports count elapsed local calendar months for dated
  observations. A gap advances the fitted curve and forecast without adding
  an observation. The first forecast is one month after the final observation.
  The dashboard also accepts increasing nonnegative numeric months.
  Its hyperbolic fit assumes upper bounds of 2 per month for initial nominal
  decline and 3 for the exponent, as in the EIA monthly fit. The UKCS,
  Brazil and SODIR fitters retain their own expressions. Shared rates alone
  do not establish equivalent fits.
- **Fiscal arithmetic.** Federal, Texas and North Dakota methods compute
  their own levies and net income. The Brazilian concession calculation
  uses different bands. Both lower-tertiary scripts only log a configured
  rate. Current fiscal authority is not established.
- **Production crosschecks.** `GoMCrosscheck.compare` takes caller values,
  subtracts BSEE from EIA and uses the magnitude of BSEE as denominator.
  A zero reference with nonzero EIA yields an indeterminate comparison.
  Two zeros agree by convention. The method calls no production loader.

## Registry maintenance

The JSON holds the reviewed family assignments, roles, delegation targets,
outside classifications and search signals. Regenerate the derived evidence
from a committed source tree with Python 3.12. Run from the repository root.

```bash
python3.12 scripts/eia/generate_implementation_map.py --revision 7bc414e460b47aeea3ff8249312635b8fdb89822 --write
python3.12 scripts/eia/generate_implementation_map.py --check
```

For a new review, substitute the new main commit. Review changed definitions
and outside matches before accepting the diff. Add new methods to their
families and classify new outside files as callers, references or explicit
overlaps. The generator refuses unclassified files and membership changes.
The live membership test runs even in shallow checkouts. Replay of historical
line ranges, digests and searches requires the pinned commit.

The external [digitalmodel registry](https://github.com/vamseeachanta/digitalmodel/blob/931c11a86ecd999467c9ce34e78aa9eebc7e92ad/docs/registry/implementation-map.yaml)
at artifact `931c11a86ecd999467c9ce34e78aa9eebc7e92ad` embeds revision
`b2796da3a6b19c1d3f30538ddeba2203b77dfa33`. Its 19 families have zero
implementation paths under this package. The original artifact
`b5acbe5f61ed4c755c1f7ea4fafa4611bd14e407` had 13 families and zero such
paths. The external generator resolves paths within its own checkout.
The five entries and counted search here belong to worldenergydata.
External acceptance and engineering qualification are not established.

## Synthetic adapter boundary

`packages/worldenergydata-production/src/worldenergydata/production/unified/adapters/eia_us_adapter.py`
contains a different implementation. Its `region = "eia_us"` is a router key.
`fetch` expands the adapter's own `_FIELDS` table through `_generate_field_rows`,
then delegates date/field filtering to the shared adapter base. Every emitted row
has `source = "eia_us_mock"`. The returned frame carries
`attrs["synthetic"] = True`. The bbl/Mcf columns contain synthetic monthly
quantities. They establish no measured production or unit verification.

The table magnitudes, ramp and decline assumptions are unqualified demonstration
inputs. No coefficients are recommended for engineering use. The adapter does
not import or invoke these series clients, production loaders, decline models,
fiscal calculations or crosschecks. Filtering generated rows does not transform
that provenance. A production query, schema check or nonempty-result assertion
therefore cannot establish EIA US loader coverage.

`test_adapter_provenance_without_loader_calls` replaces the table with a neutral
synthetic fixture, makes every production loader and the series fetch method
fail on invocation, and verifies a successful filtered query retains both the
router label and synthetic source tag. It makes no live request.

## Worked example of duplicate arithmetic and delegation

The synthetic inputs are a new-well contribution of 120 bbl/day and a legacy change of -45 bbl/day.
The independent hand calculation is `120 + (-45) = 75 bbl/day`.
Both `BasinRecord.net_change_bopd` and
`DrillingProductivityReport.net_change_summary` return that value by separate
scalar and vectorized additions. Neither is a second measurement.

The written addition supplies the expected value for both methods.
`test_dpr_independent_arithmetic_and_delegation` also substitutes a sentinel
loader result and proves `load_all_basins` returns that same object. This
separates independent arithmetic from delegation without relying on live data,
fiscal rates, decline coefficients or an acceptance tolerance.

## Verification

`tests/unit/eia_us/test_implementation_map.py` checks live method membership,
pinned evidence, the counted search, independent addition and loader isolation.
The [runnable production example](../../../../../worldenergydata-production/src/worldenergydata/production/docs/eia-us-synthetic-example.md)
prints the routing key, row source and synthetic flag. Its smoke test blocks
network access.

## Continual improvement

Keep the examples with missing reporting months when comparing future
decline models. Check both forecast dates and rates across year boundaries.
