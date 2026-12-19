# Lease ownership and assignment history (BOEM raw files)

Issue #1927. `worldenergydata.bsee.boem_lease_history.lease_history` returns the
ownership and assignment timeline of any offshore lease, or of every lease BOEM
lists on a block, from the BOEM data-centre raw lease files. Every row names the
raw member and record it came from.

## Use

```python
from worldenergydata.bsee.boem_lease_fetch import fetch_boem_lease_archives, latest_run
from worldenergydata.bsee.boem_lease_history import current_owners, lease_history

raw = "data/modules/bsee/boem_lease_raw"      # external storage; ignored by git
fetch_boem_lease_archives(raw)                # network: about 12 MB
run = latest_run(raw)

mc252 = lease_history("MC", 252, source=run)  # every lease held on the block
g28148 = lease_history("G28148", source=run)  # one lease ("OCS-G 28148" also works)
current_owners(g28148)                        # owners still current today
```

From the command line:

```bash
worldenergydata bsee lease-history MC 252
worldenergydata bsee lease-history G28148 -o g28148.csv
```

`source` is a folder holding the four archives (as the fetcher writes them) or
the members extracted as `<Archive>/<member>.txt`, which is how the committed
fixtures in `tests/fixtures/bsee/boem_raw/` are laid out.

## Sources

| Archive | Members read | Gives |
|---|---|---|
| `LeaseOwnerRawData.zip` | `mv_lease_owners_main` | Owners with share, approval, effective and termination dates, assignment status (C current) |
| `SerialRegRawData.zip` | `mv_serreg_leases` | Lease effective date, primary-term expiry, sale number and date, status |
| | `mv_serreg_lease_owners` | Owner shares with approval and effective dates |
| | `mv_serreg_lease_owner_remarks` | Owner shares by aliquot with approval and effective dates |
| | `mv_serreg_lease_owner_groups` + `mv_serreg_lease_owner_assigns` | Assignment groups and the company shares in each |
| | `mv_serreg_remarks` | Operator designations, segregations, other status remarks |
| | `mv_serreg_companies` | Company name for a company number, by start date |
| `LABRawData.zip` | `mv_lease_area_block` | Lease to area and block, status, effective and expiry or termination date |
| `DeepQualRawData.zip` | `mv_deep_water_field_leases` | BOEM field code and nickname, lease qualification date |

Headers are pinned in `MEMBER_COLUMNS` and checked against the source-layout
descriptor `data/modules/bsee/boem_lease_history_layout.json`. A changed header
or field count stops the read. Decoding is strict Windows-1252.

## Rows

One row per event, sorted by `event_date`; undated rows (status at retrieval,
undated field qualification) come last.

| `event` | From | `event_date` |
|---|---|---|
| `lease_effective` | serial-register lease | lease effective date (`end_date` = primary-term expiry) |
| `owner` | any owner table | assignment effective date |
| `operator_designation` | remark text "X designates Y as operator" | remark date (`assignee` = Y) |
| `segregation` | remark text containing "segregat" | remark date (`related_leases` = other lease numbers named in the text) |
| `remark` | any other serial-register remark | remark date |
| `deepwater_field` | DeepQual | lease qualification date |
| `expired`, `terminated`, `relinquished` | LAB status `EXPIR`, `TERMIN`, `RELINQ` | expiry or termination date |
| `status` | LAB, any other status (e.g. `UNIT`, `PROD`) | none: status at retrieval |

Columns: `lease_number, area_code, block_number, event_date, event, assignee,
company_number, share_pct, aliquot, effective_date, approval_date, end_date,
status, sale_number, sale_date, related_leases, field_name_code, field_nickname,
detail, source_file, source_record, source_sha256, joined_records`.

`source_file` is the member (for example
`SerialRegRawData/mv_serreg_lease_owners.txt`), `source_record` the 1-based data
record in it (header excluded) and `source_sha256` the member digest. A row that
joins a second record (a company name, or a share from an owner group) lists it
in `joined_records` as `member:record`.

## Rules and limits

- Rows are kept as the source gives them. The same assignment can appear in
  more than one owner table; nothing is merged or de-duplicated, so filter on
  `source_file` when one table is wanted.
- `1/1/1900` is an upstream placeholder and is returned as a missing date.
- A segregation remark often names no predecessor or successor lease (for
  example G37022, 22 Sep 2021). `related_leases` is filled only when the remark
  text names a lease number; no other link is inferred.
- Operator designations are taken from remark text with one pattern; remarks
  worded differently stay `remark` rows with the full text in `detail`.
- Block lookup uses the lease's block in LAB (then DeepQual). Leases that once
  covered a block and now list a different one are not found by block.

## Refresh

`fetch_boem_lease_archives(destination)` downloads the four archives
sequentially from `www.data.boem.gov` and validates every one (ZIP integrity,
every member present, strict cp1252, pinned header, consistent field count,
at least one row) before writing anything. It then writes a new
`<UTC timestamp>/` folder with the archives and `manifest.json` (retrieval
time, URL, archive size and SHA-256, per-member size, SHA-256 and row count) and
points `latest.json` at it. An existing run folder is never overwritten.

The scheduler job `boem_lease_refresh` (`config/scheduler/scheduler_config.yml`)
runs this monthly into `data/modules/bsee/boem_lease_raw`, which git ignores.
HTTP 401, 403 or 429 and access-challenge pages fail without retry.

## MCP tool `bsee_lease_history` (#2379)

`worldenergydata.bsee.boem_lease_history_mcp.mcp_tool(payload)` wraps
`lease_history` for an MCP server: JSON in, JSON out.

| Input | Type and range |
|---|---|
| `lease` | BOEM lease number, e.g. `G28148` (`OCS-G 28148` and `28148` also accepted) |
| `area` + `block` | two-letter protraction area code (`MC`, `GC`, `WR`, ...) and integer block, 1 to 99999 |
| `as_of` (optional) | ISO date `YYYY-MM-DD`, 1900-01-01 to 2099-12-31 |

Give either `lease` or `area` with `block`. The JSON Schema with a description
and unit for every field is `MCP_INPUT_SCHEMA`. Invalid or out-of-range input,
an unknown field, a lease with no record or a block on which BOEM lists no
lease raises `McpInputError`, whose message starts with the field name; nothing
is clipped. `as_of` keeps the rows dated on or before that day and drops undated
rows; it does not compute the holders on that day, since the serial-register
owner tables carry no end date.

The result holds `rows` (the `lease_history` columns above, dates as ISO
strings, missing values as `null`, in the function's order with undated status
rows last), `leases`, `row_count`, `units`, `notes`, `version` (tool version,
function and `LEASE_HISTORY_VERSION`) and `source`: publisher BOEM, licence
"US Government work, public domain", the BOEM terms pages, and per raw member
its archive address on `www.data.boem.gov`, SHA-256, and retrieval time and
date. The retrieval time comes from the run's `manifest.json` (or the fixtures'
`provenance.json`); when neither exists it is `null` with a note saying no
retrieval date is recorded. Output carries no call-time timestamp or local
path.

Data comes from local files only. The default is the bundled snapshot in
`<data root>/modules/bsee/boem_lease_history_snapshot` (ignored by git), written
from a raw run by

```bash
uv run python scripts/mcp/build_bsee_lease_history_snapshot.py [--source RAW_DIR] [--output OUT_DIR]
```

as `bsee_lease_history.csv` (every lease's rows), `bsee_lease_history_blocks.csv`
(area, block, lease for the block lookup) and the sidecar
`bsee_lease_history.json` (source files with addresses, SHA-256 and retrieval
dates, plus the SHA-256 of both CSVs, checked on every read). In Python,
`mcp_tool(payload, source=...)` also accepts a raw folder. The parity case for
the website is `tests/fixtures/mcp/bsee_lease_history.json`, generated from the
tool on the committed fixtures.

## Tests and hand checks

`tests/unit/bsee/data/test_boem_lease_history.py` runs on the committed
original-byte fixtures. Values checked by hand against those records:

| Query | Expected |
|---|---|
| `lease_history("MC", 252)` | Leases G08487, G18207, G32306, G35491 |
| G08487 | Amoco 33.33334 %, Conoco 33.33333 %, Exxon 33.33333 %, effective and approved 1 Jun 1986; expired 31 May 1996 |
| G18207 | Texaco 50 %, Chevron 50 %, 1 Jul 1997; field MC252 "Neidermeyer" |
| G32306 | BP Exploration & Production 100 %, 1 Jun 2008; sale 206 of 19 Mar 2008 |
| G35491 | Terminated 18 Mar 2024 |
| `lease_history("WR", 53)` | G28148: Hunt Oil 100 % from 1 May 2006; seven current owner rows effective 1 Aug 2021, approved 5 Oct 2021, shares summing to 100 % in each of aliquots A and B; status UNIT |
| G37022 | Operator designation of Murphy Exploration & Production Company - USA (24 Oct 2019); segregation (22 Sep 2021) |

The fixtures carry no rows of `mv_serreg_lease_owner_remarks` or
`mv_serreg_companies`, so the later MC 252 assignments that live only in those
members (for example after BP's original 100 % on G32306) are covered by tests
on synthetic rows, not by real records. A full-archive check of the acceptance
blocks is still to be run where `www.data.boem.gov` is reachable.
