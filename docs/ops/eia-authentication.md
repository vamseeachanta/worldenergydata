# Scheduler credentials

## EIA US module

The EIA API v2 endpoints used by `eia_us_refresh` require an API key.
Register for a free key at [EIA Open Data](https://www.eia.gov/opendata/).
EIA documents the `api_key` request parameter in its
[API documentation](https://www.eia.gov/opendata/documentation.php).

Supply `EIA_API_KEY` in the environment of the scheduler process. An exported
variable in an interactive shell does not configure a separate scheduled service.
The scheduler does not load a `.env` file automatically. Both credential sources
are stripped of surrounding whitespace. A non-blank `api_key` setting in the job
configuration takes precedence over `EIA_API_KEY`; an empty or whitespace-only
setting falls back to the environment. Keep actual keys out of tracked files,
command history, logs and shared run evidence.

If neither source supplies a key and `bulk_without_key` is not set, the job logs a warning and returns `skipped`,
zero updated records and `error_msg: credential_absent`. This is terminal for
that invocation: no ingestion request, output write or success manifest occurs.
A skip is not evidence of fresh data. Invalid supplied keys still follow the
normal ingestion failure path.

Monitoring also logs a distinct `credential_absent` warning for this skip.
The result envelope reports the missing credential instead of describing the job
as disabled. Failure alerts and staleness checks retain their existing behavior.

## Without a key

The shipped configuration sets `bulk_without_key: true`. With no key, the job
then reads the same two weekly feeds from EIA's open bulk files
(`PET.zip`, about 56 MB, and `NG.zip`, about 5 MB; see the
[bulk file list](https://www.eia.gov/opendata/bulk/manifest.txt)). Records keep the
`period`, `series`, `value` and `units` keys. The petroleum feed is the "Weekly
Supply Estimates" category and the gas feed is "Weekly Working Gas in Underground
Storage". The setting is off by default, so a direct call without a key is still
skipped. When a key is present the job uses the API.

On 18 December 2026 a live run without a key stored 789,493 records through the
week of 11 December 2026. `scripts/eia/refresh_prices.py` uses the same bulk file
to refresh the committed monthly oil price tables.

## Output and run evidence

The shipped `config/scheduler/scheduler_config.yml` explicitly sets
`output_dir: data/modules/eia`, matching the source-refresh acceptance contract
and the adapter default. A directory rename is deferred to a separate change
that updates the contract and its consumers together. See the
[output directory guide](../guides/scheduler-output-directories.md) for data-root
overrides and timestamped output snapshots.

Once the key is supplied securely, run:

```bash
python -m worldenergydata.scheduler run-job eia_us_refresh \
  --config config/scheduler/scheduler_config.yml
```

The CLI has no `--dry-run` option. Use an isolated output directory and monitoring
paths in a local configuration when testing without updating operational data.
A real run can make API requests and write incremental JSONL, Parquet snapshots,
`_metadata.json`, and a scheduler `manifest.json`. Preserve the reported status,
record count, output file counts and successful manifest timestamp as evidence;
exclude credentials and local absolute paths. Tests with synthetic responses do
not establish a successful live refresh.
