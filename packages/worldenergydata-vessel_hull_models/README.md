# worldenergydata-vessel_hull_models

`vessel_hull_models` domain of the **worldenergydata** namespace, carved out as
a uv workspace member (ADR 0001 Phase 2 — domain-package split, batch 4, #529).

Importable transparently as `worldenergydata.vessel_hull_models` once the
workspace is installed (`uv sync --all-extras`). Depends on
`worldenergydata-core` for the shared `worldenergydata.common` layer, and on
`worldenergydata-vessel_fleet` for the curated drilling-rig dataset that the
rig-hull loader enriches.

## Data: fetched, not committed

No hull file is committed (desk decision 22 Dec 2026, #2496): none had a stated
right to redistribute. The shapes converted from Orcina's OrcaFlex and OrcaWave
examples are rebuilt on your machine from Orcina's own archives:

```bash
python -m worldenergydata.vessel_hull_models.orcina_fetch fetch
```

This downloads the archives, converts each named GDF with this package's
converter, checks every OBJ and MSH against the SHA-256 in
`_data/orcina_manifest.csv`, writes them under
`data/modules/vessel_hull_models/` (ignored by Git) and renders the previews
(matplotlib needed). The register `data/modules/vessel_hull_models/provenance.csv`
keeps one row per file, with its decision (LINK or REMOVE) and source address;
see `INVENTORY.md` there. The data folder is resolved at runtime via
`worldenergydata.common.data_resolver` (`WED_DATA_ROOT`, or the workspace-root
`data/` directory). No unit test needs the fetched files.
