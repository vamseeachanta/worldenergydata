# Monthly public HSE refresh

The runner collects the enabled sources in `config/hse/monthly_sources.yml`.
The configuration includes public investigation archives, statistics files,
listing pages and manual sources. It retains bulk downloads, selected listing
links and provenance. It does not import records into a database or qualify them
for engineering analysis. Retrieval time records collection, not source-data vintage.

```bash
uv run python scripts/hse/refresh_hse_sources.py \
  --config config/hse/monthly_sources.yml \
  --output-root "$WED_HSE_SOURCES_ROOT" --json
```

The module entry point is `python -m worldenergydata.hse.monthly_refresh`.
An explicit `--output-root` or `WED_HSE_SOURCES_ROOT` is required. The operator
selects external storage. `--source ID ...` selects sources, `--month YYYY-MM`
selects the calendar folder and `--dry-run` reports selections without requests
or filesystem writes. With `--json`, the summary is printed to stdout and the
per-source lines are printed to stderr. Each line gives id, status, bytes and rows.
Exit codes are 0 for no required failures, 1 for required or storage failures
and 2 for configuration errors. Optional failures remain visible in the summary.

## Configuration

Unknown and duplicate YAML keys are errors. The optional fields are
`manual_drop_dir`, `link_patterns` and `link_classes`. All other source fields
below are required. Boolean fields require YAML booleans.

| Field | Scope | Value |
| --- | --- | --- |
| `schema_version` | Root | Integer `1` |
| `user_agent` | Root | Non-empty printable ASCII identity, sent unchanged |
| `sources` | Root | Non-empty list of source mappings |
| `id` | Source | Unique lowercase `[a-z][a-z0-9_]*` |
| `authority` | Source | Publishing authority |
| `description` | Source | Dataset and collection scope |
| `licence` | Source | Recorded reuse basis; does not itself grant rights |
| `terms_url` | Source | HTTPS terms evidence URL, without credentials |
| `kind` | Source | `bulk_file`, `listing_page` or `manual` |
| `expect` | Source | `zip`, `csv`, `xlsx`, `pdf`, `html` or `json` |
| `required` | Source | Whether an enabled source failure fails the run |
| `enabled` | Source | Whether collection is enabled |
| `urls` | Source | Non-empty unique HTTPS URLs without credentials |
| `manual_drop_dir` | Manual source | Nonempty relative path that resolves strictly below the output root, without traversal |
| `link_patterns` | Listing source | Optional list of regular expressions searched against absolute URLs |
| `link_classes` | Listing source | Optional list of single anchor class tokens |

Download basenames must be distinct within a source, portable and free of path
traversal. The names `manifest.json`, `latest.json` and `links.json` are reserved.
Invalid regular expressions, non-list selectors and selectors on other source
kinds are configuration errors. Selector entries require non-empty strings;
class entries contain one token each.

## Access rules

Before a data request to an origin, the runner reads its HTTPS `robots.txt`
with the configured identity and applies [RFC 9309](https://www.rfc-editor.org/rfc/rfc9309.html)
itself, before each request and after each redirect:

- The group is chosen by the identity's product token, the leading run of
  letters, `_` and `-` (`worldenergydata-hse-refresh`), compared without case.
  Words in the contact URL never select a group. Groups naming the same token
  are merged; without one, the `*` groups apply. The loader refuses an identity
  that does not start with a product token.
- Rules are compared with the path and query, without the fragment. `*`
  matches any characters and a final `$` anchors the end of the query too.
- Both the request and each rule decode percent-encoded unreserved characters
  (`%5F` is `_`) and encode non-ASCII ones as UTF-8. In a rule, `%2A` and
  `%24` match literal `*` and `$` in the path or query, whether sent raw or
  encoded, as in [RFC 9309, Figure 6](https://www.rfc-editor.org/rfc/rfc9309.html#figure-6).
  Other reserved escapes such as `%26` stay distinct from `&`.
- The longest matching rule wins and Allow wins a tie. Permission for
  `index.html` does not grant its parent directory. A matching prohibition
  prevents the request.

HTTP 401, 403 or 429 on robots blocks that origin. Other
4xx robots responses allow collection. Network errors and 5xx responses prevent
collection with `robots_unavailable`.

Every request, including robots and redirects, observes a minimum one-second
interval per host. A monthly run makes a few requests per host, so the fixed
pace costs seconds and needs no tuning for any one site. At most ten redirects
are followed for one URL, which ends a redirect loop; a moved file normally
needs one or two. Each phase of a request (connect, read, write) is allowed 300
seconds, so a slow server can send a large archive and a stalled connection
cannot hold the job without end. The three limits are design choices, not
measured values. Redirects require HTTPS without credentials. A redirected
data destination receives its own robots check. The runner never retries with a
different identity, adds browser-like headers or retries HTTP 401, 403 or 429.
Blocked access requires a manual download permitted by the source terms or a
decision by the data owner. It does not authorise bypassing an access control.

The runner rejects partial responses for both robots and data requests.
It checks ZIP integrity without extracting files. The BSEE investigations
archive must contain one `mv_acc_investigations.txt` with at least one dated
record readable by the report index. That member is also re-read with Python's
strict CSV reader, using the delimiter the report index picks. CSV that either
read refuses is `unexpected_content`: for example a bare carriage return inside
a record, a field past Python's CSV field limit (131,072 characters by default),
a quote that is never closed (even one under the limit, which the report index
alone would read as one long field), or text after a closing quote. A quote
inside an unquoted field, such as `12" PANEL`, still passes. The previous latest
pointer stays and the other sources still run. `.csv` and `.txt` member rows are counted
as lines minus one header, bounded below by zero. This count does not establish
record validity. Other formats receive a light signature or syntax check.

## Outcomes

| Status | Meaning |
| --- | --- |
| `success` | Every URL passed its format check; listing pages yielded kept links |
| `unchanged` | Every digest matches latest; bulk files also pass retained-byte verification |
| `no_links` | The listing pages yielded no links matching the source rules |
| `blocked` | Robots or a data URL returned 401, 403 or 429 |
| `disallowed_by_robots` | Robots rules prohibit the data URL |
| `robots_unavailable` | Robots policy could not be obtained |
| `unexpected_content` | A returned body failed its content check |
| `failed` | Another HTTP, transport or storage error occurred |
| `manual_pending` | No manual files are present; the landing URLs give instructions |
| `manual_present` | Manual files were inventoried with size, digest and UTC mtime |
| `skipped_disabled` | The configuration disables the source |
| `dry_run` | The source would be processed in a live run |

A failure of any URL fails that source. Required `manual_pending` and `no_links`
also fail the run. Disabled sources and dry runs do not count as required failures.
Manual presence records received files without validating their contents.
The runner scans only direct files in the drop directory. It rejects symlink
entries and any drop directory that resolves to the output root itself.
Publisher locks live directly in the root, outside all manual drop directories.
Renaming or removing a source therefore leaves its lock out of the inventory.

In a configured source directory (including a disabled source) the runner
ignores `latest.json` and the old `.refresh.lock` file. It applies the same rule
to a top-level directory containing a `YYYY-MM/manifest.json` from a prior run.
Other files in those directories count. In a separate inbox or a nested folder
such as `<id>/manual/`, both names can be genuine downloads.

Freshness is reported separately. `refresh-summary.json` lists
`stale_manual_sources`: each enabled manual source whose newest dropped file is
older than `stale_after_days` (35) at run time, or that has no file. Each entry
holds `source_id`, `newest_file_utc` and `age_days`; the command prints one
`stale manual source` line per entry. Dry runs list none. The sources that stay
manual browser downloads are `phmsa_pipeline_incidents`, `uscg_misle`,
`uscg_nrc` and `tsb_canada_marsis`. The TSB Canada licence is not confirmed:
its source page returned HTTP 403 to a command-line client on 2026-12-19.

## What is kept

Bulk sources retain downloaded files and provenance. Listing pages retain only
the selected URLs, visible link text and response metadata. Full HTML and
navigation text are not written to disk. Linked documents are not downloaded.
The listing rules select public report metadata; personal names are outside
the collection scope described in [the source registry](source-registry.md).

## Output layout

```text
<output_root>/
  <source_id>/
    <YYYY-MM>/
      <URL basename>      # bulk files only
      <digest>-<basename> # changed bulk bytes in an existing month, when needed
      manifest.json
      links.json          # listing pages only
    latest.json
  .<source_id>.refresh.lock  # shared by publishers for this source
  refresh-summary.json
  refresh.log             # cron wrapper only
```

Each URL record includes the requested and effective URLs, HTTP status, byte
count, SHA-256, content type, ETag, Last-Modified and UTC retrieval timestamp.
ZIP member records include names, sizes and text row counts. Failures carry a
reason. Retained file paths are relative to the output root.
Listing page records have `retained: links_only` and no `path`; their digest and
byte count describe the fetched page held in memory, not a retained HTML file.

Downloads can overlap. Each publisher locks the source on disk before checking
retained files and holds the lock through the manifest and latest updates.
Keep the lock file in place between runs. Finish any refresh using the older
in-directory lock before running this version on the same output root.

Bulk payload files are write-once. Identical bytes reuse an existing path. If a
month's basename already contains different bytes, the new file uses the first
12 hexadecimal characters of its SHA-256 followed by `-` and that basename.
A conflicting digest-prefixed path causes a failure and retains the existing
bytes. Earlier manifests continue to reference bytes matching their recorded
digests.

An unchanged bulk manifest points at the earlier retained files. Listing page
digests are compared with the previous latest manifest without a stored HTML
file. The listing index is regenerated in the selected month, including when
the page is unchanged. An empty combined index gives `no_links` and writes no
index, so an index from an earlier successful run of that month is kept. `latest.json`
copies the newest `success` or `unchanged` manifest by calendar month; older
backfills do not move the pointer backwards. A partial download failure leaves
the previous latest pointer and its bytes intact. Manual files remain in the
configured drop directory. The summary includes per-source outcomes, counts,
required failures, UTC start/finish times and the path and digest of the parsed
configuration. These local saves do not establish backup or publication.

Listing indexes contain sorted, deduplicated absolute links and their visible
text. When either selector field is configured, a URL pattern match or an exact
anchor class token match retains the link. Without either field, PDF targets
and URLs containing `/sites/` or `/media/` are retained. Explicit empty lists
select no links unless the other field matches. For duplicate URLs, the first
non-empty title is retained; a later non-empty title replaces an empty one.

To add a source, append a mapping to the YAML file, verify its public access and
reuse terms, choose a unique id and run a dry run. No runner changes are needed.
For manual collection, place received files under `manual_drop_dir` and rerun.

## Scheduling and offline example

```cron
17 3 2 * * WED_HSE_SOURCES_ROOT=<output_root> <repo>/scripts/cron/hse-monthly-refresh.sh
```

The placeholders identify the selected external directory and checkout. The
wrapper requires `WED_HSE_SOURCES_ROOT`, resolves the checkout from its own
location and preserves an explicit `REPO_ROOT` environment override. It runs
from that root, appends a dated exit code to `refresh.log` and returns the runner's
code. The scheduler job `hse_sources_refresh` uses its explicit `output_dir`. Its existing
`monthly` interval means every 30 days at 03:30, rather than a calendar day.
Select one scheduling mechanism to avoid duplicate runs.

The synthetic fixture in `tests/unit/hse/test_monthly_refresh.py` builds an
in-memory ZIP containing `records.csv` and `readme.bin`. The CSV has one header
and two data lines. `httpx.MockTransport` supplies both robots and data responses.
No network connection or real sleep is used.

```bash
uv run python -m pytest --noconftest \
  tests/unit/hse/test_monthly_refresh.py -k zip_success_provenance_and_unchanged -q
```

The first run records `success`, two rows, the archive digest and a latest
manifest for `2026-11`. The second run requests the same synthetic bytes for
`2026-12`, records `unchanged` and retains the path to the November archive.
The fixtures establish runner behaviour only, not public-source availability.
