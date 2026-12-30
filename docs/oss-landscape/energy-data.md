# Open-source landscape: energy data (batch c138, 22 Dec 2026)

**Answer first.**

1. **ADD DuckDB** as an optional SQL/analytics backend for the BSEE pipelines (wells, production, leases).
   Pilot: on the tracked BSEE borehole file (57,533 boreholes with a status code), DuckDB reproduces our
   PA/TA abandon context exactly (59.8 %, 34,378 PA/TA) and the status-code counts exactly, in about
   one third of the time (0.07 s against 0.22 to 0.26 s).
2. **ADD pandera** for frame-level schema checks at loader boundaries. It complements the per-row pydantic
   models we already have. A four-column smoke schema checked all 57,533 well rows in 0.33 s. It also showed
   that a lat/long range check has to depend on `REGION_CODE`: all 1,932 out-of-box rows are Pacific,
   Alaska or Atlantic wells, not errors.
3. **ADD petbox-dca** as an optional reference implementation to cross-check our Arps decline curves
   (`worldenergydata.production.forecast`). It would not replace them.

No published number changes. None of the three becomes a required dependency.

## 1. What this repo already does in the domain

- `packages/worldenergydata-bsee`: BSEE and BOEM loaders and fetchers for production (`data/loaders/production`,
  `data/sources/zip/production_data.py`, from OGOR-A zips stored as pickled `.bin` frames), wells and boreholes
  (`borehole_status*.py`, `data/loaders/well`), leases (`lease_fetch.py`, `boem_lease_*.py`), field reserves
  (`fieldreserves_*`), platforms, pipelines, deepwater structures, APD/WAR, and paleo wells.
- `bsee/data/schemas/*.py`: per-row **pydantic** models (platform, pipeline, rig fleet, deepwater structure).
  There is no frame-level schema check.
- `bsee/sql/*.sql`: legacy PostgreSQL queries (`bsee.output_production_summary`). Nothing in CI runs them.
- `packages/worldenergydata-bsee/.../hse`: BSEE incident analysis. `safety_analysis`, `marine_safety` and
  `pipeline_safety` handle the other incident sources.
- `packages/worldenergydata-eia` and `eia_us`: our own EIA API v2 client (`client.py`, paging and retry),
  bulk files and weekly series ingestion.
- `packages/worldenergydata-cost`, `economics`, `fdas`: cost observations, NPV, IRR and MIRR, field economics.
- `packages/worldenergydata-production`: a unified production store, Arps decline forecasting and a SODIR adapter.
- `packages/worldenergydata-lng_terminals`, `subsea`, `vessel_fleet`: LNG and offshore asset tables (Parquet through pyarrow).
- Tracked public data: `data/modules/bsee/current/wells/well_data.csv` (57,533 rows) and curated cost and HSE CSVs.
- Tests live under `tests/unit/<module>/` with small fixtures (`tests/fixtures/bsee/production_data.*`).
- The repo has no use of duckdb, polars, pandera, lasio, dlisio or segyio. `docs/petrophysics.md` holds only a link.
- Stack: pandas, pyarrow and pydantic. We wrote all the data access ourselves.

## 2. Candidates

Activity counts PyPI releases from 22 Jun to 22 Dec 2026, read from the PyPI JSON API on 22 Dec 2026.
I could not read GitHub star and commit counts: this sandbox blocks the GitHub API for repositories
outside this one. Those cells say *n/v* (not verified) and should be filled in before a final decision.

| Candidate | URL | Licence (SPDX) | Latest release | Releases in 6 mo | Language / API | Would plug in as | Replaces or adds |
|---|---|---|---|---|---|---|---|
| DuckDB | https://github.com/duckdb/duckdb (Python: duckdb/duckdb-python) | MIT | 2.0.1 (2026-11-20) | 87 (incl. dev builds) | C++, Python DB-API and SQL over CSV/Parquet | optional extra `[sql]` plus an adapter | the Postgres-only `bsee/sql`, and ad hoc pandas group-bys over large files |
| pandera | https://github.com/pandera-dev/pandera | MIT | 0.37.1 (2026-12-17) | 9 | Python, pandas/polars schema classes | optional extra `[validate]`, schemas beside the pydantic models | adds frame-level checks: dtypes, uniqueness, ranges, cross-column rules |
| petbox-dca | https://github.com/petbox-dev/dca | MIT | 2.3.1 (2026-10-13) | 4 | Python, numpy decline models (Arps, MH, PLE, SEPD, THM) | optional cross-check in tests | adds an independent check of our Arps code |
| polars | https://github.com/pola-rs/polars | MIT | 2.2.0 (2026-11-24) | 13 | Rust, Python DataFrame | not now | would replace pandas, which is a very large change |
| narwhals | https://github.com/narwhals-dev/narwhals | MIT | 2.31.0 (2026-12-08) | 10 | Python, a layer over pandas and polars | not now | only worth it if polars comes in |
| dataframely | https://github.com/quantco/dataframely | BSD-3-Clause (per repo; PyPI field empty, *n/v*) | 3.1.4 (2026-12-03) | 11 | Python, polars-only validation | not now | pandera covers pandas, which we use |
| great-expectations | https://github.com/great-expectations/great_expectations | Apache-2.0 | 1.25.0 (2026-11-12) | 12 | Python, a validation platform | not now | heavy (contexts, stores) for a library |
| frictionless | https://github.com/frictionlessdata/frictionless-py | MIT | 5.21.0 (2026-10-15) | 5 | Python, Data Package and Table Schema | possibly for published datasets | could carry the source, licence and retrieval date of the datasets we publish |
| lasio | https://github.com/kinverarity1/lasio | MIT | 0.34 (2026-11-18) | 1 | Python, LAS 1.2/2.0 reader and writer | adapter once we take well logs | adds LAS reading; no pipeline reads logs today |
| dlisio (Equinor) | https://github.com/equinor/dlisio | LGPL-3.0 | 1.0.5 (2026-11-06) | 1 | C++, Python DLIS/LIS reader | dependency only, never vendored | adds DLIS reading; no current use |
| segyio (Equinor) | https://github.com/equinor/segyio | LGPL-3.0-or-later | 1.9.16 (2026-12-04) | 4 | C, Python SEG-Y I/O | none | seismic is out of scope |
| welly | https://github.com/agile-geoscience/welly | Apache-2.0 | 0.5.2 (2022-02-28) | 0 | Python, well objects on lasio | none | stale since 2022 |
| wellpathpy | https://github.com/Zabamund/wellpathpy | LGPL-3.0 | 0.5.2 (2025-02-08) | 0 | Python, deviation surveys | dependency only | we have our own directional survey code |
| osdu-api | https://community.opengroup.org/osdu | Apache-2.0 | 1.2.4 (2026-09-25) | 3 | Python client for OSDU services | none | needs an OSDU deployment and credentials, not public data |
| python-eia | https://github.com/datons/python-eia | MIT | 0.3.2 (2026-06-17) | 0 | Python, EIA v2 | none | ours already covers v2 with ingestion and tests |
| myEIA | https://github.com/philsv/myeia | MIT | 0.4.8 (2025-05-16) | 0 | Python, EIA v2 | none | same as above; quieter |
| eiapy / eia-python / pyEIA | PyPI | MIT / BSD / BSD-3-Clause-LBNL | 2018 to 2022 | 0 | Python, EIA v1 or v2 | none | stale |
| PUDL (Catalyst) | https://github.com/catalyst-cooperative/pudl | MIT | 2025.12.1 (2025-12-13) | 0 on PyPI (they publish data nightly) | Python, Parquet/SQLite outputs | read their published Parquet | power-sector EIA and FERC; little oil and gas overlap |
| gridstatus | https://github.com/gridstatus/gridstatus | BSD-3-Clause | 0.37.0 (2026-10-23) | 1 | Python, ISO electricity data | none | electricity, out of scope |
| BSEE / BOEM Python clients | searched PyPI (`bsee`, `pybsee`, `boem`) and the web | — | — | — | — | — | **none exists.** Our loaders are the only open option, so there is nothing to adopt |

## 3. Scores

Each score runs from 1 (poor) to 5 (good). For effort, 5 means least effort. The licence score follows the
repo rule: MIT, BSD, Apache-2.0 or MPL is fine as a dependency; LGPL is fine as a dependency only; GPL and
AGPL are never vendored.

| Candidate | Fit | Maturity | Licence | Validation | Effort | Total | Verdict |
|---|---|---|---|---|---|---|---|
| DuckDB | 5 | 5 | 5 | 5 (pilot parity on real BSEE data) | 4 | **24** | **ADD** |
| pandera | 5 | 4 | 5 | 4 (smoke check on real BSEE data) | 4 | **22** | **ADD** |
| petbox-dca | 4 | 4 | 5 | 3 (its own analytical tests; not piloted here) | 4 | **20** | **ADD** |
| frictionless | 3 | 4 | 5 | 2 | 3 | 17 | WATCH |
| polars | 3 | 5 | 5 | 2 | 1 | 16 | WATCH |
| lasio | 2 | 4 | 5 | 3 | 4 | 18 | WATCH (until a well-log source arrives) |
| dlisio | 2 | 4 | 3 | 3 | 3 | 15 | WATCH |
| narwhals | 2 | 4 | 5 | 2 | 3 | 16 | WATCH |
| dataframely | 2 | 3 | 4 | 2 | 3 | 14 | WATCH |
| great-expectations | 3 | 5 | 5 | 2 | 1 | 16 | SKIP (pandera fits a library better) |
| osdu-api | 1 | 3 | 5 | 1 | 1 | 11 | SKIP (not public data) |
| python-eia / myEIA | 2 | 2 | 5 | 2 | 3 | 14 | SKIP (ours is ahead) |
| PUDL | 2 | 5 | 5 | 4 | 2 | 18 | WATCH (only if power-sector gas burn data is needed) |
| segyio | 1 | 5 | 3 | 4 | 3 | 16 | SKIP (out of scope) |
| welly | 2 | 1 | 5 | 2 | 3 | 13 | SKIP (stale) |
| wellpathpy | 2 | 2 | 3 | 2 | 3 | 12 | SKIP |
| gridstatus | 1 | 4 | 5 | 3 | 3 | 16 | SKIP (electricity) |

Nothing earned **ADOPT**, which would mean replacing our own code. Our BSEE, BOEM and EIA access has no open
equivalent, and the generic tools are best added beside our code, not swapped in.

## 4. Pilot: DuckDB on two BSEE well pipelines

Run `uv run --with duckdb python scripts/oss_pilots/duckdb_bsee_wells.py --repeat 5`.
In `tests/unit/oss_pilots/test_duckdb_bsee_wells_pilot.py`, only SQL comparisons require DuckDB.
Input: `data/modules/bsee/current/wells/well_data.csv` from the public-domain
[BSEE Borehole dataset](https://www.data.bsee.gov/Main/Well.aspx). The pilot includes all regions.
Setup: DuckDB 2.0.1, Python 3.12, a 4-vCPU sandbox, best of 5 runs.

| Pipeline | Metric | Ours | DuckDB | Match | Time, ours (s) | Time, DuckDB (s) |
|---|---|---|---|---|---|---|
| `phase_norms.compute_abandon_context` (csv.DictReader) | PA/TA share | 59.8 % | 59.8 % | yes | 0.221 | 0.071 |
| same | boreholes with a status code | 57,533 | 57,533 | yes | | |
| same | PA/TA boreholes | 34,378 | 34,378 | yes | | |
| Status-code counts (pandas `read_csv` + `value_counts`) | 10 codes, 57,533 rows | identical dict | identical dict | yes | 0.258 | 0.071 |

To check the mixed-region fixture with DuckDB installed, run
`python -m pytest -v tests/unit/oss_pilots/test_duckdb_bsee_wells_pilot.py -k "abandon_context or status_counts"`.
Both SQL comparisons passed with DuckDB 2.0.1. After trimming whitespace and excluding one blank status,
DuckDB and pandas counted 3 PA, 1 TA, 1 COM and 1 ST. Including the Pacific TA gives
(3 + 1) / 6 × 100 = 66.7% to one decimal place, matching `compute_abandon_context`.

The published abandon page (`reports/lower_tertiary/lifecycle/norms/abandon.html`) labels its result
as Gulf-only (33,688 of 57,278, or 58.8 %). It uses an earlier snapshot. Both engines agree on the
current file, and the pilot does not rebuild the page. Whether to refresh the page is a separate decision.

Pandera smoke check (scratch, not committed): a schema with a 12-digit unique API number, water depth from
0 to 12,000 ft and a GoM lat/long box validated 57,533 rows in 0.33 s. It flagged 1,926 latitudes and 1,932
longitudes outside the box. Every one belongs to `REGION_CODE` P, A or Y (Pacific, Alaska, Atlantic), so
the real schema needs region-conditional checks. That is the kind of rule the per-row pydantic models do not express.

## 5. Recommendation and risks

- **DuckDB (ADD).** Add an optional extra (`worldenergydata-bsee[sql]`) and one adapter that runs our
  `bsee/sql` queries against the Parquet or CSV tables. Later, store production as Parquet instead of pickled
  `.bin` so that DuckDB and pandas read the same files.
  Risks: a frequent release cadence (pin `<3`); SQL logic sitting beside pandas logic could drift, so each
  query needs a parity test against the pandas path (as in this pilot); a native wheel on every platform we support.
- **pandera (ADD).** Start with the BSEE well and production frames at the loader boundary, in report mode
  (log, do not raise) before turning on raising.
  Risks: the API still changes before 1.0 (the `pandera.pandas` namespace move); a second schema system
  beside pydantic, so keep one definition per table.
- **petbox-dca (ADD).** Use it in tests only: fit the same series with our Arps code and with petbox, and
  assert that EUR agrees within a stated tolerance.
  Risks: a small maintainer group; it parameterises some models differently, so map the parameters explicitly.
- **WATCH list.** Revisit lasio and dlisio when a public well-log source (for example SODIR or NLOG) enters
  scope. Revisit polars and narwhals if a pipeline outgrows pandas. Revisit frictionless when the published-dataset
  cards need a machine-readable licence and source block.

Sources include the PyPI JSON API for each package (read 22 Dec 2026), the project repositories linked above
and the BSEE Borehole dataset linked in section 4. Production ingestion uses BSEE
[OGOR-A](https://www.data.bsee.gov/Main/OGOR-A.aspx).
