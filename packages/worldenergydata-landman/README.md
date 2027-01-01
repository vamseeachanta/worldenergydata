# worldenergydata-landman

## Synthetic county records

`worldenergydata landman status` reports whether the installed package
contains the [county fixture](src/worldenergydata/landman/fixtures/county_records_v1.json).
The two fictional records come from the
[#924 implementation](https://github.com/vamseeachanta/worldenergydata/blob/0b71ce4eafdf8cb023a446956df98210535a071d/packages/worldenergydata-landman/src/worldenergydata/landman/fixtures/county_records_v1.json)
in this repository, retrieved on 21 December 2026 under the repository licence.

The freshness scorecard reports this example as `packaged` under fixture
readiness. It contributes zero live datasets and records and supplies no
refresh date. Live record search remains unavailable. Provider configuration
alone does not establish county coverage or ownership.

`landman` domain of the **worldenergydata** namespace, carved out as a uv
workspace member (ADR 0001 Phase 2 — domain-package split, #529).

Importable transparently as `worldenergydata.landman` once the workspace is
installed (`uv sync --all-extras`). Depends on `worldenergydata-core` for the
shared `worldenergydata.common` layer.

Recorder access and title-chain feasibility metadata are available through
`worldenergydata.landman.recorder_coverage`. See the
[county recorder coverage guide](../../docs/data-sources/onshore/county-recorder-coverage.md)
and the [offline example](../../examples/landman/recorder_coverage.py).
The catalog performs no record acquisition and makes no title-completeness claim.

## Provider and source labels

`worldenergydata landman providers` (table and `--format json`) and
`worldenergydata landman status --verbose` label each name:

| Label | Names | Meaning |
|---|---|---|
| Implemented | none yet | `search` can route to it |
| Synthetic fixture only | `fixture` | Packaged synthetic records, ownership, leases and one deed, offline; named explicitly |
| Not implemented | `county_records`, `drillinginfo`, `txdir`, `ogorgs`, `auto` | Accepted provider name; `search` fails with `PROVIDER_UNAVAILABLE` |
| Reference only | `county_reference` | Embedded county clerk details, shown by `county-info`; no record search |
| Configured only | `blm`, `state_gis` | Listed in `config/landman.yml`; `search` cannot route to them |

The `fixture` leases are reached through the Python API (`Landman.get_lease_records`),
the router (`data_types` `leases`) and `worldenergydata landman search --type leases`.
The CLI accepts `--owner` (the lessor), `--lessee`, `--section`, `--township` and
`--range` in any combination. Use positive whole numbers without leading zeros.
Append N or S for township and E or W for range. Every supplied filter must
match the same lease. The Midland example has a section and township but no
range, so adding a range excludes it. The Python API's `legal_description`
still matches the complete description, ignoring case and spacing.

`search --type all` means ownership. `--type title` and `--type deeds` refuse.
The `fixture` deed is reached through `Landman.get_title_records` and the router
(`data_types` `title`), filtered on owner name (the grantor or the grantee), grantor,
grantee, legal description and document number (the document id or instrument
number); the CLI does not search it yet.

The JSON keeps search providers under `provider_status` and the other package
sources under `source_status`, so the "N of M provider names work" count in
`status` covers search providers only.
