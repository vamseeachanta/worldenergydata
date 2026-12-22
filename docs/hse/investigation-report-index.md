# BSEE investigation report index

## Summary

BSEE publishes district and panel investigation reports as PDFs linked from two
listing pages. The [monthly HSE refresh](monthly-refresh.md) stores the links of
those pages (`links.json`) with their retrieval time. This index reads the
stored links, takes the incident date, area and block and lease that each link
states, and matches every report to a record of the BSEE incident investigation
file (`mv_acc_investigations.txt`). The equipment failure table then carries a
`report_url` for each matched incident.

## Revision history

| Revision | Date | Change and reason |
|---|---|---|
| [#1931](https://github.com/vamseeachanta/worldenergydata/issues/1931) | 2026-12-19 | Index, match rule, outputs and `report_url` in the equipment failure table, so counts typed only by event can be followed to a report that states the cause. |

## Run

```sh
python -m worldenergydata.hse.report_index \
  --sources-root "$WED_HSE_SOURCES_ROOT" \
  --incidents <extracted>/IncInvRawData/mv_acc_investigations.txt \
  --out-dir <output folder>

python -m worldenergydata.safety_analysis.equipment build \
  --sources sources.json --out-dir out/ \
  --report-matches <output folder>/report_matches.csv
```

`--sources-root` is the external output root of the monthly refresh. The index
reads `bsee_district_reports_listing/latest.json` and
`bsee_panel_reports_listing/latest.json`, and the `links.json` of the month each
points to. A missing listing is named in the counts file; the run stops only when
neither listing is present. Inputs and outputs stay in external storage, not in git.
No request is made and no report is downloaded.

## What a link gives

Read from the URL file name first, then from the visible link text.

| Field | How it is read |
|---|---|
| Incident date | Forms seen on the BSEE pages: `25-Dec-2024`, `13sep19`, `oct-11-2017`, `nov-13-21`, `5-31-2024`, `09112019`, `20170911`, `dated-052419`. A date without a year is not read. |
| Area and block | A Gulf of America OCS area code followed by a block number (`MC 437`, `gc432`, `HI A-334`), or an area name followed by a block (`main-pass-block-30`). Platform suffixes (`A`, `CC`) are dropped, and so is the `A` of an east or south addition, since BSEE writes such blocks both ways. |
| Lease | `OCS-G 24055`, `ocs-g-24055`, `G01083`, `OCSA0483`, written `G24055`. |
| Incident type | A fixed word list (`fatality`, `injury`, `fire`, `explosion`, `loss_of_well_control`, `gas_release`, `pollution`, `collision`, `lifting`, `mooring`, `riser_jumper`) found in the link. It is not a cause. |

Operator, contractor, vessel and facility names are not written to any output.
Several BSEE file names contain an operator name; the URL is kept as the citation
and the link text is not written. This follows the issue rules and the
[source registry](source-registry.md), and is why the index has no operator or
facility column.

On the 450 district report URLs in
`examples/bsee/hse_defence_layers/data/report_manifest.csv` (listing read
2026-12-03), the date and block read from the file name agree with the
hand-entered listing values for 410 of the 426 dated rows. Most of the 16 others
are disagreements between the file name and the listing table, for example a
block written `940` in one and `94` in the other; the incident file decides those.

## Match rule

The rules are tried in order; the first that gives exactly one incident wins.

| `match_basis` | Rule | `confidence` |
|---|---|---|
| `date+area_block` | Same incident date, same area and block | `high` when the record's PANEL_DISTRICT equals the report kind, else `medium` |
| `date+area_block+kind` | Several records share date and block; one has the report's kind | `high` |
| `date+lease` | Same date, same lease | `high` |
| `area_block+date_1d` | Same area and block, date one day either side | `low` |

A report is unmatched when it states no date (`no_date`), no area, block or lease
(`no_area_block`), matches no record (`no_incident`) or matches several equally
(`ambiguous`, with the candidate keys). Several same-day records on the block do
not stop the lease rule: a report that also states a lease is matched by it. The incident key is the one the
equipment failure table uses: `date|military time|lease|area block`.

## Outputs

| File | Columns |
|---|---|
| `report_index.csv` | `report_id` (first 12 hex of the URL's SHA-256), `report_kind` (`district` or `panel`), `incident_date`, `date_basis` (`url`, `link_text` or blank), `area_block`, `lease`, `incident_type`, `url`, `source_id`, `listing_retrieved_utc` |
| `report_matches.csv` | `incident_key`, `incident_year`, `incident_type` (the agency `ACCIDENT_TYPE`), `report_id`, `report_kind`, `report_url`, `match_basis`, `confidence` |
| `unmatched_reports.csv` | `report_id`, `report_kind`, `incident_date`, `area_block`, `lease`, `url`, `reason`, `candidates` |
| `unmatched_incidents.csv` | All records that no report matched, including those without a district or panel designation: `incident_key`, `incident_year`, `panel_district`, `incident_type`, `status` |
| `report_counts.json` | Listing provenance (month, listing URLs, retrieval time, `links.json` SHA-256), incident file digest, match counts by basis and reason, and by incident year: incidents, incidents with a report and the share |

The summary counts every unlinked record in `unmatched_incidents`. The
`unmatched_investigated_incidents` subset has a district or panel designation.
A missing or unreadable date leaves the year blank in the unmatched table.
These records count toward `undated_incidents` and the input total. The annual
shares use only dated records.

## Limits

- Only what a link states is read; a report whose file name and link text give
  no date or block stays unmatched until a person reads it.
- The one-day rule catches file names dated a day off the incident; it can also
  pick a different incident on the same block. Its matches are marked `low`.
- The incident file lists investigations, not every incident, so the share by
  year describes investigated incidents only.
- The panel listing source keeps links to `/panel-investigation/` pages and PDFs
  (`config/hse/monthly_sources.yml`); a panel page whose title has no date or
  block is listed as unmatched.

## Tests

`tests/unit/hse/test_report_index.py`: 21 real report URLs checked by hand
against their file names, the agreement floor on the report manifest, and a
synthetic listing root and incident file covering each match basis and each
unmatched reason. `tests/unit/safety_analysis/equipment/test_equipment_failure.py`
covers the `report_url` fill. No network is used.
