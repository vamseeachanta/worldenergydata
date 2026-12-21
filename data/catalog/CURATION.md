# Curation standard

**Publish a figure only for the scope its evidence supports.** Start a dataset
as `draft`. A directory name alone cannot promote it.

1. **Define the record.** Give each dataset a schema file or a named entry
   in its module's `schema.yaml`. Specify the row unit, key, column names,
   types, units, allowed values and nullable fields. Keep observed facts
   separate from calculations and assumptions. Leave unknowns blank. Zero
   requires evidence.
2. **Keep the evidence.** Record a primary source URL and ISO access date
   per row, directly or through a stable key into a source table. Cite the
   page, section or row for ambiguous values. Keep source vintage separate.
   Record licence and distribution limits in [the catalog](curation.yml).
   Withhold restricted payloads. Keep only permitted metadata and links.
3. **Make it repeatable.** Provide a loader and a test per dataset. Check
   keys, units, dates, missing fields, duplicates, coverage, count and at
   least one source-backed value. Test failure on invalid input. Record
   exclusions and reconcile counts before publishing a total.
4. **Check freshness.** Run `python scripts/curation_report.py` before use.
   Review stale or unknown inputs and older rows in mixed-date tables.
   The report uses the latest documented refresh or access, never checkout
   time. Daily, weekly, monthly, quarterly and annual reviews flag after
   2, 10, 45, 100 and 400 days. Recheck static snapshots for a new edition
   and on-demand inputs before reuse. Log the actual check date.
5. **Correct in public.** In the dataset README append the date, stable key,
   field, old and new public values, reason, citation, access date and affected
   articles or tools. Reference the change in the commit. Keep restricted
   values out of the log. Rerun the loader, tests and downstream summaries.
6. **Promote after review.** Set `status: curated` once the schema, evidence,
   rights, freshness and tests pass for the stated scope, gaps are explicit,
   and a refresh owner and cadence are recorded. Return disputed records to
   draft until resolved. A curated sample still has a defined population.

## Maintaining the catalog

[Dataset table](CATALOG.md) | [Road map](../../docs/databases-roadmap.md)

Edit `curation.yml` and [source registry](source-registry.yml) alongside the
data. Module defaults apply unless a record overrides them. Owner jobs are
maintenance tasks. Series and review intervals without an existing assignment
are proposed. File references are module-relative or repository paths.
Counts exclude headers. Null means unavailable. Mesh collections count files.
Schema contracts, logs outside the inventories, previews and documentation
are outside the dataset count.

The report joins by repository path, preferring curation records, then
`data/catalog.yaml`, then `data/catalog/data-catalog.yml`. Use `--json` for
all resolved fields. The module scorecard has its own reporting date.
After a pending PR merges, verify the landed files and counts, replace
the branch reference with tracked status and review for promotion.
Set `report_date` and regenerate the table with
`python scripts/curation_report.py --as-of YYYY-MM-DD > data/catalog/CATALOG.md`.
