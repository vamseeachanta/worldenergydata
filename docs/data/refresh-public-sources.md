# Refresh overdue public sources

Run `python -m scripts.refresh_sources` from the repository root with the
project environment active. This is the command to schedule. Add `--dry`
to list due sources without making requests or writing files.

Use the same persistent data folder each time. Pass `--data-root DIR` or
set `WORLDENERGYDATA_DATA_DIR` or `WED_DATA_ROOT`, in that order of
precedence. The default is `.cache/public-sources`. Keep this folder separate
from the tracked `data` folder. It holds downloaded tables, manifests, the
HTTP cache and `refresh.jsonl`. Use a single writer.

## Reading the catalogue

Run `python scripts/audit/data_freshness_scorecard.py --read` to get live JSON.
It accepts the same data folder options. The [saved scorecard](../../data/freshness-scorecard.json)
is a dated snapshot. Its per-source intervals, reasons and fixed references
define the scope. Both readers sum the rows in a successful table inventory.
Both readers ignore scheduler runs that report partial failures in `error_msg`.

For metocean and UKCS the command keeps the verified inventory in
`_accepted.json` alongside `manifest.json`. The scheduler can overwrite the
live tables, manifest and metadata even when a response is short or empty.
The readers use the verified counts, dates and headers for these two sources.
Without the separate inventory they use a manifest with table counts or the
saved scorecard. A scheduler write count alone never advances their dates.
The inventory protects the next check. It cannot restore files overwritten
by another writer.

Scheduler `records_updated` counts writes. For cost and EIA, a scheduler run
without a table inventory advances the check date and keeps the published
total. Without a manifest, checkout metadata with a count and an equal or
newer date takes precedence over the saved evidence for other sources.

A source is due once the elapsed time since its last successful check
exceeds its interval in UTC.
Date-only records start at midnight UTC. A missing date stays missing and
a future or invalid date is unknown. This command attempts only stale sources.
Brazil needs a separate first acquisition before it can become due.

The command counts Python files in `src`, `packages` and `scripts` that
import each domain from outside it. It checks the most widely imported
sources first, breaking ties alphabetically. This estimates use in the code.
It does not measure live queries.

## Checking a run

Each attempted source prints one JSON line and appends the same line to the log.
Check `before`, `after`, `changed`, `downloaded_bytes` and `status`.
A failed publication attempts to restore every file, including the previous
date and count. If restoration is blocked, the error lists recovery paths.
Restore those originals before retrying. Other sources continue. Exit status 1
means at least one attempt failed.

Conditional GETs use ETag or Last-Modified when the cached bytes match
their SHA-256 digest. A server without validators requires a body download
to compare hashes. An unchanged check advances the clock and preserves the
data file. A successful check says when the source was checked. It does
not establish the date of the newest observation.

Each candidate must have the same ordered column names and at least 95% of
the prior rows, both per held table and for the source total. Empty tables
fail. In a new folder the saved total and available column signatures guard
the first load. The log lists tables without a prior header under `new_schemas`.
The manifest retains the full headers and counts. Staging and rollback copies
use the system temporary directory selected by `TMPDIR`. Same-volume installs
use rename. Across volumes the command copies and verifies the bytes, so
readers should wait for the completed log entry.

UKCS counts the latest accepted production year. The first nonempty release
of a new year starts its own count, keeps earlier files and still checks
the columns. An empty response before that release logs `waiting` and
leaves the last check unchanged for retry. Empty same-year data fails.
After a verified release of 250 records, the same year needs at least 238
because 95% of 250 is 237.5.
Every field record must match the requested year on every page and have
a field name and a month from 1 through 12. Each combination of normalized
field name, year and month must be unique across all pages. The whole table
needs at least one finite measurement of oil, condensate, associated gas,
dry gas or produced water after conversion. Zero counts. Missing fields
and nulls stay unknown.
Injection, flaring and venting alone cannot establish production coverage.

Wind checks the release against the retained archive, falling back to the
checkout archive on first use. Each forecast location needs distinct UTC
hours and at least one finite measurement. The same hour can appear at
different locations. Individual variables may be entirely null. With 48
saved rows the source needs at least 46 because 95% of 48 is 45.6. Once a
location has a verified inventory of 24 hours, it needs at least 23 because
95% of 24 is 22.8.

The refresh covers the scorecard tables. For example, HSE counts the two
BSEE archives, wind counts the turbine release, oil price counts the first
purchase series and cost counts the price index table including its curated
rows. Publishing a revised scorecard or rebuilding derived reports is separate.

## Continual improvement

Replace import counts with measured source use when aggregate query counts
are available. Retain earlier schemas alongside future published snapshots.
