# Rig specification sheets

Run from the repository root with the vessel fleet package and pdfplumber available.

```sh
python scripts/vessel_fleet/collect_rig_spec_pdfs.py
python scripts/vessel_fleet/fuse_and_deduplicate.py
```

The first command tries Noble and Seadrill scrape links, then uses the operator
manifests for missing or failed downloads. Transocean and Borr have manifests
only. The live cache under `.local/spec_cache/` lasts 30 days. Pass
`--pdf-root DIR` to replay archived `DIR/<operator>/<filename>` originals
offline. Each must match its manifest SHA-256. The batch reports parsed and
requested counts and returns a failure if any operator has no results or fewer
than 50 distinct sheets yield engineering fields overall.

The second command fuses the raw sources present in this directory. For a
full rebuild with the packaged fleet sources, stage them in a scratch directory
and keep the existing rig retention check enabled.

```sh
fleet=data/modules/vessel_fleet
package=packages/worldenergydata-vessel_fleet/src/worldenergydata/vessel_fleet/_data
mkdir -p "$fleet/.local"
work=$(mktemp -d "$fleet/.local/fleet.XXXXXX")
mkdir -p "$work/raw" "$work/curated"
cp -R "$package/raw/bsee_war" "$work/raw/"
cp -R "$package/raw/spec_pdf_dimensions" "$work/raw/reviewed_pdf"
cp -R "$fleet/raw/spec_details" "$fleet/raw/contractor_scrape" "$work/raw/"
cp "$package/curated/"{rig_hulls.csv,rig_name_links.csv,drilling_rigs.csv} "$work/curated/"
python scripts/vessel_fleet/fuse_and_deduplicate.py --data-dir "$work"
```

## Sources and coverage

The input [manifests](../../../packages/worldenergydata-vessel_fleet/src/worldenergydata/vessel_fleet/_data/raw/spec_pdfs)
identify 104 sheets across the four fleets, superseding the earlier inventory
of 102 links. The [scrape JSON](../../../packages/worldenergydata-vessel_fleet/src/worldenergydata/vessel_fleet/_data/raw/contractor_scrape)
dates from February 2026. Each `raw/contractor_scrape/*_fleet.parquet` row
records its page URL, retrieval date and linked sheet. Each
`raw/spec_details/*_pdf.parquet` row records the operator PDF address in
`DATA_SOURCE_URL`, original retrieval date in `COLLECTION_DATE` and
`PDF_SHA256`. Source licence is unknown for these public operator publications.
The tables contain extracted facts. PDF originals stay outside the current tree.

The initial run used the archived originals from repository revision
`b36db0452bb5592296a5fd2f73ca622abe2a0a0c`, verified against the manifests.
West Elara was absent. Six sheets had no extractable text and one Noble
table had shifted values. These supplied no priority-6 rows.

| Operator | Retrieved | Verified originals | Parsed |
| --- | --- | ---: | ---: |
| Transocean | 2026-07-12 | 27 | 27 |
| Noble | 2026-07-12 | 31 | 28 |
| Borr | 2026-07-13 | 29 | 25 |
| Seadrill | 2026-07-13 | 16 | 16 |

## Reading the fields

* PDF ratings are published values normalized to the units in the column name.
  `RAW_*` fields retain source dimensions. Draft conditions vary by sheet.
  See the [draft conventions](../../../packages/worldenergydata-vessel_fleet/README.md).
  Riser short-ton capacity, joint count, joint length and total length are
  separate. No total length is inferred from joint inventory.
* Inferred fields include the fleet-page rig classification from design or
  depth, and the use of main deck length and width as hull dimensions where
  `RAW_MAIN_DECK_FT` is present. Rig type and sheet owner in the PDF tables
  come from the corresponding operator's `extracted_specs.yaml` index.
* Missing fields are unknown. None of the verified text layers explicitly
  stated pontoon dimensions or column diameter and spacing. The parser accepts
  those labels when supplied. Hull envelope measurements cannot fill them.
* The deduplicator prefers manual entries (7), then PDF data (6), then fleet
  pages (5). The full rebuild stages older PDF rows under
  `reviewed_pdf` so that `spec_details` loads last at priority 6. This keeps
  explicit load-line labels that the older Parquet schema lacks. Use the raw rows to trace a value after fusion.
