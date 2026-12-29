# Source Refresh Acceptance Criteria

This contract defines when a worldenergydata source can be treated as ready for periodic refresh work. It separates source-data vintage from local repository refresh evidence so agents do not mistake metadata timestamps, file modification times, or scheduler success timestamps for the newest date inside a dataset.

## Contract Artifacts

- Machine-readable contract: `data/source-refresh-acceptance-contract.json`
- Validator: `scripts/audit/validate_source_refresh_contract.py`
- Readiness summary skill: `.claude/skills/worldenergydata-source-readiness/SKILL.md`

Run the validator from the repository root:

```bash
python scripts/audit/validate_source_refresh_contract.py
```

## Required Row Fields

Each high-value source row must include:

| Field | Meaning |
|---|---|
| `module_id` | Canonical source group in the freshness contract. |
| `materialized_module_id` | Repo-local module directory that stores the data when different from `module_id`. |
| `aliases` | Known alternate module names agents may encounter. |
| `display_name` | Human-facing source group name. |
| `source_authority` | Primary public authority or maintainer. |
| `source_url_or_api` | Public source, API, or local source registry path. |
| `source_data_latest_date` | Newest accepted business/source-data date, or JSON `null` if not inspected. |
| `source_data_latest_date_basis` | How `source_data_latest_date` was proven. |
| `source_data_latest_date_unknown_reason` | Required reason when source-data date is `null`. |
| `last_successful_refresh` | Last known local refresh/proof timestamp. |
| `last_successful_refresh_basis` | Clock that produced `last_successful_refresh`. |
| `data_location` | Repo-local data path expected for the source. |
| `external_data_root_required` | Whether accepted data can exist only outside the repo. |
| `scheduler_job` | Scheduler job name or `none`. |
| `scheduler_output_dir` | Exact configured scheduler output directory. |
| `refresh_command` | Command agents should use when refresh is authorized. |
| `record_count` | Accepted row count when known. |
| `artifact_count` | Dataset/artifact count when known. |
| `refresh_cadence` | Expected refresh interval or `manual`/`reference`. |
| `freshness_grace_days` | Maximum allowed scheduler-manifest age for `fresh`. |
| `freshness_status` | Contract freshness lane. |
| `completeness_status` | Contract completeness lane. |
| `credential_requirement` | Credential, portal, or manual-download requirement. |
| `blocker_issue` | `none`, `#NNN`, or a GitHub issue URL. |
| `downstream_consumers` | Workflows or reports that depend on the source. |

## Freshness Status

Allowed `freshness_status` values:

- `fresh`: successful scheduler/source proof exists within cadence.
- `stale`: data exists but freshness proof is outside cadence or absent.
- `missing`: source is configured or expected but no accepted data/proof exists.
- `blocked`: refresh cannot pass until a named issue or external requirement is resolved.
- `unknown`: data exists but source-data vintage has not been proven.
- `reference_data`: static/reference asset where periodic refresh is not expected.
- `not_applicable`: infrastructure or non-data-product row.

## Completeness Status

Allowed `completeness_status` values:

- `full`
- `sample`
- `empty`
- `missing`
- `runtime_fetched`
- `reference_data`
- `blocked`
- `unknown`
- `not_applicable`

Completeness is not freshness. A source may be `full` and still have `freshness_status: "unknown"` until source vintage or scheduler proof is accepted.

## Scorecard Mapping

Current scorecard values are compatibility inputs, not the final acceptance vocabulary.

| Scorecard freshness | Scorecard catalog | Contract freshness | Contract completeness |
|---|---|---|---|
| `empty` | `empty` | `missing` | `empty` |
| `full` | `full` | `unknown` until source vintage or scheduler proof proves freshness | `full` |
| `missing` | `not_applicable` | `not_applicable` | `not_applicable` |
| `missing` | `runtime_fetched` | `missing` | `runtime_fetched` |
| `not_applicable` | `not_applicable` | `not_applicable` | `not_applicable` |
| `reference_data` | `reference_data` | `reference_data` | `reference_data` |
| `sample` | `sample` | `stale` until successful scheduler/source proof proves freshness | `sample` |
| `unknown` | `unknown` | `unknown` | `unknown` |
| `fresh` | any allowed value | `fresh` only if scheduler/source proof also passes | mapped from `catalog_status` |
| `stale` | any allowed value | `stale` | mapped from `catalog_status` |

Future non-wildcard scorecard pairs must be added to `scorecard_pair_mapping` before they can pass validation.

## Source-Date Rules

`source_data_latest_date` is the newest accepted date from the source dataset itself. It may use only these basis values when non-null:

- `dataset_field`
- `source_api_metadata`
- `source_publication_date`
- `source_version`

It must not use local evidence clocks:

- `metadata_refresh`
- `newest_file_modified`
- `scheduler_success`
- `manifest_timestamp`

If the source-data latest date is unknown, use JSON `null`, `source_data_latest_date_basis: "unknown"`, and a non-empty `source_data_latest_date_unknown_reason`.

## Scheduler Rule

Scheduler-backed sources must name a job from `config/scheduler/scheduler_config.yml`, and `scheduler_output_dir` must exactly match the configured job `output_dir`.

A scheduler-backed source may be marked `fresh` only when:

- `manifest.json` exists at the configured output directory.
- `status` is `success`.
- `last_success_ts` is parseable.
- Manifest age is within `freshness_grace_days`.

Missing, failed, or stale manifests must not be represented as `fresh`.

Refreshed data is normally kept outside git, so a checkout has no manifest and
such a source stays `stale` in the contract, however recent the run. Its row then
records the run in `last_successful_refresh` and `record_count`, and the newest
date read from the data in `source_data_latest_date`. To count those runs in the
scorecard, name the folder the jobs wrote to:

```bash
python scripts/audit/data_freshness_scorecard.py --data-root "$WORLDENERGYDATA_DATA_DIR"
```

The scorecard describes its `report_date`. It is not updated by later runs.

A non-scheduler source may be marked `fresh` only when it has an accepted source-data date, a documented refresh/proof timestamp, and that proof is within `freshness_grace_days`.

## Static And Blocked Sources

Use `reference_data` only for static reference assets where periodic refresh is not expected. Use `blocked` when a source has a known issue, external portal requirement, endpoint failure, or manual step that prevents normal periodic refresh. Blocked rows must carry `blocker_issue` when the blocker is tracked.

## International Chain Reconciliation

Completed reference-chain implementation is separate from materialized data and
accepted source vintage. The dated
[international reconciliation](international-source-reconciliation.md) compares
country capabilities, issue states, scheduler configuration and storage evidence.
Its register is `data/international-source-reconciliation.json`; the offline
comparison is `scripts/audit/reconcile_international_sources.py`.

Directory or manifest presence alone does not establish freshness. Historical
external-cache observations stay historical until explicitly re-observed. A
closed endpoint repair must not remain an active blocker, and a closed chain
issue must not be treated as proof that a scheduled refresh ran. External source
requirements without an open implementation issue may use `blocker_issue: none`
with a documented `refresh_blocker_reason`.

## Acceptance Checklist

A source summary is acceptable when:

- It includes every required row field.
- It reports data location and scheduler output location together.
- It distinguishes source-data vintage from refresh/proof timestamps.
- It maps scorecard freshness/completeness through the contract mapping.
- It does not mark scheduler-backed data `fresh` without a successful in-cadence manifest.
- It names blockers instead of collapsing them into `missing`.

## Deterministic Generator Input Integrity

A generator that emits input-hash manifests shall enumerate its complete input
set before the first semantic read. `worldenergydata.common.input_snapshot.freeze_inputs`
shall capture those paths, freeze their bytes, and calculate SHA-256 fingerprints
before rendering begins. Input identities and paths are supplied by the caller;
files added outside that frozen set are not discovered during rendering.

Every semantic read must use the frozen bytes. Pass external binary fingerprints
to `expected_sha256` when known in advance. The helper rejects unknown identities
and mismatches before yielding any bytes. If a local manifest supplies the pins,
freeze it with the binaries and read the pins from that snapshot. Check **all**
required pins against the initial SHA-256 values before opening the first
workbook or extracting the first archive. Reject missing or mismatched pins.
For example, the BOEM lease builder enumerates the ZIPs from the retrieval
layout and checks every filename, digest and size against the frozen manifest.

All outputs shall be rendered within the context. On successful exit, every
captured input is read in 1 MiB chunks and hashed again. Changed or unavailable
inputs fail the build. Publication shall occur only after successful exit; manifest input hashes
shall come from the initial frozen snapshot. Two equal endpoint hashes do not
establish that a live file remained unchanged throughout rendering; frozen bytes
keep the rendered input basis fixed even if a file changes and is restored.

The snapshot holds all inputs in memory. Closing revalidation needs one
additional read buffer and runs only when rendering finishes normally.
The result exposes read-only `bytes`, `sha256` and `size` mappings; `size` records
the frozen byte length, and `algorithm` is `"sha256"`.

Integrity failures raise `InputIntegrityError`, a `ValueError` subclass carrying
`reason` and `identity`. Reason codes are `unreadable`, `unknown-identity`,
`pin-mismatch`, `changed` and `unavailable`. Pins shall contain exactly 64
hexadecimal characters, without whitespace or a prefix. Upper and mixed case
are accepted; returned digests remain lower-case. Malformed pins fail with
`pin-mismatch`.

### Private staging and output snapshots

`worldenergydata.common.artifact_snapshot.build_artifacts` combines input freezing
with private staging for a caller-declared output set. The renderer receives only
`FrozenInputs` and `StagedOutputs`; every semantic input read shall use the frozen
bytes. `stage.write(identity, data)` writes immutable bytes to the private area
and seals their SHA-256 immediately. Each declared output must be written exactly
once. Undeclared, duplicate, missing, unavailable, nonregular or changed outputs
fail the build. Identities are opaque keys and are never used as file paths.

After rendering, the helper first revalidates all input paths, then reads and
validates every staged output against its sealed digest. It returns an immutable
`ArtifactSnapshot` containing the frozen inputs and the validated output `bytes`,
`sha256` and `size` mappings. The hash and returned bytes come from the same read
buffer. Staging is removed on success or failure. `staging_parent` can select the
temporary storage location; otherwise the configured temporary directory is used.

A manifest can serialize `inputs.sha256` and `stage.sha256` before writing itself.
It shall not embed its own digest. Publish only `result.bytes` after the helper
returns successfully; never reopen staging files for publication. This removes a
second output read between validation and use. Renderers shall not write canonical
paths. With that contract, integrity failures preserve existing canonical outputs
byte-for-byte and leave absent outputs absent.

The helper does not publish, implement multi-file atomic replacement or roll back
publication I/O failures. Callers own those controls. It is a cooperative integrity
guard, not a sandbox for hostile renderers or concurrent processes with access to
private staging. Input and output snapshots reside in memory; large binary
pipelines require a separate storage strategy. Endpoint checks cannot detect a
change restored to identical bytes, but the returned byte basis stays fixed.

The hash definition and the independent ASCII `abc` test vector come from
[RFC 6234 (2011), sections 6 and 8.5](https://www.rfc-editor.org/rfc/rfc6234.html).
There are no engineering coefficients, tolerances or acceptance thresholds in
this helper: equality of byte fingerprints is required by the integrity contract.

### Producer identity

Snapshot hashes establish input identity, not authenticated producer provenance.
A hash dictionary controlled by the same pull request is not producer provenance.
The declared producer must exist on the published artifact ancestry and contain
the exact executable Git blobs used by the build. Normal generation shall fail
closed when that cannot be proven and shall never fetch history implicitly.

For shallow checkouts, CI or test orchestration must hydrate the exact artifact
head ancestry from the configured trusted origin, then prove the producer exists,
is an ancestor and has matching executable blobs. An unsigned hash attestation
cannot substitute for those checks. The producer must remain reachable after
squash merges, rebases and source-branch deletion. Commit the code first.
Pin a durable commit containing that code in a later artifact change. This
avoids a cycle where the manifest would need to contain its own commit ID.

Use `worldenergydata.common.manifest_producer.verified_producer` at the start
of rendering in a checkout of the trusted artifact head. Supply a full 40-hex
commit ID. The helper checks ancestry against local `HEAD` and compares each
declared Git blob with its frozen bytes. It returns the pinned commit and
executable SHA-256 values sorted by path. A later artifact-only commit leaves
this record unchanged.

Include the builder and every executable helper in the snapshot under their
repository-relative POSIX paths so closing revalidation covers code and data.

```python
import json

from worldenergydata.common.artifact_snapshot import build_artifacts, publish_artifacts
from worldenergydata.common.manifest_producer import verified_producer

executable_paths = ("scripts/build.py", "scripts/helper.py")
input_paths = {name: root / name for name in executable_paths}
input_paths["source"] = root / "source.csv"


def render(inputs, stage):
    producer = verified_producer(root, producer_commit, inputs, executable_paths)
    stage.write("report", inputs.bytes["source"].upper())
    manifest = {
        "producer": producer,
        "inputs": dict(inputs.sha256),
        "outputs": dict(stage.sha256),
    }
    stage.write("manifest", json.dumps(manifest, sort_keys=True).encode())


result = build_artifacts(input_paths, ("report", "manifest"), render)
publish_artifacts(
    result, {"report": root / "report.csv", "manifest": root / "manifest.json"}
)
```

### Publishing a validated snapshot

`worldenergydata.common.artifact_snapshot.publish_artifacts(snapshot, destinations)`
is the shared publication step. `destinations` must name exactly the snapshot's
output identities. It writes each validated buffer beside its canonical path,
then replaces the targets in turn; if any write or replacement fails, already
replaced targets are restored from backups (or removed if they were new), so a
failed publication leaves the canonical outputs byte-for-byte as they were.
Existing file modes are kept. It does not guard against concurrent writers of
the same canonical paths.

### Generator migration inventory

Read on 19 Dec 2026 (main at `6479ad5`): code that reads local input files and
publishes a digest of them in a manifest, sidecar or report. Code that hashes
only downloads, its own outputs or caller-supplied digests is left out. Paths
are relative to the package `src/worldenergydata/` directory or the repository.

**On the shared helpers**

| Entry point | Note |
| --- | --- |
| `underwriting/evidence_bundle.py` | `freeze_inputs`; writes into a fresh directory after the closing check |
| `hse/report_index.py` `run` | Migrated in #1048 follow-up: `build_artifacts` + `publish_artifacts`; listing month rechecked against frozen bytes |
| `safety_analysis/equipment/table.py` `build_outputs` (CLI `build`) | Migrated in #1048 follow-up: recorded digests checked before any parse; table and summary staged |
| `scripts/bsee/build_well_status_snapshot.py` `build` | Migrated in #1048 follow-up: archive and manifest frozen; archive digest matched to the manifest before the archive is opened; CSV and sidecar staged and published together |
| `scripts/bsee/build_field_reserves_snapshot.py` `build` | Migrated in #1048 follow-up: archive and manifest frozen; digest matched before parsing; CSV and sidecar staged and published together |
| `scripts/bsee/build_lease_history_snapshot.py` `build` | Freezes the manifest and all required ZIPs before parsing. Verifies the full set before extraction and publishes the members and sidecar together after revalidation. |
| `bsee/analysis/directional_survey_validation.py` `build_record`, `write_record` | Migrated in #1048 follow-up: the five retained inputs and both pinned method files frozen; recorded digests are those of the parsed bytes; the record JSON is staged and published after the closing check |
| `ukcs/ukcs.py` `Ukcs.build_facts`, `Ukcs.router` | Migrated in #1048 follow-up: the offline CSV or every retained NSTA cache file frozen after retrieval; `raw_sha256` digests are those of the parsed bytes; report and facts staged and published together after the closing check |
| `scripts/eia/build_weekly_snapshot.py` `build` | Migrated in #1048 follow-up: both bulk files frozen; tables, `source_sha256`, `source_size_bytes` and `released_at` come from the parsed bytes; CSVs and sidecar staged and published together after the closing check |
| `cost/scope_crosscheck_mcp.py` `build_snapshot` | Migrated in #1048 follow-up: the six CSVs, the cost index table and the reference-series manifest frozen; copies, row counts, dates and digests come from the frozen bytes; CSVs and `snapshot.json` staged and published together after the closing check |
| `cost/project_field_crosswalk.py` `build_manifest`, `validate_repository` | Migrated in #1048 follow-up: every candidate input, the held manifest and the candidate crosswalk frozen; parsing and digests read one private copy of those bytes; live inputs rehashed on exit |
| `texas_rrc/operators/io.py` `load_operator_inputs` | Migrated in #1048 follow-up: the production and wells files frozen; tables and recorded `sha256` come from the parsed bytes; both files rehashed after parsing. `write_operator_registry` still digests its outputs by re-reading them |
| `analysis/small_operator_screen/__main__.py` `main` | Migrated in #1048 follow-up: `--input` and each `--ogor-csv` frozen; `input_sha256` is the SHA-256 of their frozen bytes concatenated in order without a separator, and the screen parses those bytes; output and report staged and published together after the closing check. `onepager.py` keeps its own digest |

**Own frozen snapshot and staging** (move to the shared helpers without changing output bytes)

- `cost/timeseries/evidence_pack.py` with `scripts/cost/build_big_foot_cost_map.py`
  checks executable blobs locally. Move the test-only ancestry check into
  generation with `verified_producer` when migrating the pack. Pin the merged
  producer in a later artifact change to preserve the v1 manifest contract.

**Before/after hash check, but rendering re-reads the live files**

- `lower_tertiary/life_to_date.py` `build`
- `cost/benchmarks.py` `write_benchmarks`
- `cost/escalation.py` `build_projects` (staged)
- `cost/monthly_refresh.py` `prepare` (staged, locked publication)
- `cost/workbook_reconciliation/` curated CSV inputs
- `scripts/ingest/bsee_binary_ingest.py` (staged)
- `field_development/development_comparison.py`

**Inputs hashed by a separate read with no closing check** (first to migrate)

- `bsee/analysis/drilling_refresh.py` `analyse`
- `hse/public_refresh.py` `analyze`
- `hse/importers/offshore_importer.py` `export` (SQLite content digest)
- `lower_tertiary/comprehensive_report.py` `write_manifest`
- `texas_rrc/pressure_observations/sources.py` (staged)
- `analysis/onshore_join_readiness.py`; `analysis/small_operator_screen/onepager.py`
- `modules/state_regulators/kansas_kgs/pipeline.py`; `workflow_api/bsee_pilot.py`
- `scripts/bsee/`: `build_dca_sample.py` (sources.json),
  `build_pipeline_screening.py`, `fetch_borehole_status.py`,
  `fetch_leases.py --from-saved`, `fetch_sands_atlas.py`
- `scripts/economics/bp_gulf/extract.py`; `scripts/eda/report.py`
- `scripts/hf_export/publish_explorer_refresh_to_hf.py`
- `scripts/lower_tertiary/`: `build_dc_republication_audit.py`, `build_phase_norms.py`,
  `collect_life_to_date.py`, `run_parametric_economics.py`
- `scripts/reporting/build_completion_intervention.py`; `scripts/reporting/build_wenergymix_report.py`

**Hash the same buffer they parse; outputs written directly without a closing check**

- `australia/metadata/nopta_wells.py`; `bsee/analysis/intervention/insight_workflow.py`;
  `bsee/analysis/well_access_calibration/workflow.py`; `lower_tertiary/wti_prices.py`
- `cost/timeseries/portfolio_trace.py` with `publication_evidence.py`
- `texas_rrc/operator_screen/` (hashes the parsed bundle, not the file bytes)
- `energy_mix/irena.py`; `field_development/atl24_metadata.py`; `underwriting/diligence.py`
- `scripts/audit/check_capability_inventory.py`; `scripts/bsee/rebuild_well_data.py`; `scripts/cost/build_capex_estimator_report.py`;
  `scripts/demo/_riser_config.py`, `_riser_results.py`; `scripts/field_atlas/build_leases_sidecar.py`;
  `scripts/field_development/integrate_angola_catalog.py`;
  `scripts/hf_export/build_explorer_results_bundle.py`, `build_field_development_dataset.py`;
  `scripts/hse/build_safety_alert_index.py`; `scripts/wind/build_uswtdb_geojson.py`, `refresh_uswtdb.py`

**Republish download-time or pinned digests** (decide per case whether they count)

- `texas_rrc/production_atlas/io.py`; `colorado_ecmc/pipeline.py`, `facility_detail_pipeline.py`;
  `oklahoma_occ/pipeline.py`; `safety_analysis/equipment/phmsa_files.py` `find_sources`
- `scripts/bsee/build_jackup_activity.py`; `scripts/metocean/scope_sources.py`;
  `scripts/marine_safety/incident_inputs.py`; `scripts/eia/refresh_prices.py`;
  `scripts/cost/refresh_abex.py`; `scripts/hf_export/publish_dc_days_to_hf.py`

Two digests are not plain file digests: `analysis/small_operator_screen/__main__.py`
concatenates input bytes without a separator (basis stated in its row above), and
`texas_rrc/operator_screen/` hashes a canonical JSON of parsed input, which still
needs a stated basis when migrated.
