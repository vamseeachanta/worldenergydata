# UK offshore incident counts

[Annual counts](../../data/modules/hse/uk_offshore/annual_counts.csv) cover
2016–2025. The Health and Safety Executive (HSE) marks 2025 provisional.
Each row gives one published count, the figure, the printed page (`page`),
the one-based PDF page (`pdf_page`) and the report link.

| Series | Figure | Printed page | PDF page | 2025 count |
|---|---|---|---|---|
| Dangerous occurrences | 8 | 14 | 16 | 184 |
| Hydrocarbon releases | 9 | 15 | 17 | 67 |
| Reported injuries | 10 | 16 | 18 | 99 |

Keep the series separate. The [2025 report](https://www.hse.gov.uk/offshore/assets/docs/hsr2025.pdf)
explains on page 13 that 53 of the 67 releases counted as dangerous occurrences.
The other 14 were reported only under the offshore directive. Page 16 reports
1 fatal and 98 non-fatal injuries. The tables exclude rates and the separate
breakdown of injury types. A zero means HSE printed zero.

The count tables are images. The [reviewed transcription](../../data/modules/hse/uk_offshore/reviewed.json)
records each category in year order and retains the source URLs, UTC retrieval
times and SHA-256 digests from 21 December 2026. Reuse follows the
[HSE copyright notice](https://www.hse.gov.uk/help/copyright.htm).
Contains public sector information published by the Health and Safety Executive
and licensed under the [Open Government Licence](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).

## Refresh

Use external storage for the [monthly collection](monthly-refresh.md).

```sh
python scripts/hse/refresh_hse_sources.py --output-root "$WED_HSE_SOURCES_ROOT" \
  --source uk_hse_offshore_statistics uk_hse_offshore_report --json
```

Check both source statuses for success or unchanged. Use the listing month's
`links.json` and the retained PDF path from the report manifest. For the
December 2026 collection the build is

```sh
python scripts/hse/build_uk_offshore_statistics.py \
  --links "$WED_HSE_SOURCES_ROOT/uk_hse_offshore_statistics/2026-12/links.json" \
  --pdf "$WED_HSE_SOURCES_ROOT/uk_hse_offshore_report/2026-12/hsr2025.pdf"
```

The builder checks the listing, PDF signature, digest and table coverage
before writing the 100 rows. It checks links whose filenames start with
`hsr` or whose text contains “Offshore Statistics and Regulatory Activity
Report”. The preface on printed page 2 uses `&` in place of `and`. Both
spellings trigger the check, even without “Annual” and on a generic link
such as `report.pdf`. To pass, the listing must use “Annual” followed by
the title with `and`, one four-digit year and an optional `(PDF)`. The check
ignores case and normalizes whitespace. Filenames starting with `hsr` must
follow the pattern `hsrYYYY.pdf` and agree with the title. A prefix such as
`New:`, a year range, a full date, a withdrawal notice or a filename such
as `hsr2026-revised.pdf` stops the build for review and leaves the existing
CSV unchanged.

When the [listing](https://www.hse.gov.uk/offshore/statistics.htm) changes
edition, update the PDF link in `config/hse/monthly_sources.yml` and collect it.
For a new or revised PDF, transcribe the count rows again, check each column
against the printed table and the totals against the narrative, and update
the source metadata, tests and inventory. Keep raw documents outside Git.
