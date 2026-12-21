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
