# worldenergydata-baker_hughes

`baker_hughes` domain of the **worldenergydata** namespace, carved out as a uv
workspace member (ADR 0001 Phase 2 — domain-package split, batch 5 final tail, #529).

Importable transparently as `worldenergydata.baker_hughes` once the workspace is
installed (`uv sync --all-extras`). Depends on `worldenergydata-core` for the
shared `worldenergydata.common` layer.

## Workbook input rules

| Input | Accepted | Otherwise |
| --- | --- | --- |
| Dates | `YYYY-MM-DD`, month-first `M/D/YYYY`, or a date cell at midnight without a timezone | `ValueError` with the field and row |
| Blank pivot date | Kept as missing; the report marks date coverage incomplete | Summary date headers cannot be blank |
| Labels (country, state, basin and the other text columns) | Text or blank, kept exactly as written | Numbers, true/false values and dates raise `ValueError` with the field and row |

Table 1. Cell rules for `load_pivot_table`, `load_summary` and `generate_report`.

Each date is read on its own, so row order cannot change its meaning. If a source
uses day-first dates, numeric dates, times or numeric state codes, confirm its
convention and convert the cells to a date or text label first. The loader does
not guess a format, pick a timezone, cut off a time or turn a code into a label.

A summary state is a label, not a unique key. Repeated, blank and total-like
labels (for example `Total`) are kept in order and are **not** detected, so adding
up all rows can count rigs twice. A `complete` status covers only the checks it
lists; it does not show that rows are unique or independent.

## Distributed documentation

The wheel and source archive include the
[knowledge pack](src/worldenergydata/baker_hughes/docs/agent-pack.md) so readers
can check how this version handles workbook cells and where its checks stop.
The pack is a draft. Independent verification of the source workbooks remains
open in #1336.

The source archive includes this README. The wheel uses it as the package
description. The [date parser inventory](docs/date-parser-inventory.md)
compares other packages and stays in the repository.
