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

For every source the command saves the verified inventory in `_accepted.json`
alongside `manifest.json`. Both readers prefer its counts, dates and headers.
If it is absent, they use a manifest with table counts or the saved scorecard.
The scheduler can replace the live tables, manifest and metadata even on a
short or empty run. Its write count cannot replace a verified total. The
inventory protects the next check but cannot restore overwritten files.

Before the first verified inventory, successful incremental cost and EIA
jobs without a table list can advance the check date while keeping the
published total. If a job supplies an inventory, it must list the complete
cost index or all configured EIA feeds. Both readers ignore an empty or
partial list, including its date and headers.

For wind and oil price, checkout metadata can replace the saved count and
date only when there is no manifest, the count is positive and the date is
at least as recent as the saved date. The metadata generator writes zero
and the newest file modification date. Both readers ignore that pair and
continue to measure age from the saved check.
Other timed sources keep the saved date until a table inventory is available.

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
If publication fails, the command rolls back each completed replacement in
reverse order. A locked file cannot stop the remaining restorations. The
error lists any originals left in `*.recovery` files beside their destinations
and any newly created files that could not be removed. Restore those originals
and remove the listed new files before retrying. Other sources continue.
Exit status 1 means at least one attempt failed.

Conditional GETs use ETag or Last-Modified when the cached bytes match
their SHA-256 digest. A server without validators requires a body download
to compare hashes. An unchanged check advances the clock and preserves the
data file. A successful check says when the source was checked. It does
not establish the date of the newest observation.

Each candidate must have the same ordered column names and at least 95% of
the prior rows, both per held table and for the source total. Empty tables
fail. In a new folder the saved total and available column signatures guard
the first load. The log lists tables without a prior header under `new_schemas`.
The manifest retains the full headers and counts. The command stages downloads
in the temporary directory selected by `TMPDIR`. It preserves each original
beside the live file with a hard link or, where links are unavailable, a copy.
Across volumes it copies and verifies the candidate in the destination folder
before renaming it into place. Each file changes in a single rename. Readers
should wait for the completed log entry before reading the group of files.

For example, after verifying three SODIR tables of 100 rows each, the
command still requires 285 rows overall and 95 per table even if the scheduler
has since written only 10 per table. A candidate with 94, 96 and 95 rows
meets the total but fails the first table's check.

UKCS counts the latest accepted production year. The first nonempty release
of a new year starts its own count, keeps earlier files and still checks
the columns. An empty response before that release logs `waiting` and
leaves the last check unchanged for retry. Empty same-year data fails.
After a verified release of 250 records, the same year needs at least 238
because 95% of 250 is 237.5.
Every field record must match the requested year on every page and have
a field name and a month from 1 through 12. A field may report several
units in one month (the live layer has two for HATFIELD, HUMBLY GROVE and
ROUGH), so those rows are all kept. A record served twice by overlapping
pages is refused: a repeated `OBJECTID`, or a repeated normalized field
name, unit name and month. The whole table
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
