# Vessel Hull Models - Asset Inventory

> Last Updated: 2026-12-21
> Source and licence of every file: [`provenance.csv`](provenance.csv) (issue #2346). No file has a recorded licence.

## Provenance and licence

`provenance.csv` lists each of the 190 data files with its SHA-256, source set and the evidence for it, licence status, units, date and copy group. It is rebuilt with `python -m worldenergydata.vessel_hull_models.provenance build`, and `check` (run by the unit tests) fails when a file is added, removed or changed without the register. Nothing has been deleted.

| Source set | Files | Evidence | Licence |
|---|---:|---|---|
| OrcaWave validation against WAMIT, cases 2.1 to 3.3 (`docs/modules/orcawave/L00_validation_wamit/`) | 62 | folder names give the vendor's validation case numbers and program versions (OrcaWave v11.0, WAMIT v7.3 and v6.4S); OBJ headers carry the GDF titles, for example `TEST01.GDF -- circular cylinder` | not found |
| OrcaWave examples L01 to L06 (`orcaflex_examples/L_diffraction/`, `orcawave/examples/`) | 82 | folder names; OBJ headers `Rhino->WAMIT file export (mesh)` and `OrcaWave auto-generated control surface mesh` | not found |
| OrcaFlex examples K02 and K03 (`orcaflex_examples/K_renewables/`) | 24 | folder names; OBJ headers include `gdf created by manipulating UMaineSemi.gdf` | not found |
| Previews (`hulls/converted_gdf/previews/`) | 15 | images named after the converted shapes; renderer not recorded | not found; follow their source shapes |
| `hulls/sea_cypress.obj` | 1 | header `# Rhino` and material library `Sea Cypress_0.25 Mesh_Binary.mtl` (not in the repository); originator, operator and IMO number not recorded | not found |
| `marine_components/` | 5 | hand-made placeholder shapes; author not recorded | not found |
| `csv/rig_hulls/sample_rigs.csv` | 1 | citations name fleet pages and class records without an address or retrieval date | not found |

Table 1. Source sets. The vendor of the example and validation sets is Orcina (OrcaFlex, OrcaWave), as the folder names show. The [example catalogue](https://www.orcina.com/resources/examples/) covers the K and L series. The [validation overview](https://www.orcina.com/news/orcawave-validation/) describes the WAMIT comparisons. These collection references were checked on 21 December 2026. They do not identify the original download date or prove a byte match to a particular archive. Redistribution permission for the converted shapes and previews remains unverified.

- **Units.** The GDF converter writes coordinates as they are in the GDF and drops the GDF length unit (ULEN), so no converted shape records its unit.
- **Dates.** `_metadata.json` gives 19 Jan 2026 as the modified date of the converted files. All files entered the current Git history on 23 Nov 2026; earlier history is archived outside the repository.
- **Copies.** Of 174 shapes (OBJ and MSH), 81 are distinct. The other 93 are exact copies and take 16 526 965 bytes. Each copy names the file to keep: a path without `%20` first, then the first path in sorted order. 40 files sit in folders whose names contain `%20` in place of spaces; each is an exact copy of a file in a folder named with spaces. The L05 column, keystone and pontoon meshes (MSH) are byte-identical to the L04 ones, although their OBJ files differ in the header line only. No code reads a particular file. The package's `list` command and `hulls_path` setting search the folder, so a deletion would change only what they list.
- **Owner decision (open).** Whether the vendor files may stay in this public repository, and which copies to delete, is for the owner (#2346).

## Available Hull Models

### 1. Sea Cypress (Floating Production Vessel)

| Property | Value |
|----------|-------|
| **File** | `hulls/sea_cypress.obj` |
| **Source** | Orcawave diffraction analysis |
| **Original** | Rhino export (0.25 mesh resolution) |
| **Vertices** | 13,536 |
| **Faces** | 4,331 |
| **File Size** | 2.5 MB |
| **Units** | Meters |
| **Quality** | Engineering (CFD/hydrodynamic grade) |

**Notes:**
- High-quality mesh suitable for wave diffraction analysis
- Exported from Rhino CAD software
- Includes material definitions (MTL file reference)

---

## Marine Components

Small-scale components for mooring and subsea visualization:

| File | Type | Description |
|------|------|-------------|
| `marine_components/anchor.obj` | Mooring | Anchor geometry |
| `marine_components/buoy.obj` | Mooring | Surface buoy |
| `marine_components/chain_link.obj` | Mooring | Chain link segment |
| `marine_components/manifold.obj` | Subsea | Subsea manifold |
| `marine_components/valve.obj` | Subsea | Subsea valve |

**Note:** These are simplified/placeholder models, not engineering-grade.

---

## Related Engineering Tools

The following tools in the workspace can consume hull geometry from this collection.

### MarineTraffic API
Vessel specification lookup by IMO/MMSI number. Provides dimensions (LOA, beam, draft), vessel type, and flag data to enrich hull model metadata.

### Parametric Hull Generation
Wigley hull and Series-60 parametric formulas can generate hull geometry for vessels where 3D models are unavailable. These are engineering reference tools (Tier 2) that produce derived data — outputs stay in the engineering analysis repo, not here.

### Mesh Processing
Blender automation pipeline for hull mesh cleanup, format conversion (STL, OBJ, PLY, GLTF), and CFD preparation.

---

## Acquisition Status - GOM Installation Vessels

| Vessel | Operator | Type | IMO | Status |
|--------|----------|------|-----|--------|
| Sleipnir | Heerema | Crane | 9781400 | ⬜ Not acquired |
| Thialf | Heerema | Crane | 8757740 | ⬜ Not acquired |
| Saipem 7000 | Saipem | Crane | 8767350 | ⬜ Not acquired |
| Pioneering Spirit | Allseas | Single-lift | 9593505 | ⬜ Not acquired |
| Seven Borealis | Subsea 7 | Pipelay | 9426941 | ⬜ Not acquired |
| Sea Cypress | ? | FPV | ? | ✅ Available |

---

## Next Steps

1. **Search free 3D repositories** (SketchFab, GrabCAD) for installation vessel models
2. **Generate parametric hulls** using Wigley/Series-60 formulas for unavailable vessels
3. **Integrate MarineTraffic** for vessel specifications (LOA, beam, draft)
4. **Build visualization pipeline** for interactive 3D viewing
