# Vessel Hull Models - Asset Inventory

> Last Updated: 2026-12-21
> No hull file is committed here. A public repository keeps only files we may redistribute (desk decision 22 Dec 2026, #2496), and none of the 190 files had a stated right. 179 are rebuilt on your machine from Orcina's own published archives; the other 11 are removed. [`provenance.csv`](provenance.csv) keeps one row per file.

## Get the Orcina shapes

```bash
python -m worldenergydata.vessel_hull_models.orcina_fetch fetch                 # shapes and previews
python -m worldenergydata.vessel_hull_models.orcina_fetch fetch --no-previews   # shapes only
```

The command downloads nine archives from orcina.com (about 414 MB, cached in `~/.cache/worldenergydata/orcina`). It takes the named GDF from each and converts it with this package's GDF converter. It then checks each OBJ and MSH against the SHA-256 in the package manifest (`vessel_hull_models/_data/orcina_manifest.csv`) and writes it to the path the register lists. It stops if Orcina has changed a GDF. The 11 previews are rendered from the rebuilt shapes (matplotlib needed). PNG bytes depend on the matplotlib version, so previews are checked through their source shapes. Fetched files are ignored by Git (`.gitignore` here).

## Provenance and decision

`provenance.csv` lists each of the 190 files that were here: SHA-256 and size of the committed file, source set and evidence, licence status, where the terms were looked for, decision, source address (`source_url`), units, date and copy group. Rebuild it with `python -m worldenergydata.vessel_hull_models.provenance build`. `check` (run by the unit tests) fails when the register and the files differ. Rows of files no longer on disk are kept.

| Source set | Files | Evidence | Decision |
|---|---:|---|---|
| OrcaWave validation against WAMIT, cases 2.1 to 3.3 (`docs/modules/orcawave/L00_validation_wamit/`) | 62 | folder names give the vendor's case numbers and program versions; GDF titles in the OBJ headers | LINK: `R14290101-OrcaWave-Validation-Report.zip` |
| OrcaWave examples L01 to L06 (`orcaflex_examples/L_diffraction/`, `orcawave/examples/`) | 82 | folder names; GDF titles in the OBJ headers | LINK: example archives L01 to L06 |
| OrcaFlex examples K02 and K03 (`orcaflex_examples/K_renewables/`) | 24 | folder names; GDF titles in the OBJ headers | LINK: example archives K02, K03 |
| Previews of Orcina shapes (`hulls/converted_gdf/previews/`) | 11 | the image's mesh statistics match the shape | LINK: rendered from the fetched shapes |
| Previews `Body_1`, `Body_2`, `barge`, `simple_semisub` | 4 | `Body_1` and `Body_2` are output of our AQWA-to-OrcaWave test; `barge` and `simple_semisub` have no recorded source; none is in Orcina's archives | REMOVE |
| `hulls/sea_cypress.obj` | 1 | Rhino export; originator, operator and IMO number not recorded | REMOVE |
| `marine_components/` (anchor, buoy, chain link, manifold, valve) | 5 | hand-made placeholder shapes; author not recorded | REMOVE |
| `csv/rig_hulls/sample_rigs.csv` | 1 | citations name fleet pages and class records without an address or retrieval date | REMOVE |

Table 1. Source sets and decisions: 179 LINK, 11 REMOVE, 0 KEEP. Orcina's pages (examples, validation, privacy policy, read 21 Dec 2026) carry no licence or copyright text for these files, and WAMIT's licence page covers software only, so no redistribution right is assumed. Removed files stay in Git history.

- **Rebuilt bytes.** 162 of the 168 shapes rebuild byte for byte from Orcina's archives as retrieved on 21 Dec 2026. The other 6 differ from the removed copies: four are the K02 `hub` shape, for which Orcina's archive now holds another GDF (1,046 vertices, not 988), and two are an L02 copy under `orcawave/examples/` that does not match the GDF in Orcina's current archive (the copy under `orcaflex_examples/` does). For these the manifest records the rebuilt file's SHA-256 and the removed file's SHA-256 separately. The `hub` preview is drawn from the new shape, and the comparison grid shows Orcina shapes only.
- **Units.** The GDF converter writes coordinates as they are in the GDF and drops the GDF length unit (ULEN), so no converted shape records its unit.
- **Copies.** Of 174 shapes (OBJ and MSH), 81 were distinct. The fetch writes every listed path, including the 93 exact copies (40 of them under folders named with `%20`), so that each register row has its file.
- **Code.** No code or test read a particular file. The package's `list` command and `hulls_path` setting search the folder, so before a fetch they find no shapes.

## Removed placeholders

The marine components (anchor, buoy, chain link, manifold, valve) were simplified placeholder shapes, not engineering-grade. Sea Cypress was a Rhino export of a floating production vessel with no recorded originator. The sample rig CSV held five rows without source addresses. The rig-hull loader reads the curated `rig_hulls.csv` of `vessel_fleet`, not this file.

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

---

## Next Steps

1. **Search free 3D repositories** (SketchFab, GrabCAD) for installation vessel models, recording each licence before adding a file
2. **Generate parametric hulls** using Wigley/Series-60 formulas for unavailable vessels
3. **Integrate MarineTraffic** for vessel specifications (LOA, beam, draft)
4. **Build visualization pipeline** for interactive 3D viewing
