# Field Infrastructure Bundle Contract

Contract version: `field-infrastructure-bundle-v1`

This contract exposes field-level BSEE infrastructure joins to products.
It is designed for early engineering workflows: host/tieback screening,
pipeline and riser/appurtenance inventory, FMP/MCP measurement context,
decommissioning scope, and document retrieval queues.

## Build Command

```bash
worldenergydata bsee infrastructure-bundle \
  --field "Stones" \
  --output reports/bsee/field_infrastructure/stones
```

The command defaults to downloaded local BSEE data at:

`/mnt/ace/worldenergydata/data/modules/bsee/bin`

Override when needed:

```bash
worldenergydata bsee infrastructure-bundle \
  --field "Julia" \
  --data-root /mnt/ace/worldenergydata/data/modules/bsee/bin \
  --output reports/bsee/field_infrastructure/julia
```

## Output Files

| File | Product use |
|---|---|
| `field_context.json` | Field name/code, leases, area/block anchors, operators, average water depth. |
| `structures.csv` | Platforms/FPSOs, FMP measurement locations, MCP systems, platform decom records. |
| `pipeline_segments.csv` | Pipeline segment inventory from scanned map indexes and decom rows. |
| `pipeline_locations.csv` | Route/location rows for matched segment IDs. |
| `appurtenances.csv` | Nonblank `PPL_APURT_TYPE` rows, including riser/tie-in/manifold-style evidence when present. |
| `documents.csv` | Scanned pipeline-map, ROW, and plan document index queue. |
| `engineering_summary.json` | Counts, route bounds, appurtenance types, and contract version. |

## Required Evidence Columns

All CSV outputs preserve:

- `source_table`
- `join_key`
- `evidence_confidence`

Evidence confidence values:

| Value | Meaning |
|---|---|
| `direct` | Source row directly describes the asset or location. |
| `inferred` | Row is linked by lease, area/block, segment, or complex and needs engineering review. |
| `document_index` | Row points to a scanned document or plan index; retrieve the document before using as design basis. |

## Engineering Caveats

- There is no dedicated first-class BSEE bin table named for jumpers,
  risers, or umbilicals in the current local mirror.
- Riser evidence can appear in `appurtenances.csv` through
  `PPL_APURT_TYPE`.
- Umbilical and flowline evidence can appear in `pipeline_segments.csv`
  through product codes and endpoint names such as `UMB`, `UMBE`, `UMBH`,
  `UBEH`, `PLET`, `PLEM`, `manifold`, `FLET`, `HIPPS`, `UTA`, and `MFLD`.
- Treat `documents.csv` as a retrieval queue. Do not treat scanned-document
  index rows as final design evidence until the source map, plan, or ROW
  file has been reviewed.

### Lifecycle asset navigation

Build the Stones bundle at the location above before running the site builder.
The published Stones pipeline card then links to a field register with structure
records, expandable segments, component evidence and a link back. Both the
context and summary must name the same field as the overview. An incomplete or
mismatched bundle stops the build. With no local bundle the overview stands alone.
Only overviews with the `<!-- field-register -->` marker opt in. A segment key
does not establish ownership by a host or a connection to a particular well.

The package also lists each structure with the segments whose published endpoint
(`origin_*` or `destination_*`) carries the structure's name, area code and block
number, linked to that segment's component details. Rows of one complex share
their links; an endpoint that matches more than one complex, or structures with no
complex ID, is listed as unresolved. Such a link is `inferred` evidence: it does
not establish ownership, flow direction or a connection to a particular well. The
scanned pipeline-map index publishes no endpoint names, so its rows are never
placed under a structure.

Each structure carries a schematic symbol for its `structure_type` family.
The families group BSEE's published Structure Type Code values
([Field Values for Platform Structures](https://www.data.bsee.gov/Main/HtmlPage.aspx?page=platformStructuresFields)):
fixed (`CAIS`, `CT`, `FIXED`, `WP`), floating (`FPSO`, `MTLP`, `SEMI`, `SPAR`,
`TLP`), mobile (`MOPU`) and subsea (`SSANC`, `SSMNF`, `SSTMP`, `UCOMP`). BSEE
lists MOPU only as "Mobile Production Unit"; its decommissioning study
([TAP 738, Decommissioning Methodology and Cost Evaluation](https://www.bsee.gov/research-record/tap-738-decommissioning-methodology-and-cost-evaluation),
ICF, 2015, section 3.4, p. 3-5) describes the common MOPU as a jack-up whose
legs stand on the seabed, while floating units are sometimes called MOPUs too,
so its label reads "Mobile production unit (jack-up or floating)". Only rows
with `asset_type` `platform_structure` are classified; measurement-point,
commingling, borehole and decommissioning rows, any other value and a missing
type get the "unmapped" symbol. The symbols carry no dimensions or design
particulars.
