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
current_owners(g28148)                        # present owners, as listed at retrieval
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
| `LeaseOwnerRawData.zip` | `mv_lease_owners_main` | Present owners only, as listed at retrieval: share, approval and effective dates, assignment status (C current). The termination date is blank on every record |
| `SerialRegRawData.zip` | `mv_serreg_leases` | Lease effective date, primary-term expiry, sale number and date, status |
| | `mv_serreg_lease_owners` | Owner shares with approval and effective dates |
| | `mv_serreg_lease_owner_remarks` | The full owner set after each assignment, by aliquot, with approval and effective dates |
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

## Holders on a date

`worldenergydata.bsee.boem_lease_holders` gives the holders from the dated owner
sets in `mv_serreg_lease_owner_remarks`. `mv_lease_owners_main` cannot give them:
it lists only the present owners.

With `as_of`, `holders_by_lease` has one entry per lease:

| `status` | Meaning |
|---|---|
| `listed` | `holders` is the full owner set on that date |
| `shares_do_not_add_up` | The source's owner set does not total 100 %; `message` gives the total. Do not read it as a full list |
| `not_in_force` | The date is before the lease took effect or after it ended |
| `not_determinable` | The records do not settle the owners on that date; `message` says why. No holder is given |

Each holder has its share, portion (`aliquot`), `start_date` and `end_date`, the
effective and approval dates of the owner set, and its source record. `end_date`
is the day the next assignment took effect. Where `end_basis` is `lease ended` it
is the last day of the lease. It is null for a present owner. A changed share, or
a changed wording of the portion, starts a new holding. Names are those in force
on the effective date of the set; `company_number` identifies the company.
Without `as_of`, `holder_periods` lists every holding of each lease, with `gaps`
for the dates that cannot be answered. `holders_source` names the files and the
retrieval date.

Owner sets are read in approval order. No holder is given where:

- an assignment was approved after another one that takes effect later, for the
  dates between the two;
- a record has no effective or approval date;
- the owners are listed for only part of the lease, or a portion was redrawn
  without restating the others;
- the last owner set differs from the present-owner table.

Dates are effective dates, which can be earlier than the approval. The files
list the interests as BOEM records them. This is not a title opinion.

### Old field `holders_as_of`

Deprecated in version 1.1.0 and removed in 2.0.0. In 1.0.0 it listed only the
present owners whose assignment was already effective on `as_of`, so it left out
every owner who had since sold. It now lists the same holders as
`holders_by_lease`, in the row shape of `rows`, and is empty for a lease whose
owners cannot be given. The function `holders_on` behind it was removed.

### 100 % check

`interest_check` lists every owner list of the lease that does not total 100 %
(within 0.01), by portion, with the reason. For all leases in a retrieval run:

```sh
uv run python -m worldenergydata.bsee.boem_lease_holders <retrieval run folder>
```

Result on the files retrieved 19 Dec 2026: 136 of 29,496 leases fail.

| Table | Leases checked | Leases failing | Reason |
|---|---|---|---|
| `mv_lease_owners_main` | 1,791 | 114 | Identical owner records are repeated, so shares total 200 % or 300 %. Counted once, all total 100 % |
| `mv_serreg_lease_owner_remarks` | 29,496 | 23 | 20: one owner list is recorded in parts with different effective dates. 3 (G01521, G03020, G05668): the shares do not add up |

G05809 fails in both tables.

On the same files, the last owner set matches the present-owner table for 1,786
of the 1,791 leases with present owners. The other five (G27070, G34966, G37025,
G38079, G38223) get no present holder. 2,639 leases have at least one span of
dates that cannot be answered, and 29 have an undated record and get no holder.

### Two leases checked by hand

| Lease | Date | 1.0.0 | Now |
|---|---|---|---|
| G10505 (one owner since 1 Apr 1990) | 1 Jan 1995 | Chevron U.S.A. Inc. 100 % | The same |
| G28148 (changed hands) | 1 Jun 2015 | No holder | Anadarko US Offshore 30 %, ConocoPhillips 30 %, Cobalt 20 %, Marathon 10 %, Venari 10 % |

## MCP tool `bsee_lease_history`

`boem_lease_history.mcp_tool(payload, source=..., provenance=...)` is the JSON
wrapper behind the public MCP tool (issue 2379). Input schema:
`LEASE_HISTORY_INPUT_SCHEMA`. Give either `lease` (`G28148`, `OCS-G 28148`) or
`area` (two letters) with `block` (integer 1 to 9999). Optional `as_of`
(`YYYY-MM-DD`) adds the holders on that date (next section) and keeps only the
dated rows up to it. It is refused when it is after the retrieval date.

Bad input is refused with the field name in `error.field` and is never clipped.
An unknown lease or block is refused with the reason. Every result carries
`version` and `source`. Shared parity cases are in
`tests/fixtures/mcp/bsee_lease_history.json`.

The tool reads a bundled snapshot and never calls the network. To build one from
a retrieval run written by `fetch_boem_lease_archives`:

```sh
uv run python scripts/bsee/build_lease_history_snapshot.py \
  --run <retrieval run folder> --output-dir <snapshot directory>
```

This copies the ten members the module reads, with their bytes unchanged, and
writes `lease_history_snapshot.json`. That file holds each member's sha256, size
and row count, plus the archive addresses, retrieval date and terms.
`load_lease_history_snapshot` checks every digest before use. Like the raw
archives, the snapshot is not committed here.
