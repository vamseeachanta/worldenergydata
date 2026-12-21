# Per-field well tables

Each producing Lower Tertiary field with well timelines has a well table at
`reports/lower_tertiary/lifecycle/wells/<field_id>_wells.html` (issue #758).
The field life-cycle page's "well-level life-cycle timelines" link opens that
field's table, not the list of every well. The wells index
(`wells/index.html`) groups the timelines by field and links each group to
its table.

## Columns

One row per well, sorted by spud date, from `wells/_wells.json`: well slot
(linked to its timeline page), API number, spud, TD, drilling and completion
rig-days, first oil, cumulative oil (MMbbl), workover count and status.

- Rig-days are the V30 workbook's drilling and completion days, not calendar
  spans. See #1062 for the open question on the drilling-days basis.
- A dash means the facts have no value. Zero rig-days also show as a dash, the
  same rule the well pages apply: in the current facts every zero comes with
  no TD date, so it is a gap, not a zero-day well.
- The workover count uses the Workover card's rule: temporary abandonment and
  plug and abandon events are not counted (see
  [well-abandonment-milestones.md](well-abandonment-milestones.md)).

## Regenerating

```bash
# index and field tables only (no economics inputs needed)
python scripts/lower_tertiary/build_well_timelines.py --tables-only
# every well page, then the index and tables
python scripts/lower_tertiary/build_well_timelines.py
# field pages, so each links its own table
python scripts/lower_tertiary/build_lifecycle_posters.py
```

`tests/unit/lower_tertiary/test_field_well_tables.py` fails when the
committed index or tables differ from what the builder makes from
`_wells.json`. `scripts/build_pages.py` publishes the tables next to the well
pages, and the public link-graph test checks their breadcrumbs and links.
