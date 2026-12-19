# Workbook date parsing in this repository

Ten product files besides Baker Hughes let pandas guess a date format for at least
one date, and two state their format. This list records where the pattern
occurs. It does not show that any of them reads a date wrongly today; that needs a
check against each source workbook.

Candidates are the Python files at `ec9e15427` that contain both `read_excel` and
`to_datetime` (20 files; the issue plan counted 25 at `e7f791dcd`). Each was
classified by reading its `to_datetime` calls, not by running it.

| File | Lines | Date format | Note |
| --- | --- | --- | --- |
| `packages/worldenergydata-baker_hughes/.../baker_hughes/loader.py` | 280, 339 | Inferred | Fixed with #1863 |
| `packages/worldenergydata-bsee/.../bsee/analysis/field_revenue.py` | 102 | Inferred | `Month`; a value that cannot be read becomes blank |
| `packages/worldenergydata-bsee/.../bsee/analysis/financial/data_loader.py` | 114, 237, 435, 450, 484 | Inferred | Month, spud, total-depth and price dates; a value that cannot be read becomes blank. Line 376 states `%Y-%m` |
| `packages/worldenergydata-bsee/.../bsee/analysis/ratified_day_basis_comparison.py` | 49 | Inferred per cell | `format="mixed"`; a value that cannot be read becomes blank |
| `packages/worldenergydata-bsee/.../bsee/fieldreserves_loader.py` | 125 | Explicit | `%b-%Y`; an unreadable value raises an error |
| `packages/worldenergydata-bsee/.../lower_tertiary/v30_reproducer.py` | 100 (199 explicit) | Inferred | Price `Month`; production dates use `%Y%m` |
| `packages/worldenergydata-mexico_cnh/.../data/loaders/excel_loader.py` | 205 | Inferred | A value that cannot be read becomes blank |
| `packages/worldenergydata-pipeline_safety/.../importers/phmsa_importer.py` | 220 | Inferred | One value at a time |
| `scripts/all_fields_economics.py` | 71 (45 explicit) | Inferred | Price `Month`; production dates use `%Y%m` |
| `scripts/extract_all_well_data.py` | 39, 40 | Inferred | Spud and total-depth dates; a value that cannot be read becomes blank |
| `scripts/extract_julia_well_data.py` | 27, 28 | Inferred | Spud and total-depth dates; a value that cannot be read becomes blank |
| `scripts/julia_field_granular_economics.py` | 77, 88, 89 (70 explicit) | Inferred | Price `Month`, spud and total-depth dates |
| `scripts/lower_tertiary/build_drilling_insights.py` | 78 | Explicit | `%m/%d/%Y` |
| tests/modules/bsee/... (6 files) and tests/unit/reporting/test_export.py | - | Test or analysis copy | Not product loaders |

Table 1. Candidate files. "Inferred" means pandas chooses the format. Where an
unreadable value becomes blank, a bad date is dropped without an error.
