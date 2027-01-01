# Operator aggregation report-review policy

This list supports the public HSE aggregation contract in
[issue 420](https://github.com/vamseeachanta/worldenergydata/issues/420) and
[issue 416](https://github.com/vamseeachanta/worldenergydata/issues/416).
It is an optional report-review aid, not a commit hook, CI gate, legal clearance,
or proof of anonymity. Repository-wide identifier gates remain retired.

## Source and coverage

`operator_names` transcribes the first twenty rows of BSEE's
[Production by Operator Ranked by Volume](https://www.data.bsee.gov/Production/Files/Rank%20File%20Oil%202024.pdf),
PDRANKOP, edition 15-Oct-2026, page 1, January–December 2024, ordered by Total Oil.
The row count is the policy scope requested in issue 420, not an engineering
acceptance limit. This is an oil ranking, not a gas ranking or combined-energy
ranking. BSEE publishes this URL as a changing report. The edition was retrieved
on 22-Oct-2026, and all twenty selected labels were compared in source order.
No archived copy of the earlier cited edition was verified; the citation now
identifies the retrieved report. No production quantities are copied.

Source-truncated labels are retained as printed. `operator_aliases` includes
shortened public names from those rows, spacing variants of Exxon Mobil, and
BP America, WPX, EOG and OXY explicitly requested in issue 420. The latter are
policy additions, not assertions of ranking, ownership or corporate succession.

Nine aliases come from eight name changes and one merger recorded in
`TERM_REMARK` in BSEE's
[Company Detail raw data](https://www.data.bsee.gov/Company/Files/CompanyRawData.zip),
file `mv_companies_all.txt`, retrieved 24-Dec-2026.
The [BSEE company directory, p. 582](https://www.data.bsee.gov/Company/Files/1070.pdf#page=582)
gives the full name for 03362. The
[1965 ownership filing, p. 23](https://ocdimage.emnrd.nm.gov/Imaging/FileStore/santafeadmin/AO/19969/PSEM0505547691_6_AO.pdf#page=23)
records The Pure Oil Company's merger into Union Oil Company of California.

| Listed operator | BSEE company no. | Predecessor name in BSEE remark | Alias |
| --- | --- | --- | --- |
| Talos ERT LLC | 02899 | Energy Resource Technology GOM, LLC (2018) | Energy Resource Technology |
| Talos QN Exploration LLC | 03672 | QuarterNorth Energy LLC (2024) | QuarterNorth |
| Talos Petroleum LLC | 01834 | Stone Energy Corporation (2018) | Stone Energy |
| Talos Energy Ventures, LLC | 03026 | EnVen Energy Ventures, LLC (2023) | EnVen |
| Kosmos Energy Gulf of Mexico Operations, LLC | 03362 | Deep Gulf Energy III, LLC (2018) | Deep Gulf Energy |
| Woodside Energy (GOM) Inc. | 02010 | BHP Billiton Petroleum (GOM) Inc. (2022) | BHP Billiton |
| Union Oil Company of California | 00058 (merged into 00003) | The Pure Oil Company (1965) | Pure Oil Company |
| Hess Corporation | 00059 | Amerada Petroleum Corporation (date blank) | Amerada |
| Chevron U.S.A. Inc. | 00078 | California Oil Company (1965) | California Oil Company |

Table 1. Predecessor names from BSEE name-change and merger remarks.

`BHP` by itself is not listed, because in well reports it usually means
bottom-hole pressure. The remaining remarks for the listed company numbers
(for example Chevron Oil Company and Amerada Hess Corporation) are already
matched by an existing alias; the other listed operators have none.
Acquisitions recorded only outside BSEE, such as parent-company mergers, are
not included. A complete historical alias inventory is not established. Unlisted names,
misspellings, encoded text and indirect identifiers require manual review.

## Schema

The YAML mirrors the workspace list's section-of-entry format:

| Field | Meaning |
| --- | --- |
| `version` | Local schema version |
| `sources` | Public source title, edition where applicable, and URL |
| `default_severity` | `block` or `warn`; omitted means `block` |
| Rule sections | Lists of mappings, each containing a `pattern` |
| `pattern` | Nonempty literal text by default |
| `case_sensitive` | Boolean; omitted means false; literals also accept uppercase |
| `severity` | `block` or `warn`; omitted inherits the default |
| `regex` | Boolean extension; true explicitly enables Python regular expressions |
| `description` | Optional descriptive metadata; never printed |

Table 2. Policy metadata and rule fields.

Literal words are escaped and joined by one or more whitespace characters,
including line breaks, tabs and non-breaking spaces. Word boundaries prevent
short names matching inside longer words. Case-sensitive literals match their
as-written or all-uppercase spelling to retain detection in headings and tables.
Single-word aliases exclude lowercase terms, including those before a hyphen.
The ambiguous bridge-plug abbreviation produces a warning rather than a block.
Full operator names and multiword aliases still block regardless of case.
Lowercase single-word aliases are intentionally outside automatic detection;
warnings and indirect references require contextual review.

Placeholder rules match an uppercase single-letter or numeric label following
`operator`, `operators`, `company` or `companies`; only the keyword ignores case.
Quotes, Markdown emphasis, and a separating hyphen or colon are supported.
Lowercase letters and mixed alphanumeric labels remain outside this rule.
Unknown rule fields are rejected; descriptive metadata is permitted.
Shared metadata, including `exclusions`, is accepted; exclusions are deliberately
not applied inside the explicitly selected report directory. There is no whole-file bypass.

## Usage and results

Run from the project environment with Python, PyYAML and markdown-it-py
(installed with Rich) available:

```sh
bash scripts/legal/check-operator-aggregation.sh
```

The checker uses the shared policy alongside the operator list. It checks
`--workspace-denylist` first, then `WORKSPACE_DENYLIST`, then the
`.legal-deny-list.yaml` file in the checkout named by `FLEET_OPS_ROOT`.
A missing or invalid explicit policy stops the scan. Without an explicit
setting the checker looks for `.legal-deny-list.yaml` in the parent directory,
then in a fleet-ops checkout beside this repository, under the home workspace
or directly under the home directory. The local project list cannot replace
the shared policy. If no shared policy is available the checker exits with
status two.

`--reports` selects a report directory (default `reports/hse/`). `--operator-denylist` permits a
specific local policy version. Both lists are validated before any scanning;
each must supply at least one rule. An empty section is permitted only when
another section in the same policy supplies rules.

Every regular file under the report directory is read as UTF-8, including
machine-readable sidecars. Linked inputs, unreadable or binary files, invalid
policies, missing directories and empty directories produce an input error.
HTML entities are decoded in `.html` and `.htm` files. For `.md` and `.markdown`,
the checker scans the original text and a second copy parsed for inline
emphasis, code spans and escapes within each paragraph, heading or HTML
block, as the CommonMark block parser bounds it. Fenced and indented code blocks are not
inline-parsed, so a blank line inside a fence cannot pair two fences into one
code span; their text is still scanned raw. That copy first drops
block quote markers (`>`, nested or not) and the backslash of a backslash hard
break from each line, so a name wrapped by either is still matched. An
escaped backslash before a line end stays literal. Nested emphasis
and asterisks inside words follow CommonMark delimiter rules. Underscores
inside identifiers and code spans stay literal. Both passes report physical
source line numbers, including after multiline code spans.
Other formats are scanned as text. Images, PDFs, names split by
HTML elements and multiply encoded content require separate review.
The checker reports relative file locations and line numbers, without matched
text, rule descriptions or source-list contents.

Exit status is zero for no blocking matches (warnings may remain), one for
blocking matches, and two for invalid or unreadable input. These are CLI status
codes, not engineering criteria. Existing historical reports are not rewritten
by this tool. Findings require contextual review before publication; absence of
matches does not establish aggregation quality or statistical validity.
## Recorded memo scan, 19 Dec 2026

The checker was run on worldenergydata `main` at `41d7108` with this
repository's operator list and the shared workspace list at its 18 Dec 2026
revision (`9c450722`). Each memo was copied alone into an empty report
directory, so each result covers one file.

| Memo | File | Exit status | Result |
| --- | --- | --- | --- |
| Phase 0 exploration | `reports/hse/intervention-hse-patterns-2026-05-18.md` | 0 | No blocking match |
| Phase 1A pattern memo | Not written; deferred in the Phase 0 report | - | Not scanned |
| Phase 1B assessment | `docs/analysis/bsee/intervention-hse-phase1b.md` | 0 | No blocking match |
| Whole `reports/hse/` directory (14 files) | Default `--reports` | 1 | 4 blocking lines, all in `wrk013_hse_mishap_analysis.md` |

Table 3. Checker results by memo.

`tests/legal/test_operator_aggregation_memos.py` repeats the two memo scans in
CI with the local half of the union (this list and `.legal-deny-list.yaml`).
It also appends a listed operator name to each memo to show that the same
scan blocks.

The Phase 1A acceptance item is not met because the memo does not exist. When
it is written, it is to be scanned the same way before it is committed.

The 4 blocking lines were in two operator tables of the 2 Feb 2026 WRK-013 mishap
report (sections 2.2 and 4.3). They rank three operators by BSEE incident of
noncompliance count. On 19 Dec 2026 both tables changed to neutral wording: the
rows are labelled A, B and C in rank order under the column heading "Operator",
and every count is unchanged. The whole `reports/hse/` directory (14 files) then
returned exit status 0 with no blocking match, with the shared workspace list.
`test_operator_aggregation_memos.py` repeats that scan with the local lists.

A list built from one year's ranking does not cover historical reports that name
earlier large operators; such reports require manual review.
