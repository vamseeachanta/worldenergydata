# eia_us module knowledge pack

| Header | Value |
| --- | --- |
| Module | `eia_us` |
| Repository | `worldenergydata` |
| Package path | `packages/worldenergydata-eia_us/src/worldenergydata/eia_us` |
| Pack revision | 8, 2026-12-21 |
| Code revision | Historical evidence: `fb376e12260fc276927a5aa106719d20b5aaa50c`; fit-contract amendment: main at `84afbf3dbb88cf05d73280ef7aa927e725081c2e` (#1809); state-loader repair: #1808, merged with main at `e4325230739c8fcddc98a1917a6e8aa4081250b8`; basin, regional and country input repair: revision 5, described in section 2 and section 6 |
| Analysis family | EC; data pipeline, using AQG r0 Python calculations |
| Quality manager role | Calculations quality manager; deputy: maintainer |
| Status | DRAFT |

The historical code pin is the main commit containing #1401. The fit-contract amendment and its source and test citations describe main at `84afbf3d` (#1809). The state-loader repair and its regression citations describe #1808, including the accompanying quantity and duplicate-month validation. Both are present on the #1808 branch after its merge with main at `e4325230`; the combined-tree test result is recorded in section 4. Other citations and earlier execution records retain their historical basis.

## 1. Purpose and scope

The package normalises supplied state, basin, regional and country production records, fits monthly decline curves, calculates simplified fiscal results, and provides a series-oriented API client. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/state_production.py:L53-L102] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/basin_production.py:L64-L92] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/alaska_production.py:L47-L73] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/international/country_production.py:L82-L106] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/basin_decline.py:L157-L219] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L63-L90] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/client/eia_api.py:L215-L265]

Scope includes all four subpackages; `DrillingProductivityReport` delegates loading to `BasinProductionLoader` and computes latest-rig and net-change summaries. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/drilling_productivity.py:L20-L67]

The scheduler's similarly named refresh adapter instantiates the separate `worldenergydata.eia` ingestion pipeline; its success does not exercise these loaders. [packages/worldenergydata-scheduler/src/worldenergydata/scheduler/jobs/eia_us_refresh.py:L53-L69]

The distribution declares alpha maturity and version `0.1.0`, while the namespace initializer assigns `1.0.0`; treat those as separate declarations rather than an operational-readiness assessment. [packages/worldenergydata-eia_us/pyproject.toml:L7-L19] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/__init__.py:L20-L20]

Use supplied records and synthetic test fixtures as computational inputs; neither the client mocks nor the country estimates establish current production values. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/client/eia_api.py:L87-L102] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/international/country_production.py:L47-L74]

### Revision history

| Revision | Date | What changed and why |
| --- | --- | --- |
| 0 | 2026-10-15 | Initial pinned module pack, regression examples, QA gates and qualification gaps |
| 1 | 2026-10-20 | Add omitted failure modes and synthetic adapter boundaries; complete test node IDs and issue tracking so the documented limits can be checked |
| 2 | 2026-10-24 | Re-pin to the main commit containing #1401, record its response-validation repair and detection tests, and add the failure-sweep count |
| 3 | 2026-10-29 | Report optimizer failures explicitly, check diagnostics against the fitted objective and preserve negative R-squared; terminal-method qualification remains open |
| 4 | 2026-11-03 | Record state unit, period and unknown-total repairs; reject invalid quantities and duplicate months; preserve the fit-contract amendment and distinguish monthly volumes from daily rates and unconfirmed live payloads |
| 5 | 2026-12-18 | Record the basin, regional and country repairs: missing numbers stay unknown, impossible values and labels are rejected, and regional annual output is a volume |
| 6 | 2026-12-20 | Review the local registry at `fcf774de`, refresh section 9 and check synthetic adapter provenance for #1608 |
| 7 | 2026-12-20 | [Review #1604](decline-review.md) against main at `fcf774de`, record parameter and forecast errors and update the monthly fit contract |
| 8 | 2026-12-21 | Record unit labels on basin, regional and country frames and mark the built-in country estimates' provenance unknown (#1605); no value changed |

## 2. Inputs and outputs

### Inputs

| Interface and input | Unit / convention | Accepted shape and handling | Default | Source and evidence |
| --- | --- | --- | --- | --- |
| `EIAApiClient` configuration | rate: requests/hour; TTL: seconds | Constructor key or `EIA_API_KEY`; missing key raises `EIAApiError`; nonpositive rate disables waiting | rate 500; TTL 86400; cache enabled | [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/client/eia_api.py:L116-L154] |
| `fetch_series(series_id, params, use_mock)` | series ID and API query fields | Cache lookup precedes mock/live selection; API units retained as strings | params empty; mock false | [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/client/eia_api.py:L215-L265] |
| `StateProductionLoader.load(records, state)` | Monthly volume `Thousand Barrels`, converted to bbl by 1000 | Valid Gregorian `YYYY-MM`; exact `unit`; null/numeric NaN remains unknown; negative, infinite, textual NaN and conversion-overflow quantities raise `ValueError` naming `value`; repeated state/month rows raise `ValueError` | No state default; empty input produces schema-only frame | Accompanying state repair: `production/state_production.py`; C0.4–C0.7 |
| `BasinProductionLoader.load(records)` | `rig_count`: count; production columns: bopd, legacy loss signed negative by convention | `period`, `basin`, `rig_count`, `new_well_ip_bopd`, `legacy_decline_bopd`, `total_production_bopd`; numeric fields cast to float | Revision 5: missing labels, invalid months and unusable numbers raise; missing numbers stay unknown | [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/basin_production.py:L35-L49] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/basin_production.py:L55-L92] |
| `AlaskaProductionLoader.load(records)` | `crude_bopd`, `ngl_bopd`: bbl/day | `period`, `field`, crude and NGL; negative rates rejected | Revision 5: missing labels, invalid months and unusable numbers raise; missing numbers stay unknown | [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/alaska_production.py:L27-L39] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/alaska_production.py:L45-L73] |
| `CountryProductionLoader.load(records)` | `production_kbd`: thousand bbl/day; year integer | `country`, `year`, `production_kbd`; float/int conversion | Revision 5: missing country or year and unusable production raise; missing production stays unknown | [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/international/country_production.py:L47-L48] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/international/country_production.py:L80-L106] |
| `arps_hyperbolic(t, qi, di, b)` and `HyperbolicDeclineModel` | t in months, di in 1/month, rate in bopd or Mcfd, b dimensionless | Nonnegative parameters and month positions from zero | Nominal terminal decline `-log(0.992)` per month | [Rate and transition](decline-review.md#derivation-and-limits) |
| `ShaleDeclineAnalyzer.fit(production, basin, b_min, b_max)` | One rate per month, including missing and idle slots | At least six positive rates. NaN gaps and zero shut-ins preserve elapsed time and have no residual. | b bounds 0.5 to 3.0 | [Fit inputs](decline-review.md#independent-forecast-calculation) |
| Fiscal `calculate` / `calculate_oil` / `calculate_gas` | Currency unspecified; caller must use one currency and period for gross revenue, opex and capex | Numeric arguments; no date, exemption or lease input | capex 0 | [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L63-L90] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L102-L156] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L169-L200] |
| `GoMCrosscheck.compare` | both inputs kbd; tolerance fraction | Signed difference EIA minus BSEE; absolute relative error uses BSEE, substitutes 1 when BSEE is zero | tolerance 0.05 | [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L214-L243] |

### Outputs

| Interface | Output and unit | Empty / aggregation behaviour | Evidence |
| --- | --- | --- | --- |
| `parse_series_response` | list of `period`, float-or-null `value`, `unit` | Missing or non-list `response.data` raises `EIAApiError`; an explicit empty list is valid; record-value conversion failures become null | [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/client/eia_api.py:L172-L211] |
| State loader | frame `state, year, month, crude_bbl`; bbl | Multiply non-null values by 1000; `annual_total` sums by state/year; filters return copies | [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/state_production.py:L69-L121] |
| Basin loader / summaries | frame of six required columns; `BasinRecord`; latest rig count; signed `net_change_bopd` | Exact label/period filters; summary addition is new-well value plus legacy loss | [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/basin_production.py:L94-L116] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/drilling_productivity.py:L37-L67] |
| Regional loader | frame `period, field, crude_bopd, ngl_bopd`; records; `total_liquids_bopd` | Revision 5: `annual_total` sums daily rate times days in each supplied month as `crude_bbl` and `ngl_bbl`, with the number of `months` | [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/alaska_production.py:L27-L39] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/alaska_production.py:L83-L112] |
| Country loader | frame `country, year, production_kbd` | `top_producers(n=10, year=None)` takes each country's maximum across selected years, then sorts descending | [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/international/country_production.py:L108-L145] |
| Decline fit / prediction | `ShaleDeclineResult(basin, model, r_squared, rmse)`; rate array | Diagnostics use the fitted objective at observation times; negative R-squared is retained; RMSE has the supplied rate unit. Constant observations retain the existing degenerate R-squared convention: one for an exact match, zero otherwise. Prediction delegates to the forecast model. | [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/basin_decline.py:L134-L150] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/basin_decline.py:L218-L240] |
| Fiscal models | `USFiscalResult` monetary fields | Levy floored at zero; net income subtracts levy, opex and capex; state models exclude federal royalty | [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L39-L50] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L79-L90] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L118-L156] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L185-L200] |
| Crosscheck | `eia_kbd`, `bsee_kbd`, `difference_kbd`, `pct_difference`, `within_tolerance` | Despite its name, `pct_difference` is a fraction | [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L232-L243] |

The interfaces use calendar labels and scalar records rather than spatial coordinates; no coordinate-frame, origin or phase transformation occurs in their record construction. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/state_production.py:L74-L102] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/basin_production.py:L77-L92] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/alaska_production.py:L61-L73] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/international/country_production.py:L96-L106]

## 3. Method and governing standards

The table records historical code pins. For the current cache modes, decline
switch, aggregation and zero-reference behaviour at `fcf774de`, see the
[method review](method-overlap.md#what-computes-the-result).

| Method | Implementation, reference and limits |
| --- | --- |
| Response parsing and caching | `generate_cache_key` sorts query items, URL-encodes them and uses MD5 for a lookup key; `EIACache` expires against monotonic time; the key is not a provenance digest. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/client/eia_api.py:L47-L82] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/client/eia_api.py:L163-L168] |
| Live series retrieval | `_fetch_live` makes one `requests.get` call with 30-second timeout, parses JSON, and caches records; 429 has a dedicated exception, other non-200 statuses a generic exception; no pagination or retry loop appears in this method. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/client/eia_api.py:L267-L307] |
| Request spacing | `_apply_rate_limit` enforces a minimum interval of 3600/rate seconds; this is sequential spacing, despite the constructor comment calling it a token bucket. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/client/eia_api.py:L150-L154] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/client/eia_api.py:L309-L316] |
| State normalisation | `STATE_SERIES_ID` uppercases and trims a code, then interpolates it; `load` multiplies values by 1000, and `annual_total` groups and sums. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/state_production.py:L34-L44] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/state_production.py:L74-L113] |
| Production summaries | `BasinRecord.net_change_bopd` and `DrillingProductivityReport.net_change_summary` each add new-well and legacy terms; `AlaskaFieldRecord.total_liquids_bopd` adds crude and NGL; country ranking uses per-country maxima. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/basin_production.py:L46-L49] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/drilling_productivity.py:L53-L67] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/alaska_production.py:L36-L39] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/international/country_production.py:L135-L145] |
| Decline equation | For positive b, evaluate `qi exp(-log1p(b Di t)/b)` to preserve small declines. At b = 0 use `qi exp(-Di t)`. [Derivation](decline-review.md#derivation-and-limits) |
| Forecast switch | For positive b, join to an exponential at a fixed nominal decline with matching rate and slope. An initial decline below the limit stays at its initial value. Either terminal option set to `None` disables the switch. [Method and limits](decline-review.md#derivation-and-limits) |
| Fitting and diagnostics | `ShaleDeclineAnalyzer.fit` uses bounded SciPy `curve_fit`; optimizer `RuntimeError` or `ValueError` raises `DeclineFitError` with the original cause. Initial guesses are never returned as a fitted result. Diagnostics evaluate the optimizer's hyperbolic objective at the same observation times using the returned parameters, before any terminal forecast transformation. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/basin_decline.py:L156-L240] |
| Fiscal arithmetic | Each levy is gross revenue times a stored rate, floored at zero; net income subtracts levy and both costs; the stored source comments name 30 CFR Part 1206, Texas Tax Code Chapters 201/202, and ND Century Code 57-51/57-51.1, without editions or effective dates. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L9-L30] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L79-L90] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L118-L156] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L185-L200] |
| Aggregate comparison | `GoMCrosscheck.compare` uses `abs(eia-bsee)/abs(reference) <= tolerance_pct`; zero BSEE uses reference 1. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L232-L243] |

The [independent decline review](decline-review.md) covers #1604 against main at `fcf774de`, including the public method basis and synthetic forecast errors. Basin-specific recovery is not established.

UNVERIFIED: current legal applicability, editions and effective dates of the fiscal rates were not checked; output fields contain no citation sidecar; #361 tracks provenance adoption. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L9-L30] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L39-L50]

Revision 8: basin, regional and country frames carry `attrs["units"]` (`BASIN_UNITS`, `ALASKA_UNITS`, `ALASKA_ANNUAL_UNITS`, `COUNTRY_UNITS`), and each module docstring cites the EIA publication of that unit. Every built-in country estimate carries `unit`, `source`, `source_revision`, `retrieved`, `value_status` and a footnote; all are `unknown`, because no source table, revision or retrieval date was ever recorded, and the loader reports the supplied statuses in `attrs["value_status"]`. Checked by `tests/unit/eia_us/test_production_units_provenance.py`.

UNVERIFIED: the EIA pages cited for the basin, regional and country units were not retrieved in revision 8; the built-in country estimates remain unconfirmed against a published EIA release; no independent published annual total is held in the repository to compare with; #1605 and #462. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/state_production.py:L1-L4] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/international/country_production.py:L22-L74]

## 4. Validated worked examples

Validated examples: __0__; the cases below are __8 regression examples__, using synthetic fixtures, code-level identities or stored mock data rather than a revision-qualified independent dataset; independent validation remains #1607. [tests/unit/eia_us/test_state_production.py:L13-L28] [tests/unit/eia_us/test_basin_decline.py:L34-L44] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/international/country_production.py:L47-L74]

Historical execution record for revisions 0–1 at code revision `285d65c4`: 146 tests passed, 0 failed, 0 skipped, 0 NOT_RUN before and after documentation edits; each node below returned PASS in both runs.

| ID / case | Source and inline input | Expected value and tolerance basis | Existing test node ID | Offline result and evidence |
| --- | --- | --- | --- | --- |
| E1 response parsing | Test response fixture, two monthly string values | 2 records; first value 12345.0 in fixture unit; exact assertions | `tests/unit/eia_us/test_eia_api_client.py::TestEIAApiClientFetch::test_parse_series_response_extracts_data` | PASS / PASS. [tests/unit/eia_us/test_eia_api_client.py:L117-L129] |
| E2 state conversion | Inline fixture: value 10.0, unit thousand barrels | 10000.0 bbl; `pytest.approx` default, no tolerance override in source | `tests/unit/eia_us/test_state_production.py::TestStateProductionLoader::test_load_converts_thousand_barrels_to_bbl` | PASS / PASS. [tests/unit/eia_us/test_state_production.py:L90-L100] |
| E3 basin schema | Synthetic 6-month record list | 6 named required columns; 0 absent columns | `tests/unit/eia_us/test_basin_production.py::TestBasinProductionLoader::test_load_has_required_columns` | PASS / PASS. [tests/unit/eia_us/test_basin_production.py:L96-L107] |
| E4 regional empty input | Empty list | 0 rows; exact empty-frame predicate | `tests/unit/eia_us/test_alaska_production.py::TestAlaskaProductionLoader::test_load_empty_returns_empty_dataframe` | PASS / PASS. [tests/unit/eia_us/test_alaska_production.py:L84-L86] |
| E5 country ranking | Built-in mock-country records | 5 output rows, descending order predicate; not a production-volume validation | `tests/unit/eia_us/test_international_production.py::TestCountryProductionLoader::test_top_n_producers` | PASS / PASS. [tests/unit/eia_us/test_international_production.py:L85-L93] |
| E6 harmonic identity | qi 1000 rate units, di 0.05/month, b 1, t 12 months | 625.0 rate units from `1000/(1+0.05*12)`; relative tolerance `1e-4` (unit 1), explicit in test | `tests/unit/eia_us/test_basin_decline.py::TestArpsHyperbolic::test_b_equals_1_harmonic_case` | PASS / PASS. [tests/unit/eia_us/test_basin_decline.py:L34-L38] |
| E7 signed aggregate difference | EIA 2000.0 kbd, BSEE 1900.0 kbd | 100.0 kbd; `pytest.approx` default, no tolerance override in source | `tests/unit/eia_us/test_us_fiscal.py::TestGoMCrosscheck::test_difference_is_eia_minus_bsee` | PASS / PASS. [tests/unit/eia_us/test_us_fiscal.py:L185-L190] |
| E8 cache expiry | TTL 0.01 s; wait 0.05 s | 0 retained live entries for the selected key; exact null predicate | `tests/unit/eia_us/test_eia_api_client.py::TestEIACache::test_cache_expired_returns_none` | PASS / PASS. [tests/unit/eia_us/test_eia_api_client.py:L30-L34] |

### Reproduction record

Use `uv run --extra test --group benchmark python -m pytest tests/unit/eia_us tests/benchmarks/test_eia_benchmarks.py -q -rA -p no:cacheprovider --basetemp=<scratch-output>` with coverage data and every coverage report explicitly directed to scratch; keep configured `addopts`, and use the repository's `--allow-existing-tree-changes` mode for the after run so pre-existing documentation is checked for preservation. [pyproject.toml:L142-L153] [pyproject.toml:L570-L573] [tests/conftest.py:L405-L455] [tests/conftest.py:L469-L478]

The eight original test files contain 144 unit tests and 2 benchmark functions; the benchmark plugin is a declared group dependency, and the benchmarks check 1000 state rows and 500 basin rows. [tests/unit/eia_us/test_state_production.py:L31-L139] [tests/unit/eia_us/test_eia_api_client.py:L19-L181] [tests/unit/eia_us/test_basin_production.py:L32-L138] [tests/unit/eia_us/test_basin_decline.py:L17-L183] [tests/unit/eia_us/test_international_production.py:L13-L104] [tests/unit/eia_us/test_alaska_production.py:L32-L118] [tests/unit/eia_us/test_us_fiscal.py:L21-L190] [tests/benchmarks/test_eia_benchmarks.py:L63-L76] [pyproject.toml:L570-L573]

Revision 1 repeats that selection through an existing dependency environment because `uv run` cannot acquire its required cache lock. The configured `addopts`, scratch output destinations and tree-preservation checks remain enabled. Module-source import digests in that record match `285d65c4`; the installed `assetutilities` revision differs from the lock, so this rerun does not establish locked-environment reproduction.

Revision 2 execution (2026-10-24): the documentation branch's original selection passes 146 tests both before and after the edits; 0 failed, 0 skipped, 0 NOT_RUN in each run. A separate source-overlay run at the header pin passes 164 tests: 162 unit cases, including all 18 response-validation cases, and 2 benchmarks; 0 failed, 0 skipped, 0 NOT_RUN. All 13 module source files were read from that commit into scratch, their SHA-256 digests matched the Git blobs, and the imported package location was verified. The original seven unit files and benchmark file are unchanged between pins; the added response-validation file was also read from the new pin. This checks the documented source without merging it into the documentation branch.

For that run, put the pinned source overlay and the core package on `PYTHONPATH` alongside `src`, omitting the branch's local `eia_us` package path. Use `uv run --no-project --with pytest --with pytest-cov --with pytest-benchmark --with numpy --with pandas --with scipy --with requests --with pyyaml --with plotly --with psutil --with pydantic-settings python -m pytest tests/unit/eia_us tests/benchmarks/test_eia_benchmarks.py <scratch-tests>/test_eia_response_validation.py -q -rA -p no:cacheprovider --basetemp=<scratch-output> --allow-existing-tree-changes`, with `COVERAGE_FILE` and all configured coverage reports redirected to scratch. The configured assertions, coverage collection and tree-preservation checks remain enabled. Dependency resolution uses wheels rather than the project lock; this is offline computational evidence, not locked-environment or live-service verification.

### State-loader repair reproduction record

At `76a4ad78`, the four focused files (`test_state_production.py`, `test_state_production_input_contract.py`, `test_eia_api_client.py` and `test_eia_response_validation.py`, all under `tests/unit/eia_us/`) passed 107 cases. Before the accompanying quantity/duplicate repair, 15 new contract cases failed and 46 cases passed. After implementation, the same four files passed 123 cases, with zero failed and zero skipped. The contract file now has 61 cases; all fixtures remain synthetic.

The complete `tests/unit/eia_us` directory and `tests/benchmarks/test_eia_benchmarks.py` passed 227 cases with two pre-existing expected failures under #1804 and no skips. Both state and basin loader benchmarks passed. The repository harness and its tree-preservation check ran with `--allow-existing-tree-changes`; configured coverage output was redirected to scratch. The focused before/after runs used the repository's documented `--noconftest` invocation. Those runs used uncommitted changes before the merge with main. On the combined tree after the merge with main at `e4325230` (Python 3.11.15, project lock, `--no-cov`), the same `tests/unit/eia_us` directory and benchmark file, which now include `test_decline_fit_diagnostics.py`, passed 246 cases with 1 skipped, 1 expected failure and 0 failed.

Reproduce with `uv run --no-project --no-build --with pytest --with pytest-cov --with pytest-asyncio --with pytest-benchmark --with 'pandas>=2.3.3,<3' --with 'scipy>=1.11,<2' --with requests --with plotly --with psutil --with pydantic-settings --with pyyaml python -m pytest tests/unit/eia_us tests/benchmarks/test_eia_benchmarks.py -q -rA -p no:cacheprovider --basetemp=<scratch-output> --allow-existing-tree-changes`. Put `src` and the core, EIA US and production package source directories on `PYTHONPATH`; redirect `COVERAGE_FILE` and every configured report to scratch without changing assertions or warning filters. Dependencies were resolved from wheels; this is source-tree evidence rather than a locked installation or live-data check.

### Fit-contract amendment reproduction record

The unchanged decline suite collected and passed 22 cases before the amendment: zero failed and zero skipped. The combined unchanged and new suites collected and passed 28 cases after the source change: zero failed and zero skipped. The six new cases inject optimizer outcomes; they establish failure reporting and diagnostic arithmetic, without claiming live-data validation or a parameter-estimation benchmark. The original forecast tests and configured warnings policy are unchanged. [tests/unit/eia_us/test_basin_decline.py:L17-L183] [tests/unit/eia_us/test_decline_fit_diagnostics.py:L1-L111] [pyproject.toml:L438-L442]

Use `uv run --no-project --no-build --with pytest --with pytest-cov --with pytest-asyncio --with 'numpy>=2.2.6,<3' --with 'scipy>=1.11,<2' --with 'pandas>=2.3.3,<3' --with plotly --with psutil --with pydantic-settings python -m pytest tests/unit/eia_us/test_basin_decline.py tests/unit/eia_us/test_decline_fit_diagnostics.py -q -rA -p no:cacheprovider --basetemp=<scratch-output> --allow-existing-tree-changes`. The baseline uses the same command with only `test_basin_decline.py` and without the existing-change option. Put `src`, the core source and this package source on `PYTHONPATH`; redirect `COVERAGE_FILE` and the configured HTML, XML and JSON reports to scratch. Keep configured `addopts` and warning filters. This uses resolved wheels, rather than the complete project lock.

Recorded environment: Python 3.12.15, NumPy 2.5.4, SciPy 1.18.1, pandas 2.3.3, pytest 9.2.0, pytest-cov 7.1.0 and pytest-asyncio 1.4.1. Dependencies were resolved as wheels with source builds disabled.

The deterministic failure cases are injected `RuntimeError` and `ValueError` from `curve_fit`; both must raise `DeclineFitError` and retain the injected exception as their cause. Repository Python consumer searches found no production call site requiring adaptation. [tests/unit/eia_us/test_decline_fit_diagnostics.py:L17-L30]

Independent arithmetic: observations `[1,2,3]` and predictions `[3,2,1]` have mean 2, total squared deviation 2 and squared residual sum 8, so R-squared is `1-8/2 = -3` and RMSE is `sqrt(8/3)` in the supplied production-rate unit. Repeating both triples meets the existing minimum input length without changing either statistic. The RMSE comparison allows relative error `1e-12` for the square-root rounding; expected values are hand calculations, independent of the implementation. The fitted-objective case independently substitutes its synthetic parameters into `12/sqrt(1+t)`, checks the residual vector and RMSE, and forbids calls to the forecast predictor. [tests/unit/eia_us/test_decline_fit_diagnostics.py:L33-L111]

The original diagnostic tests left the transition open. The [subsequent review](decline-review.md#checks-already-passing-on-main) checks overlapping forecasts and covers the constant-observation convention.

## 5. QA gates

Gate assignment: AQG r0, section 10, Python calculations; G5 from section 9; the following are pack-specific checks, with observed results limited to the code pin and synthetic inputs.

| Gate | Applicability | Check IDs and route |
| --- | --- | --- |
| G0 | Applicable: record types, units and parsing | C0.1–C0.3; pure Python record transforms |
| G1 | Applicable: imports and tests | C1.1; import through the tests under Python; no external program model is emitted |
| G2 | Applicable: independent arithmetic identities | C2.1–C2.2; hand arithmetic compared with scalar function outputs; no legal-rate or forecast-physics qualification |
| G3 | NOT_APPLICABLE | No time-domain solver integration is performed by these scalar/array implementations. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/basin_decline.py:L88-L104] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L217-L243] |
| G4 | NOT_APPLICABLE | No diffraction body, mesh or hydrodynamic result is produced by the record transformations or calculation functions. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/state_production.py:L69-L102] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/basin_decline.py:L43-L60] |
| G5 | Applicable: traceable evidence appendix | C5.1–C5.2; citation resolution and test-result coverage |

| ID | Module-specific executable check | Numeric pass criterion and unit | Evidence / observed result | Gate |
| --- | --- | --- | --- | --- |
| C0.1 | E2: `StateProductionLoader.load` conversion of 10.0 thousand barrels | Absolute error <= 0.01 bbl against 10000.0 bbl; matches default `approx` at this scale | E2 PASS at the historical pin; current exact-label rejection is covered by C0.4. [tests/unit/eia_us/test_state_production.py:L90-L100] | G0 |
| C0.2 | E1 and `tests/unit/eia_us/test_eia_api_client.py::TestEIAApiClientFetch::test_parse_series_response_handles_null_value`: `parse_series_response` | Exactly 2 records in E1; 0 changed-null values in null case; unit: records | Both nodes PASS. [tests/unit/eia_us/test_eia_api_client.py:L117-L145] | G0 |
| C0.3 | `tests/unit/eia_us/test_basin_production.py::TestBasinProductionLoader::test_legacy_decline_is_negative`: basin loader sign on supplied fixtures | 0 output rows with `legacy_decline_bopd > 0` bbl/day; unit: rows | PASS; does not establish rejection of a positive input. [tests/unit/eia_us/test_basin_production.py:L135-L138] | G0 |
| C0.4 | `tests/unit/eia_us/test_state_production_input_contract.py::test_missing_or_rate_unit_is_rejected` and `tests/unit/eia_us/test_state_production_input_contract.py::test_invalid_month_is_rejected` | 0 accepted invalid unit/period records | Synthetic contract tests; current execution is recorded in section 4 | G0 |
| C0.5 | `tests/unit/eia_us/test_state_production_input_contract.py::test_unknown_is_not_zero` and `tests/unit/eia_us/test_state_production_input_contract.py::test_incomplete_annual_group_is_explicit` | 0 substituted zeros for supplied unknown quantities | Synthetic contract tests | G0 |
| C0.6 | `tests/unit/eia_us/test_state_production_input_contract.py::test_invalid_quantity_is_rejected` | 0 accepted negative, infinite, textual NaN or overflowing quantities | Synthetic contract tests | G0 |
| C0.7 | `tests/unit/eia_us/test_state_production_input_contract.py::test_duplicate_month_is_rejected_on_load` and `tests/unit/eia_us/test_state_production_input_contract.py::test_duplicate_month_is_rejected_after_concatenation` | 0 duplicated state/year/month rows aggregated | Synthetic contract tests | G0 |
| C0.8 | `tests/unit/eia_us/test_state_production_input_contract.py::test_absent_months_do_not_imply_calendar_coverage` | Supplied 2,000 bbl and 3,000 bbl sum to 5,000 bbl despite an absent month | Documents the open coverage limitation under #1605 | G0 |
| C0.9 | `tests/unit/eia_us/test_state_production_input_contract.py::test_monthly_volume_series_has_loadable_mock` and `tests/unit/eia_us/test_state_production_input_contract.py::test_published_row_unit_survives_client_to_loader` | Exact volume-series IDs and singular synthetic row-unit field retained | Synthetic fixtures only; no authenticated payload confirmation | G0 |
| C1.1 | Complete unit and benchmark command from section 4 | 146 original cases plus 18 response-validation cases at the revision-2 code pin; 0 failed, 0 skipped, 0 NOT_RUN; unit: test cases | Revisions 0–1: 146 PASS before and after; revision-2 execution is recorded in section 4; benchmarks require their declared plugin. [tests/benchmarks/test_eia_benchmarks.py:L13-L16] [tests/benchmarks/test_eia_benchmarks.py:L63-L76] | G1 |
| C2.1 | E6: independently reduce b=1 to `1000/1.6`; compare `arps_hyperbolic(12,1000,0.05,1)` | Relative error <= `1e-4`, unit 1; expected 625.0 in chosen bbl/day convention | Hand check error 0.0 bbl/day; E6 PASS; no switched predictor used as reference. [tests/unit/eia_us/test_basin_decline.py:L34-L38] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/basin_decline.py:L56-L60] | G2 |
| C2.2 | E7: subtract 1900.0 from 2000.0; compare `GoMCrosscheck.compare` difference | Absolute error <= `1e-4` kbd against 100.0 kbd | Hand check error 0.0 kbd; E7 PASS; no live EIA/BSEE agreement claimed. [tests/unit/eia_us/test_us_fiscal.py:L185-L190] | G2 |
| C5.1 | Resolve historical `[path:Lstart-Lend]` citations using `git show <code-pin>:<path>` and amended fit-source/test citations in the accompanying files | 0 missing files and 0 invalid ranges; unit: citations | Historical citation resolver record; amended fit-source/test ranges checked against the accompanying files | G5 |
| C5.2 | Join every E1–E8 node to both `-rA` result lists | 0 missing node IDs and 0 absent results; unit: example cases | Eight paired PASS records. [tests/unit/eia_us/test_eia_api_client.py:L117-L129] [tests/unit/eia_us/test_basin_decline.py:L34-L38] | G5 |

Fourteen checks are defined: G0 9, G1 1, G2 2, G3 0, G4 0, G5 2; passing them covers the listed inputs and algebra, while the broader qualification gaps remain in section 10.

## 6. Known failure modes and pitfalls

Detection recipes below distinguish current behaviour from repaired defects retained for regression tracking; they are not acceptance of unresolved behaviour. The fit-contract amendment is implemented in the accompanying source and tests.

sweep: 41 found

Sweep command: `git grep -nE 'except|\.get\(|clip|maximum|terminal|sum\(|use_mock|within_tolerance|eia_us_mock|EIAIngestionSync' fb376e12 -- packages/worldenergydata-eia_us/src packages/worldenergydata-scheduler/src/worldenergydata/scheduler/jobs/eia_us_refresh.py packages/worldenergydata-production/src/worldenergydata/production/unified/adapters/eia_us_adapter.py`. The original 12 grouped findings are retained, including the response-validation defect fixed by #1401; the current sweep adds explicit conversion/default and coverage rows.

Current sweep: `rg -n 'except|continue|return None|return \[\]|return \{|= 0(\.0)?\b|1970|int\(|float\(|\.get\(|sum\(|clip|maximum|terminal|cache\.set' packages/worldenergydata-eia_us/src/worldenergydata/eia_us --glob '*.py'`. The 100 matching lines were inspected across all 13 Python files; the rows below cover the matched behaviours and unit/cache assumptions. Explicitly raised validation errors and ordinary scalar arithmetic are not swallowed errors. Each supplementary source path is relative to the package source. Section-5 C1.1 includes the complete shipped unit suite; an absent detection check is stated explicitly.

| Symptom / cause | Detection recipe and current evidence | Tracking / date |
| --- | --- | --- |
| API key travels in the URL query and can reach transport-error text | Capture `requests.get` parameters with a synthetic key and raise a transport exception containing the query: `api_key` is passed in `params`, and `EIAApiError` retains the exception text. Require 0 key-value occurrences in emitted errors or log records; no detection check exists in the shipped suite. Debug logging lists query keys only; it does not redact the propagated exception. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/client/eia_api.py:L283-L292] | #431; 2026-10-20 |
| Fixed by #1401: a successful response missing `response.data` previously became a cached empty series | At this pin, missing or non-list data raises `EIAApiError` before the cache write; an explicit empty list remains valid. Detection: `tests/unit/eia_us/test_eia_response_validation.py::test_parser_rejects_missing_or_non_list_data` and `tests/unit/eia_us/test_eia_response_validation.py::test_invalid_response_is_not_cached_and_next_fetch_recovers`, each parameterised over 9 invalid shapes; the latter checks cache miss, recovery and a subsequent cache hit. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/client/eia_api.py:L172-L192] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/client/eia_api.py:L301-L307] [tests/unit/eia_us/test_eia_response_validation.py:L17-L65] | #1401 (fixed); #1271 (open, repair superseded); #1606 (remaining API work); 2026-10-24 |
| Repaired: fit failure returned initial guesses, and diagnostics used switched forecasts and clipped R-squared | `tests/unit/eia_us/test_decline_fit_diagnostics.py::test_optimizer_failure_is_explicit` covers both previously handled exception types; `tests/unit/eia_us/test_decline_fit_diagnostics.py::test_fit_diagnostics_use_fitted_objective` forbids forecast prediction during diagnostics; `tests/unit/eia_us/test_decline_fit_diagnostics.py::test_negative_r_squared_matches_hand_calculation` checks the independent negative-coefficient example. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/basin_decline.py:L156-L240] | #1604; 2026-10-29 |
| State unknown totals repaired; basin, regional and country defaults repaired; parser still converts invalid values to null | State `annual_total` retains unknown totals for all-null and partly unknown groups; true zeros remain zero. Detection: `tests/unit/eia_us/test_state_production_input_contract.py::test_unknown_is_not_zero` and `tests/unit/eia_us/test_state_production_input_contract.py::test_incomplete_annual_group_is_explicit`; `tests/unit/eia_us/test_state_production_input_contract.py::test_absent_months_do_not_imply_calendar_coverage` records the separate absent-month limit. The basin, regional and country cases are repaired in revision 5 (`tests/unit/eia_us/test_production_input_contract.py::test_absent_or_null_quantity_stays_unknown`, `tests/unit/eia_us/test_production_input_contract.py::test_unusable_quantity_is_rejected` and `tests/unit/eia_us/test_production_input_contract.py::test_only_the_legacy_decline_may_be_negative`); the parser case remains open. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/state_production.py:L151-L175] | #1605 (state totals repaired); 2026-10-29 |
| State unit and calendar validation repaired; monthly volume series selected | Source: accompanying `state_production.py:L94-L116`. Exact `Thousand Barrels` and complete Gregorian `YYYY-MM` are required; daily rates and malformed months raise `ValueError`. Detection: `tests/unit/eia_us/test_state_production_input_contract.py::test_missing_or_rate_unit_is_rejected`, `tests/unit/eia_us/test_state_production_input_contract.py::test_invalid_month_is_rejected`, `tests/unit/eia_us/test_state_production_input_contract.py::test_monthly_volume_series_has_loadable_mock` and `tests/unit/eia_us/test_state_production_input_contract.py::test_published_row_unit_survives_client_to_loader`; exact IDs are checked by `tests/unit/eia_us/test_state_production.py::TestStateSeriesId`. EIA defines [MCRFPTX1 monthly volumes](https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?n=PET&s=MCRFPTX1&f=M) in `Thousand Barrels`, and [MCRFPTX2](https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?n=PET&s=MCRFPTX2&f=M) in `Thousand Barrels per Day`. The [API documentation](https://www.eia.gov/opendata/documentation.php) names metadata `units`; the [published browser](https://www.eia.gov/opendata/browser/) reads row `unit`. Sources accessed 2026-10-29; authenticated payload readback is not established. Live loads are expected to be rejected until the petroleum row-field and exact unit-label contract is confirmed; no additional label is accepted. | #1605 (state contract repaired); 2026-10-29 |
| Repaired: regional annual output summed daily rates without duration weighting, and negative crude was hidden by clamping | `tests/unit/eia_us/test_production_input_contract.py::test_annual_volume_weights_each_month_by_its_days` requires 3,660 bbl for a constant 10 bbl/day over the 366 days of 2024; `tests/unit/eia_us/test_production_input_contract.py::test_unknown_month_makes_only_its_own_total_unknown` and `tests/unit/eia_us/test_production_input_contract.py::test_repeated_month_is_not_counted_twice` cover unknown and repeated months. | #1605; 2026-12-18 |
| Repaired horizon dependence | Historical forecasts changed when the requested horizon moved the switch. `TestTerminalDeclineCriterion` and the [well comparisons](decline-review.md) now find zero changes to common months. | #1604, 2026-12-20 |
| Mock and live fetches share a cache namespace; a cache hit precedes the `use_mock` branch | Inspect `generate_cache_key(series_id, params)` and `fetch_series` ordering; mode contributes 0 fields to the key. Require mode isolation before mixing mock and live calls; no detection check exists in the suite. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/client/eia_api.py:L163-L168] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/client/eia_api.py:L238-L265] | #1606; 2026-10-15 |
| Fiscal and mock-data assertions are mistaken for authority-qualified results | C2.1/C2.2 are algebra checks only; fiscal constant tests compare stored constants, while the result has no provenance field. Require at least 1 revision-qualified independent example before a validated claim; none recorded here. [tests/unit/eia_us/test_us_fiscal.py:L21-L35] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L39-L50] | #361; #1607; 2026-10-15 |
| Substituting 1 for a zero reference permits false acceptance of nonzero production | Compare EIA 40.0 bbl/day, converted to kbd, with BSEE zero at a 5.0 % tolerance: `within_tolerance` is true. Require 0 accepted nonzero comparisons against a zero reference without an explicit absolute tolerance; no detection check exists in the shipped suite. C2.2 checks a nonzero reference only. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L232-L243] [tests/unit/eia_us/test_us_fiscal.py:L159-L190] | #1607; 2026-10-20 |
| Scheduler naming mistaken for direct package coverage | Inspect instantiated class in `EiaUsRefreshJob.run`: `EIAIngestionSync`, not these loaders; no detection check exists for these loaders in that adapter. [packages/worldenergydata-scheduler/src/worldenergydata/scheduler/jobs/eia_us_refresh.py:L53-L69] | #462; 2026-10-15 |
| Synthetic rows mistaken for measured data or loader coverage | `test_adapter_provenance_without_loader_calls` blocks the series client and loaders and checks the generated frame flag and every `eia_us_mock` source tag. [tests/unit/eia_us/test_implementation_map.py](../../../../../../tests/unit/eia_us/test_implementation_map.py) | #1608, 2026-12-20 |
| State negative/non-finite quantities and conversion overflow repaired | Source: `production/state_production.py:L118-L136` at the state-branch source unless explicitly qualified. C0.6 rejects invalid supplied quantities; C0.5 preserves numeric NaN and null as unknown. | #1605 |
| Duplicate state months repaired, including concatenated revisions | Source: `production/state_production.py:L108-L110; L168-L169` at the state-branch source unless explicitly qualified. C0.7 rejects repeated keys without altering supplied frames. | #1605 |
| Partial state years can look like full annual totals | Source: `production/state_production.py:L158-L163` at the state-branch source unless explicitly qualified. C0.8 demonstrates the limit; no completeness check or coverage column exists. | #1605 |
| Parser silently converts malformed numeric text to unknown; separators are not interpreted | Source: `client/eia_api.py:L201-L208` at the state-branch source unless explicitly qualified. C0.2 covers explicit null only; no detection check exists for malformed text, textual NaN or separator interpretation. | #1605 |
| Missing parser period becomes null | Source: `client/eia_api.py:L212-L212` at the state-branch source unless explicitly qualified. C0.4 rejects the missing period on state loading; no detection check exists for other consumers. | #1605 |
| Missing parser unit becomes an empty string; live field remains unconfirmed | Source: `client/eia_api.py:L214-L214` at the state-branch source unless explicitly qualified. C0.4 rejects absent labels and C0.9 preserves the synthetic singular field. No detection check exists for authenticated payloads. | #1605 |
| Repaired: basin `rig_count` missing input was read as zero | `tests/unit/eia_us/test_production_input_contract.py::test_absent_or_null_quantity_stays_unknown`, `tests/unit/eia_us/test_production_input_contract.py::test_unusable_quantity_is_rejected` and `tests/unit/eia_us/test_production_input_contract.py::test_only_the_legacy_decline_may_be_negative`. Separators in numeric text are rejected, not interpreted. | #1605 |
| Repaired: basin `new_well_ip_bopd` missing input was read as zero | `tests/unit/eia_us/test_production_input_contract.py::test_absent_or_null_quantity_stays_unknown`, `tests/unit/eia_us/test_production_input_contract.py::test_unusable_quantity_is_rejected` and `tests/unit/eia_us/test_production_input_contract.py::test_only_the_legacy_decline_may_be_negative`. Separators in numeric text are rejected, not interpreted. | #1605 |
| Repaired: basin `legacy_decline_bopd` missing input was read as zero | `tests/unit/eia_us/test_production_input_contract.py::test_absent_or_null_quantity_stays_unknown`, `tests/unit/eia_us/test_production_input_contract.py::test_unusable_quantity_is_rejected` and `tests/unit/eia_us/test_production_input_contract.py::test_only_the_legacy_decline_may_be_negative`. Separators in numeric text are rejected, not interpreted. | #1605 |
| Repaired: basin `total_production_bopd` missing input was read as zero | `tests/unit/eia_us/test_production_input_contract.py::test_absent_or_null_quantity_stays_unknown`, `tests/unit/eia_us/test_production_input_contract.py::test_unusable_quantity_is_rejected` and `tests/unit/eia_us/test_production_input_contract.py::test_only_the_legacy_decline_may_be_negative`. Separators in numeric text are rejected, not interpreted. | #1605 |
| Repaired: missing basin period became an empty label | `tests/unit/eia_us/test_production_input_contract.py::test_period_must_be_a_calendar_month`. | #1605 |
| Repaired: missing basin name became an empty label | `tests/unit/eia_us/test_production_input_contract.py::test_missing_label_is_rejected`. | #1605 |
| Repaired: regional crude defaulted to zero and negative crude was clamped | `tests/unit/eia_us/test_production_input_contract.py::test_absent_or_null_quantity_stays_unknown`, `tests/unit/eia_us/test_production_input_contract.py::test_unusable_quantity_is_rejected` and `tests/unit/eia_us/test_production_input_contract.py::test_only_the_legacy_decline_may_be_negative`. | #1605 |
| Repaired: regional NGL defaulted to zero and negative input was retained | `tests/unit/eia_us/test_production_input_contract.py::test_absent_or_null_quantity_stays_unknown`, `tests/unit/eia_us/test_production_input_contract.py::test_unusable_quantity_is_rejected` and `tests/unit/eia_us/test_production_input_contract.py::test_only_the_legacy_decline_may_be_negative`. | #1605 |
| Repaired: missing regional period became an empty label | `tests/unit/eia_us/test_production_input_contract.py::test_period_must_be_a_calendar_month`. | #1605 |
| Repaired: missing regional field became an empty label | `tests/unit/eia_us/test_production_input_contract.py::test_missing_label_is_rejected`. | #1605 |
| Repaired: missing country name became an empty label | `tests/unit/eia_us/test_production_input_contract.py::test_missing_label_is_rejected`. | #1605 |
| Missing country year repaired; external year uses `int` | `tests/unit/eia_us/test_production_input_contract.py::test_missing_label_is_rejected` rejects an absent year. No calendar range is checked. | #1605 |
| Repaired: missing country production became zero | `tests/unit/eia_us/test_production_input_contract.py::test_absent_or_null_quantity_stays_unknown`, `tests/unit/eia_us/test_production_input_contract.py::test_unusable_quantity_is_rejected` and `tests/unit/eia_us/test_production_input_contract.py::test_only_the_legacy_decline_may_be_negative`. | #1605 |
| Country ranking uses maximum across years when no year is requested | Source: `international/country_production.py:L132-L141` at the state-branch source unless explicitly qualified. An annual interpretation is not inferred; no detection check exists for misinterpreting that maximum. | #1605 |
| Unrecognised mock series becomes an empty list and is cached | Source: `client/eia_api.py:L255-L267` at the state-branch source unless explicitly qualified. C0.9 checks supported state mocks only; no detection check exists for empty unknown-series cache writes. | #1606 |
| Explicit empty live data remains cacheable | Source: `client/eia_api.py:L195-L199; L307-L311` at the state-branch source unless explicitly qualified. Response shape is checked, but empty data is accepted; no detection check exists for stale empty-result caching. | #1606 |
| Cache absence returns None | Source: `client/eia_api.py:L67-L69` at the state-branch source unless explicitly qualified. C1.1 includes `tests/unit/eia_us/test_eia_api_client.py::TestEIACache::test_cache_miss_returns_none`. | #1606 |
| Cache expiry returns None and evicts the entry | Source: `client/eia_api.py:L70-L72` at the state-branch source unless explicitly qualified. C1.1 includes `tests/unit/eia_us/test_eia_api_client.py::TestEIACache::test_cache_expired_returns_none`. | #1606 |
| Nonpositive configured rate disables waiting | Source: `client/eia_api.py:L151-L153; L317-L318` at the state-branch source unless explicitly qualified. Initial request timestamp zero allows the first call; no detection check exists for nonpositive rate configuration. | #1606 |
| Fit initialization and constant observations | `test_decline_review.py` exercises valid bounds excluding 1.5. `test_decline_fit_diagnostics.py` checks the explicit convention for constant histories. | #1604 |
| Forecast negative rates are clamped to zero | Source: `analysis/basin_decline.py:L104-L104` at the state-branch source unless explicitly qualified. The forecast positivity assertion does not detect a hidden negative source rate; no detection check exists. | #1604 |
| Fiscal default costs, zero result fields and nonnegative tax floors are assumptions | Source: `analysis/us_fiscal.py:L39-L90; L118-L200` at the state-branch source unless explicitly qualified. C2.1/C2.2 do not qualify statutory rates or missing-cost assumptions; no detection check exists. | #361; #1607 |
| Country built-in estimates and production-unit assumptions are unqualified | Source: `international/country_production.py:L22-L74; production/basin_production.py:L27-L49; production/alaska_production.py:L27-L39` at the state-branch source unless explicitly qualified. No revision-qualified input-unit check exists outside the repaired state loader; no detection check exists. | #1605 |

Open #431 records API-key exposure. #1271 remains open, but its missing-data caching repair is superseded by merged #1401 at this code pin; the fixed row records the detection tests. The remaining rows record source inspection and offline checks rather than asserted historical incidents.

## 7. Lessons log

| Date | Change reference | Lesson | Evidence | Pack change / shared-log reference |
| --- | --- | --- | --- | --- |
| 2026-10-15 | Initial pack | A terminal test's positivity assertion does not check switch timing or overlapping forecast consistency | [tests/unit/eia_us/test_basin_decline.py:L87-L98] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/basin_decline.py:L113-L129] | Sections 3, 5 and 6; #1604 |
| 2026-10-15 | Initial pack | Annual sums of rates require an explicit output quantity contract | [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/alaska_production.py:L83-L98] | Sections 2 and 6; #1605 |
| 2026-10-15 | Initial pack | A source-rate constant assertion is regression evidence rather than an effective-date check | [tests/unit/eia_us/test_us_fiscal.py:L21-L35] | Sections 3–5; #361 |
| 2026-10-24 | #1401 | After changing a code pin, re-resolve every cited excerpt and distinguish historical test counts from tests executed at the new pin | The response-validation regression adds 18 cases; scheduler and manifest line shifts also required resolution | Sections 2, 4, 6 and 10; retain repaired defects with their detection tests |
| 2026-10-29 | #1604 | Diagnose the exact fitted objective; a forecast transformation changes the question being measured | Injected optimizer results check observation times, fitted parameters, residuals and RMSE independently of terminal prediction | Sections 2–4 and 6; preserve this regression when changing the forecast method |
| 2026-11-03 | #1808 | Reject invalid quantities and repeated monthly keys before presenting annual totals; retain supplied unknowns | Fifteen new cases failed before the repair; the four focused files then passed 123 cases | Sections 2 and 4–6; keep the live-payload and partial-year limits explicit |

## 8. Ownership

Review contract: calculations quality manager; deputy role: maintainer; producing role: package contributor; clearance requires review by a provider other than the producer (AQG r0, section 11, Sign-off and independence).

Escalation contract: send unresolved unit, reference, tolerance or method classifications to the calculations quality manager; the maintainer coordinates cross-family work (AQG r0, sections 10–11, Family mapping and Sign-off and independence).

Status remains DRAFT; no clearance or completed independent review is asserted.

## 9. Dependencies and implementation overlap

### Runtime and integration boundaries

The member directly declares `worldenergydata-core`, NumPy, pandas and SciPy; live retrieval imports `requests` inside `_fetch_live` and raises a specific error if unavailable, although it is absent from the member's direct dependency list. [packages/worldenergydata-eia_us/pyproject.toml:L30-L36] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/client/eia_api.py:L274-L280]

Input collections are caller-supplied records, with in-memory mock series and country estimates available in code; the scheduler uses the separate `eia` ingestion implementation, and its output directory defaults to the `eia` data location. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/client/eia_api.py:L87-L102] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/international/country_production.py:L47-L74] [packages/worldenergydata-scheduler/src/worldenergydata/scheduler/jobs/eia_us_refresh.py:L26-L38] [packages/worldenergydata-scheduler/src/worldenergydata/scheduler/jobs/eia_us_refresh.py:L53-L69]

The production package's `EiaUsAdapter` expands its own table into synthetic rows. It preserves the routing label `eia_us` and row source `eia_us_mock`. Its output provides no evidence of measured production or loader coverage.

### Implementation-map inventory and counted-family audit

The [local map](implementation-map.json) and [method review](method-overlap.md) at
`fcf774ded3c4e6e4f8083f365cf82dbf9b6180f2` supersede the historical empty
inventory for this package. The review records the source comparison for
#1608 and the behaviour of the section 3 methods at that revision. Earlier pack examples
and failure sweeps retain their historical pins.

| Family in rank order | Package methods | Counted | Package search hits |
| --- | ---: | --- | ---: |
| Normalisation and aggregation | 27 | Yes | 13 |
| Retrieval and cache | 13 | Yes | 8 |
| Decline fitting, forecasting and diagnostics | 7 | Yes | 8 |
| Fiscal arithmetic | 4 | No | 5 |
| Production crosschecks | 2 | No | 2 |

The three largest families have 29 hits across methods, classes and module
references. All matched computations are listed. The local map contains 53
package definitions and 38 outside symbols, with source coordinates and
whole-file digests. The section 9 search found zero further unlisted second
implementations in the package. The separate digitalmodel registry at
`931c11a86ecd999467c9ce34e78aa9eebc7e92ad` has 19 families and zero matching
package paths. Its counted search remains inapplicable.

The regional loaders share checks but own their layouts and volume arithmetic.
DPR delegates loading and independently repeats the basin net-change addition.
The production rate selector, FDAS and the dashboard delegate to shared rate
functions. At the recorded revision, the EIA US equation, legacy dashboard
and country fitters computed their own rates. Both dashboard imports now
use the same analyzer. The [method review](method-overlap.md) explains the
historical classifications and how to reproduce them.

## 10. Coverage and open items

### Coverage index

Source read: all 13 Python files in the header package, including the five initializers; supporting package configuration and README were also read. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/__init__.py:L1-L20] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/__init__.py:L1-L1] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/basin_decline.py:L1-L229] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L1-L243] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/client/__init__.py:L1-L1] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/client/eia_api.py:L1-L316] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/international/__init__.py:L1-L1] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/international/country_production.py:L1-L145] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/__init__.py:L1-L1] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/alaska_production.py:L1-L112] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/basin_production.py:L1-L116] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/drilling_productivity.py:L1-L67] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/state_production.py:L1-L121] [packages/worldenergydata-eia_us/README.md:L1-L8] [packages/worldenergydata-eia_us/pyproject.toml:L1-L56]

Test index: `tests/unit/eia_us/test_{state_production,eia_api_client,eia_response_validation,basin_production,basin_decline,international_production,alaska_production,us_fiscal}.py` and `tests/benchmarks/test_eia_benchmarks.py`; section 4 gives the recount and execution record. [tests/unit/eia_us/test_eia_response_validation.py:L17-L65] [tests/unit/eia_us/test_state_production.py:L31-L139] [tests/unit/eia_us/test_eia_api_client.py:L19-L181] [tests/unit/eia_us/test_basin_production.py:L32-L138] [tests/unit/eia_us/test_basin_decline.py:L17-L183] [tests/unit/eia_us/test_international_production.py:L13-L104] [tests/unit/eia_us/test_alaska_production.py:L32-L118] [tests/unit/eia_us/test_us_fiscal.py:L21-L190] [tests/benchmarks/test_eia_benchmarks.py:L63-L76]

Revision-1 documentation discovery: 23 existing files under `docs/` name `eia_us` or `eia-us`; the module-relevant passages below were read; historical readiness claims were not promoted to current evidence, and full revalidation of unrelated historical content remains #349.

| Discovered document | Module-relevant passage / evidence |
| --- | --- |
| Package split architecture | [docs/adr/0001-domain-package-split.md:L47-L48] |
| Repository architecture | [docs/modules/repository-architecture.md:L100-L103] |
| Runtime timeout investigation plan | [docs/plans/2026-04-26-issue-353-diagnose-uv-scheduler-noop-timeouts.md:L18-L21] |
| Capability index reconciliation plan | [docs/plans/2026-04-27-issue-354-reconcile-capability-indexes.md:L68-L70] |
| EIA refresh plan | [docs/plans/2026-05-04-issue-266-eia-scheduler-operationalize.md:L8-L16] |
| Capability audit plan | [docs/plans/2026-05-04-issue-349-capability-inventory-audit.md:L20-L21] |
| Scheduler readiness plan | [docs/plans/2026-05-04-issue-351-scheduler-readiness-matrix.md:L35-L38] |
| Scheduler health plan | [docs/plans/2026-05-04-issue-360-scheduler-health.md:L35-L39] |
| Structure normalisation plan | [docs/plans/2026-05-08-issue-394-repo-structure-normalization.md:L68-L73] |
| Source refresh contract plan | [docs/plans/2026-06-09-issue-462-source-refresh-acceptance-contract.md:L146-L148] |
| Source refresh integration plan | [docs/plans/2026-07-05-issue-809-spain-cores-refresh-job.md:L47-L50] |
| Runtime timeout probe | [docs/reports/2026-04-26-issue-353-timeout-isolation-probe.md:L199-L202] |
| Capability matrix text | [docs/reports/2026-04-26-worldenergydata-capability-readiness-matrix.md:L130-L132] |
| Capability matrix data | [docs/reports/2026-04-26-worldenergydata-capability-readiness-matrix.yaml:L196-L219] |
| Data completeness summary | [docs/reports/2026-04-26-worldenergydata-data-completeness-scorecard.issue-comment.md:L18-L21] |
| Data completeness text | [docs/reports/2026-04-26-worldenergydata-data-completeness-scorecard.md:L97-L98] |
| Data completeness data | [docs/reports/2026-04-26-worldenergydata-data-completeness-scorecard.yaml:L133-L147] |
| Capability discovery summary | [docs/reports/2026-04-26-worldenergydata-overnight-capability-batch.md:L68-L70] |
| Scheduler commands | [docs/reports/2026-04-26-worldenergydata-scheduler-overnight-commands.md:L165-L166] |
| Scheduler runtime readiness | [docs/reports/2026-04-26-worldenergydata-scheduler-runtime-readiness.md:L189-L190] |
| Capability reconciliation assessment | [docs/reports/2026-04-27-plan-354-adversarial-review.md:L17-L19] |
| Freshness scorecard | [docs/reports/data-freshness-scorecard-2026-06-08.md:L8-L10] |
| Scheduler health snapshot | [docs/reports/scheduler-health-2026-W24.md:L12-L14] |

### Open work and unverified claims

The maintainer coordinates the following open work; each item has an assigned issue number.

| Item | Required follow-up / evidence | Tracking |
| --- | --- | --- |
| Decline derivation and terminal switch | [Independent synthetic review](decline-review.md) completed. Accuracy for producing basins and future operating conditions is not established. | #1604 |
| Source units and revision-qualified production provenance | State volume-series definitions and conversion are established; authenticated petroleum row-field and unit-label confirmation remains open. Live loads are expected to be rejected until that payload is confirmed; accepted labels have not been widened. Partial-year totals cover supplied rows only and expose no month-coverage column. Qualify regional rate aggregation and mock-country provenance separately. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/client/eia_api.py:L195-L214] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/state_production.py:L75-L175] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/alaska_production.py:L83-L98] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/international/country_production.py:L22-L74] | #1605; #462 |
| API key exposure, mode separation and remaining live coverage | Keep key values out of request URLs and emitted errors; separate mock/live cache entries, declare or document live dependencies, and add mocked-transport checks for status, spacing and pagination. Missing/non-list `response.data` rejection before caching is fixed by #1401 and covered by its response-validation tests; #1271 remains open with that repair superseded. Earlier fetch tests use mock/cache routes. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/client/eia_api.py:L238-L307] [tests/unit/eia_us/test_eia_api_client.py:L96-L164] [tests/unit/eia_us/test_eia_response_validation.py:L17-L65] | #431; #1606; #1271 (repair superseded by #1401) |
| Independent examples, uncovered summaries and zero-reference comparisons | Add a revision-qualified independent dataset/closed-form benchmark and direct `DrillingProductivityReport` tests; define a zero-reference contract and test zero/zero and nonzero/zero comparisons without substituting an implicit reference. Only synthetic hand probes cover the summaries here. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/drilling_productivity.py:L20-L67] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L232-L243] [tests/benchmarks/test_eia_benchmarks.py:L63-L76] | #1607 |
| Fiscal authority and citation sidecars | Resolve UNVERIFIED fiscal applicability: effective-date-qualified legal sources and per-result provenance; no current-law assertion is made. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L9-L30] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/analysis/us_fiscal.py:L39-L50] | #361 |
| Method inventory and synthetic adapter boundaries | Local review and counted-family search recorded in [section 9](#9-dependencies-and-implementation-overlap). External registry acceptance is not established. | #1608 |
| Discovery identifiers | Three source/test discovery files contain identifying text; use neutral fixture identifiers before public examples; no identifying strings or source-derived regional fixture values are reproduced here. [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/__init__.py:L6-L6] [packages/worldenergydata-eia_us/src/worldenergydata/eia_us/production/alaska_production.py:L19-L24] [tests/unit/eia_us/test_alaska_production.py:L13-L17] | #1609 |
| Packaging boundary | The existing member package-data glob includes `**/*.md`, which also matches this pack; wheel exclusion requires a separate packaging change, with no glob changed here. [packages/worldenergydata-eia_us/pyproject.toml:L50-L56] | #529 |
| Historical documentation / readiness | Reconcile the manifest's `stable` declaration with alpha packaging and source-evidence limits; older module paths and scheduler naming require current evidence, not copied readiness assertions. [module-manifest.yaml:L221-L237] [packages/worldenergydata-eia_us/pyproject.toml:L7-L19] [docs/reports/2026-04-26-worldenergydata-capability-readiness-matrix.yaml:L196-L219] | #349; historical #354 (closed); #462 |

The calculation-citation contract was readable; no licensed standard was opened and no licensed clause text or tabulated standard value is reproduced. External fiscal verification, live data acquisition and wheel-content verification remain outside this offline record.

### Continual improvement

Refresh the inventory from a main revision after the dashboard changes land.
