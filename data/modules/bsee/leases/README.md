# Public BSEE lease snapshot

Scope: issue 959.
The extract contains the 20 Lower Tertiary leases assigned to the 10 lifecycle
poster fields in the canonical registry. All 20 resolve through `by_lease`.
Downloads go to a new, Git-ignored `data/modules/bsee/zip/leases/<UTC>/`
directory per run. Use `--raw-dir` or `BSEE_LEASE_RAW_DIR` to choose another
location. The original raw ZIPs remain in external storage. The source manifest
records URLs, UTC retrieval times, SHA-256, byte sizes and the source disclaimer.

## Reproduction

Run the comparison first. To regenerate the local extract, set
`BSEE_LEASE_RAW_DIR` to that run's directory and reuse the saved copies.

```bash
uv run python scripts/bsee/fetch_leases.py
export BSEE_LEASE_RAW_DIR="data/modules/bsee/zip/leases/<UTC>"
uv run python scripts/bsee/fetch_leases.py --from-saved --update-manifest
uv run python scripts/lower_tertiary/build_lifecycle_posters.py
uv run python scripts/audit/data_freshness_scorecard.py
```

The 2026-12-18 retrieval captured the discovery page, disclaimer, four layouts
and four archives. The first command writes a run manifest beside the raw files
and compares names, URLs, sizes and SHA-256 against the committed manifest.
Replace `<UTC>` with the new directory name. Combining `--from-saved` and
`--update-manifest` verifies those files, rebuilds the source manifest
from the saved provenance, and regenerates the extract and HTML table offline.

Use `--from-saved` alone to reproduce an extract against the committed manifest.
Use `--update-manifest` alone with a new directory for a fresh retrieval and
immediate extract replacement.

A normal run exits 0 when sources agree and 2 when the file set, address, size,
or digest differs (including a missing curated manifest). Only the discovery
page is compared by its extracted archive links: byte changes are printed as
informational while link changes fail; terms, layouts and archives remain
byte-compared.
The explicit `--update-manifest` flag retains its replacement behavior.

Downloads are sequential, with at least two seconds before every request attempt,
including a retry. The User-Agent supplies the repository contact URL.
Existing raw files are never overwritten. HTTP 401, 403 or 429 stops downloads;
an access challenge also stops downloads. Timeouts and server errors have at most
one retry. Completed downloads retain
individual provenance sidecars even if a later request fails; interruptions are
recorded. Each run reads back its outputs.
The environment's prescribed cache and temporary-directory configuration applies.

## Tables and meaning

- `leases.json`: exactly the issue's eight columns. `approval_date` and `gwi_pct`
  are arrays aligned to `panel_values.json` current owner rows, in source order.
  Approval is assignment approval; effective date is lease commencement.
- `owners.json`: every recorded owner row for these leases, including terminated
  assignments. `SN_LSE_OWNER`, owner group, aliquot, assignment dates and source
  `ASSIGNMENT_PCT` remain present. Percentage units are 0–100, never fractions.
- `operators.json`: designated-operator rows, preserved separately to avoid
  multiplying owners through a many-to-many join. Designation dates remain present.
- `panel_values.json`: structured current owner/operator records and separately
  labeled actual expiration and expected expiration dates. No actual expiration
  is inferred from expected expiration or a primary term. Surface area and its
  source unit code remain present.
- `panel_values.html`: generated escaped display with plain headers and one line
  per current owner, retaining serial, reported group, company and percentage;
  unresolved names show their source reason. Its digest and size are included
  in the extract manifest.
- `registry.json` / `missing.json`: explicit registry and source-presence outcomes.
- `source_schema.json`: verified source aliases, positions, lengths and parsed
  scalar types. Published layouts govern parsing; the existing conceptual
  [lease dictionary](../../../../docs/knowledge-base/bsee/data-dictionaries/leasing/lease-fields.md)
  provides context, rather than a literal ASCII contract.
- `extract_manifest.json`: source row counts and readback hashes for derived files.

Only assignment status `C` enters current ownership. `H`, `P`, `T` and blank
remain in history. Percentages are never added across owner groups or aliquots.
Company names represent the unique unterminated Company (All) name at retrieval,
including on historical rows; they are not names reconstructed as of assignment.
Unresolved or ambiguous names remain null with an explicit reason. Empty current
owner or operator collections also carry a reason in panel values.

The BSEE disclaimer states that the working database may contain errors and is
not a legal document or for navigational use. No explicit license grant is stated
on the download page. This snapshot is public research evidence; legal title and
current commercial interests are not established solely by these downloads.

## Lifecycle posters and Explorer

Run `python scripts/lower_tertiary/build_lifecycle_posters.py` in the repository
environment to refresh the posters, `_explorer.json` and `_leases.json` under
`reports/lower_tertiary/lifecycle/`. Each field view embeds the verified lease
records and links to the full JSON evidence, including source hashes and retrieval
times. The standalone exporter in `scripts/field_atlas/build_leases_sidecar.py`
uses the same join for a selected set of canonical field ids.

Lease membership comes from `config/fields.yml`. Individual block codes come
from `leases.json` by lease number. `operator_of_record_history` lists distinct
operator numbers and designation approval dates from `operators.json`, including
undated records. Assignment dates cannot establish an operator's tenure.
Working interests are the source assignment percentages for each current owner,
independent of any field-level partner split. Unknown actual expiry stays null
even when the expected date has passed.

## Freshness

The freshness scorecard records the completed retrieval and lease count under
`snapshots["bsee/leases"]`. The manifest records retrieval time only, so
source freshness remains unknown. The module scheduler date is
independent of this snapshot.

Offline fixtures are short recorded slices of the downloaded packages. The
fixed-width lease row is stored in a small fixture ZIP to retain source padding.
Fixture digests and source selection are recorded in `tests/fixtures/bsee/leases/provenance.json`.
