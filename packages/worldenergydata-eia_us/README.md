# worldenergydata-eia_us

`eia_us` domain of the **worldenergydata** namespace, carved out as a uv
workspace member (ADR 0001 Phase 2 — domain-package split, #529).

Importable transparently as `worldenergydata.eia_us` once the workspace is
installed (`uv sync --all-extras`). Depends on `worldenergydata-core` for the
shared `worldenergydata.common` layer.

The reviewed method inventory, counted search and synthetic production adapter
boundary are documented in
[method-overlap.md](src/worldenergydata/eia_us/docs/method-overlap.md).
