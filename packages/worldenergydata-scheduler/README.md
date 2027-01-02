# worldenergydata-scheduler

`scheduler` domain of the **worldenergydata** namespace, carved out as a uv
workspace member (ADR 0001 Phase 2 — domain-package split, batch 5 final tail, #529).

The top-level data-refresh orchestrator: scheduled refresh jobs, staleness
monitoring, alerting, and Parquet output across the carved source domains. Its
per-source refresh jobs import the source-domain members
(brazil_anp, bsee/hse, canada, cost, eia, metocean, sodir, spain, ukcs), so this
member depends on each of them — but no carved domain imports the scheduler
back, so there is no dependency cycle.

Scheduled jobs share output-directory resolution and retain timestamped copies
after successful refreshes. See the [output directory guide](../../docs/guides/scheduler-output-directories.md)
for configuration precedence, retention limits and a runnable synthetic example.

Importable transparently as `worldenergydata.scheduler` once the workspace is
installed (`uv sync --all-extras`).

## Canada offshore refresh

`canada_offshore_refresh` is disabled by default. It needs `pdftotext` and a
dedicated local cache, normally `data/modules/canada_offshore`. It uses the
current UTC year unless you supply a four-digit integer `year`. The job checks
the cache directory, its `.gitignore` and annual files for links before
downloading. It stages the field PDFs and annual Parquet table together and
rolls back failed replacements. Keep the reports and derived production data
local pending the redistribution review in #819.

## Spain CORES refresh

`spain_cores_refresh` downloads the official CORES oil and gas workbooks into
`data/spain/cores`, writes normalized CORES production CSV files, and refreshes
the small committed Ayoluengo fixture when `refresh_fixture: true` is configured.
The Spain source package is imported lazily only when the job runs, keeping CLI
startup/help paths free of live-source imports.

For operator runs that should persist outside the checkout, set:

```yaml
output_dir: /mnt/ace/worldenergydata/data/spain/cores
refresh_fixture: false
```

## LNG refresh readiness

`lng_terminals_refresh` remains disabled until upstream collection is implemented.
Direct or accidentally enabled execution returns a non-retryable failure with a
corrective message and preserves existing success evidence. See the
[LNG readiness guide](../../docs/data/lng-scheduler-readiness.md) for the input
settings, expected results, worked example and requirements before enabling it.

## Continual improvement

Keep offline coverage of report layout changes in synthetic fixtures so the
tests can run without redistributing regulator data.
