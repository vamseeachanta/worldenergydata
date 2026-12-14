# Defence layers in US offshore investigation reports, 2015 to 2024

Which defences the public record can identify: the nine cause boxes on every BSEE incident report,
against the probable and contributing causes written in the district investigation reports. The
parsing code is `worldenergydata.hse.investigation_reports`; this folder holds the build script,
the committed inputs and the outputs.

## Sources

- Incidents: the 13 BSEE incident workbooks used by `examples/bsee/hse_incident_review` (7,958
  incidents dated 2013 to 2024); an incident has no coded cause when none of its nine cause fields
  is set.
- Reports: the BSEE district investigation reports listed for incidents dated 2015 to 2024, read
  3 Dec 2026. `data/report_manifest.csv` lists all 450 with URL, SHA-256 and status: 426 read, 22
  not retrievable (dead links on retired BSEE hosts or HTTP 404), 2 not readable as Form BSEE-2010.
  The PDFs are public and are not committed.

## Reproduce

```
python examples/bsee/hse_defence_layers/build.py --raw <13 workbooks> --reports <report PDFs> \
    --out <output folder> [--cache records.json] [--kit <ix_toggle v2 folder>] \
    [--head <house-style head> --code-commit <sha>]
```

Reports are matched by SHA-256 and read with `pdftotext -layout` (poppler). The build stops if a
listed PDF is missing or a report's date does not match its key.

## Method

- Block 9 (block 8 before 2018) of each report gives the same cause boxes as the workbooks; blocks
  18 and 19 give the investigator's probable and contributing causes.
- **Defence layers.** One model read blocks 18 and 19 of each report blind, as text only, against
  `data/defence_layer_rubric.md`, and named every layer the text attributes a cause to:
  individual, team, company, equipment (`data/defence_layer_labels.csv`). A report can name
  several layers or none. A second model, reading 60 randomly chosen reports blind against
  the same definitions, agreed on 54 of 60 label sets (Cohen's kappa 0.89 to 0.97 by layer;
  the company layer rests on only 10 labels in the sample).
- The form has a box for human error and one for equipment failure, set against the individual
  and equipment layers; no box exists for team or company defences.

## Limits

- District investigations cover about 6 % of reported incidents and are chosen by BSEE, mostly
  for severity; the layer shares describe investigated incidents only.
- A layer not named in the written causes is not shown to have held.

## Outputs

| File | Content |
|---|---|
| `output/silent_share_by_year.csv` | Incidents and investigated reports with no checked cause box, by year |
| `output/layer_counts.csv` | Reports naming each layer, and reports with the matching box checked |
| `output/codes_against_layers.csv` | Layers named, by the combination of boxes checked |
| `output/figure-1.html`, `output/figure-2.html` | SVG charts in the ix_toggle v2 markup |
