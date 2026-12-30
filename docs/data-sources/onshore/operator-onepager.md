# Operator one-pager from the small-operator screen

One printed page per operator, built from the small-operator screen
(`small-operator-screen.md`) run on BSEE OGOR-A well production. The page states
what the public data show for that operator and what they cannot show. It
predicts no production gain and contains no economics.

## Revision history

| Revision | Date | Change and reason |
| --- | --- | --- |
| 1 | 2026-12-19 | First version for issue #1128: page content, display limits, one-page check and golden files. |

## Scope

Refs #1128; screen and OGOR-A input #1127; parent #1125.

- Input: the policy JSON of the screen and one or more headerless OGOR-A
  extracts, as for `python -m worldenergydata.analysis.small_operator_screen`.
- Output: `operator-<operator_no>.md`, `.html` (self-contained: inline CSS and
  SVG, no scripts, fonts or external requests) and, with `--pdf`, a PDF printed
  by headless Chrome.
- Any operator number in the registry of the supplied extract gets a page.
  Operators outside the policy's size band or without evaluated wells are
  shown as "not ranked" and do not count toward the rank total.
- Operators appear only by the number and name reported in OGOR-A.

## Page content

| Block | What it shows | Basis |
| --- | --- | --- |
| Summary | Oil wells in the extract, wells screened and excluded, wells at or over a threshold, BOEM fields, oil rate at the cutoff month, oil volume over the lookback, operator rank and score, validation gate status | Screen input and output |
| Production trend vs peers | Per month: operator total rate, operator median rate per well, peer median rate per well, wells reporting. Line chart of the two medians | Peers are wells of **other** operators in the same BOEM fields |
| Idle wells | Wells with zero oil at the cutoff after earlier production: last month with oil, rate that month, zero months to the cutoff, whether the screen's idle signal is triggered | OGOR-A volumes, screen idle signal |
| Top wells in the screen | Up to five of the operator's wells in screen rank order. Each signal: value ≥/< threshold; own value vs peer median, peer count. Idle: zero months; prior rate | Screen output, unchanged |
| What this data cannot tell you | Fixed statements plus the screen's own limitations | Always printed |
| Data sources and dates | Dataset and URL, retrieval date, each extract file with rows, month range and SHA-256, cutoff and lookback, policy source, digest of all inputs | Files as supplied |

The extract total and BOEM field counts include every well assigned to the
operator, including wells with production reported by lease. Wells without
a field share the `not captured` entry. Only production attributed to individual
wells contributes to rates, volumes, idle status and the peer trend. A field
represented only by lease records therefore appears in the summary and stays
out of the trend comparison.

Rates are calendar-day oil rates in barrels of oil per day (bopd), the monthly
volume divided by the days in the month. Volumes are stock-tank barrels (bbl)
as reported. Fractions (deficit, decline, step change, CV) are unitless. A
well's whole history is assigned to its operator of record at the cutoff.

### Gaps are explicit

A value that is not in the data prints as `not captured`, never as a dash or a
zero. A month without a report for a well is unknown, not zero; wells without
a report for the cutoff month are listed by API number. The retrieval date
prints as `not captured` unless `--retrieved` is given in YYYY-MM-DD format.

### The limitations section cannot be removed

`render_html(page)` and `render_markdown(page)` take no options. The fixed
statements in `CANNOT_TELL` are added at render time, so emptying the page's
own list does not remove them. A test checks both.

## One page

The HTML is laid out for US letter with 9 mm margins. To keep every page on one
sheet, the content is capped:

| Item | Limit | Beyond the limit |
| --- | ---: | --- |
| Top wells | 5 (`--top` 1 to 5) | Count of the rest is stated |
| Idle wells | 5 rows | "N more idle wells are not shown." |
| Fields listed | 4 | "and N more" |
| Trend months | 12 | Last 12 shown and stated |
| Extract files in the HTML footer | 2 listed | Summarised on one line; the Markdown copy lists every file with its full digest |

`test_html_prints_to_exactly_one_page` prints the fixture page and a synthetic
page filled to every limit (24 wells, 8 fields, 12 months, 10 idle wells,
17 extract files, a long operator name) and asserts one PDF page. The test runs
where Chrome or Chromium is on `PATH`. The command line exits 1 when `--pdf`
produces more than one page.

Chrome is called with `--no-pdf-header-footer`; without it Chrome prints the
date and the `file://` path on the page.

## Command

```bash
make onepager-ogor PYTHON="uv run python" \
  POLICY=examples/analysis/small_operator_screen_ogor_config.json \
  OGOR_CSV="data/economics/julia_life_to_date/raw/ogora20*.csv" \
  OPERATOR=00276 RETRIEVED=2026-10-14 OUT_DIR="$TMPDIR/onepager"
```

or

```bash
PYTHONPATH=src:packages/worldenergydata-bsee/src uv run python \
  -m worldenergydata.analysis.small_operator_screen.onepager \
  --input examples/analysis/small_operator_screen_ogor_config.json \
  --ogor-csv data/economics/julia_life_to_date/raw/ogora20*.csv \
  --operator 00276 --retrieved 2026-10-14 --out-dir "$TMPDIR/onepager" --pdf
```

The existing `make onepager` target is the Texas RRC operator screen and is
unchanged. Generated pages are not committed; write them to a caller-selected
location.

## Worked example: public Julia extract (WR627)

The provenance-tracked extract `data/economics/julia_life_to_date/raw/`
(retrieved 2026-10-14 per its `sources.json`) holds one field with one
operator, 00276, reported as EXXON MOBIL CORPORATION. Cutoff 2026-06,
12-month lookback. The example uses [inferred well vintages](small-operator-screen.md#public-julia-extract-wr627).
Without those dates the page shows "not ranked: no evaluated wells".

| Item | Value |
| --- | --- |
| Oil wells in extract | 5 |
| Wells screened / excluded | 5 / 0 |
| Wells at or over a threshold | 0 |
| BOEM fields | BSEE:WR627 (5 wells) |
| Oil rate at 2026-06 | 22,121.2 bopd from 5 reporting wells, 5 above zero |
| Oil, 2025-07 to 2026-06 | 8,141,731 bbl |
| Operator rank in screen | 1 of 1 (score 1.00, field HHI 1.00) |
| Validation gate | NOT_EVALUATED |

There is no other operator in WR627 in this extract, so every peer median in
the trend block prints as `not captured`. This is the expected result for a
single-operator extract and is not a finding about the operator. The example
shows the layout and the inputs; it is not a small-operator result.

## Fixed test sample and golden files

`tests/unit/analysis/test_operator_onepager.py` uses the synthetic OGOR-A
sample `tests/unit/analysis/fixtures/ogor_small_sample.csv` (fictional
operators) and the synthetic well dates and policy of the OGOR screen tests,
cutoff 2024-03. Hand values
for operator 00002 are in the module docstring, for example 23.2 bopd at the
cutoff (2 × 310 bbl / 31 d + 100 bbl / 31 d) and 2,230 bbl over January to
March 2024. The rendered Markdown and HTML for that operator are compared with
`tests/unit/analysis/fixtures/onepager/operator-00002.md` and `.html`. To
refresh them after an intended change, run the module with
`WED_UPDATE_GOLDEN=1` and review the diff.

## Not done here

- PDFs on the shared analysis host are not produced by this change; run the
  command there.
- Gas wells are not paged; the screen ranks oil wells only.
- Retrieval dates are passed by hand; they are not read from a dataset's
  `sources.json`.
