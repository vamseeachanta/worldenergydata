# Landman diligence pack

The offline generator assembles explicitly cleared evidence into a human-facing,
self-contained HTML report and a separate JSON summary. It reports observations
and gaps, without assigning ownership, underwriting scores, reserves, depletion,
environmental clearance, or infrastructure access rights.

## Revision history

| Revision | Date | Change and reason |
| --- | --- | --- |
| initial | 2026-10-20 | Introduce the normalized evidence contract, report generator and synthetic example to expose missing coverage. |
| clarification | 2026-10-20 | Clarify the UTC cutoff and issue date, output layout and reproduction across checkout line endings. |
| evidence binding | 2026-12-19 | Add the evidence-bundle verifier (#916): observations are derived from identified records in extracts whose bytes match the declared SHA-256. |

## Scope and source basis

The report covers asset/location, wells, production, pressure/depletion,
permits/completions, infrastructure, HSE/environmental overlays, and
lease/title/mineral availability. All sections appear even without evidence.
An observation-bearing section is `OBSERVATIONS_ONLY`; an empty section is
`NOT_EVALUATED`. Neither is a passed diligence check. Gaps and cautions remain
visible alongside supplied observations.

The contract implements #916, with acquisition and coverage dependencies #910
(data inventory), #911 (U.S. onshore matrix), #912 (source discovery), #913
(public land), #914 (county/title feasibility), and #915 (join readiness).
No inventory or matrix artifact is invented when those inputs are unavailable.
The report includes their required reference entries with `NOT_EVALUATED` and
the relevant issue reference until an actual artifact is supplied.

Existing source documentation remains authoritative for upstream limitations:

- [State well-database source catalog](../data-sources/onshore/state-well-databases/source-catalog.md)
  (2026), pressure-data availability and state-specific source descriptions.
- [Texas pressure observations](../data-sources/onshore/texas-rrc/pressure-observations.md)
  and [Kansas pressure observations](../data-sources/onshore/kansas-kgs/pressure-observations.md)
  (2026), observation provenance and test-type boundaries.
- [Texas field-atlas reports](../data-sources/onshore/texas-rrc/field-atlas-reports.md)
  (2026), separate HTML/summary convention and infrastructure caveats.
- Source code integration points: `worldenergydata.texas_rrc.reports`,
  `worldenergydata.kansas_kgs`, `worldenergydata.analysis.underpressured_screen`, and
  `worldenergydata.landman`. These are references, not imports or readiness claims.

## Run

From a repository checkout with the package importable:

```bash
PYTHONPATH=src python -m worldenergydata.underwriting \
  examples/underwriting/input.json diligence-output/pack
```

The destination must be new. The command reads the supplied input only and
creates `index.html` and `summary.json`. It neither downloads nor refreshes
upstream datasets. No existing output is overwritten. For a relocated report,
set `--repository-url` to the public repository root URL; the default relative
root suits the example's directory layout. Repository document links require
that layout or the supplied root URL; the report's text and tables work offline.

## Input contract

See the complete [example input](../../examples/underwriting/input.json).
Unknown fields and section keys are rejected to make typing errors visible.

| Field | Meaning |
| --- | --- |
| `asset` | Display identifier, not a sourced location claim. Location facts belong in observations. |
| `as_of` | UTC evidence cutoff date and issue date. A re-issue advances this date while retaining earlier observation dates. |
| `revision`, `revision_note` | Issue identifier and description of the change and reason. Retain prior issued reports. |
| `previous_revisions` (optional) | Earlier revision/date/change rows, copied unchanged before the current row. IDs must be unique and dates chronological. Re-issues supply the complete prior history. |
| `sources` | Source declarations with unique ID, kind, materialization status, explicit publication clearance, citation, URL, timezone-aware retrieval timestamp, SHA-256, license, coverage and caveats. |
| `observations` | Section, subject key, label, unchanged value, unit, source ID, row/document locator and observation date. Include the period and scope in the label or locator. |
| `gaps` | Additional section-specific missing evidence or unresolved joins. |
| `references` | Data inventory, U.S. onshore matrix, and source modules/issues, each with status, note and link if available. |

Source statuses use #910's vocabulary: `downloaded`, `derived`,
`configured-only`, `partial/error`, `missing`, and `private/legacy`.
Observations require `downloaded` or `derived`; configuration and partial
artifacts cannot supply facts. `private/legacy` is rejected entirely.
Other unavailable sources may be listed as provenance only, with caveats and
no observations. Their existence does not make any report section evaluated.

Source kinds are `regulator`, `lease`, `title`, `mineral`, `infrastructure`,
`hse`, and `synthetic`. Non-synthetic sources require the caller's
`publication: public-approved` declaration. Synthetic sources require
`publication: synthetic` and cause a prominent report banner. This declaration
is an input boundary, not an automated legal review. Source clearance, rights,
row selection, raw-byte digest verification and public-safe wording must be
reviewed before preparing the input. Do not put private records into the input.

Regulator, infrastructure and HSE source kinds cannot populate the
lease/title/mineral section. Actual lease/title/mineral observations require
their own explicitly classified source. Even then the report supplies evidence,
not an ownership or title conclusion. Cross-source joins must be performed and
qualified upstream: the generator preserves subject keys and never associates a
lease-level volume with wells by proximity or an unpaired list.

Observation values must be nonempty text or finite numbers, with units (use
`text` or `identifier` for nonphysical values). No unit conversion is performed.
Repeated observation identities are rejected rather than silently double
counted. Different source records for the same well remain distinct observations;
they are not counted as distinct wells. Retrieval and observation dates cannot
follow the UTC evidence cutoff date, which is also the issue date.

Links permit public HTTP(S) URLs without embedded credentials and repository
paths under `docs`, `src`, `packages`, or `examples`. Filesystem URLs, parent
traversal and executable URL schemes are rejected. All report text is HTML
escaped. Reports include no scripts, remote styles, or raw embedded JSON.

## Evidence bundles: verified extracts to a normalized input

`build_pack` accepts observations as the caller states them, and only checks a
source digest's syntax. The evidence-bundle step closes that gap for small
extracts: it reads each declared extract, checks its bytes against the declared
SHA-256, and derives every observation from an identified record in it. The
caller names the record; the caller cannot supply the value, unit, date,
subject or label.

```bash
uv run python -m worldenergydata.underwriting.evidence_bundle \
  examples/underwriting/evidence-bundle/bundle.json diligence-output/verified
uv run python -m worldenergydata.underwriting \
  diligence-output/verified/input.json diligence-output/pack
```

The first command writes `input.json` (the normalized input above) and
`receipt.json`. The receipt lists the bundle digest, each extract's path
relative to the evidence root, its SHA-256 and byte count, how many of its
records were used, and the SHA-256 of `input.json`. The second command's
`summary.json` reports `input_sha256`, which equals the receipt's
`normalized_input_sha256`, so the report traces back to verified bytes.
Neither file holds a local machine path or a timestamp.

The [example bundle](../../examples/underwriting/evidence-bundle/bundle.json)
maps the four records of a synthetic
[extract](../../examples/underwriting/evidence-bundle/extracts/synthetic.json)
to the same four observations as the example input.

| Bundle field | Meaning |
| --- | --- |
| `schema` | `worldenergydata.underwriting.evidence-bundle/1`. |
| `pack` | `asset`, `as_of`, `revision`, `revision_note`, `gaps`, `references` and optional `previous_revisions`, as in the input contract. |
| `sources` | The input contract's source fields plus `artifact`: the extract path relative to the evidence root. `downloaded` and `derived` sources need an artifact and their `sha256` is verified against it; other statuses must not declare one and stay provenance only (receipt `verified: false`). |
| `observations` | `section`, `source_id`, `record_id`. Optional `subject`, `label`, `value`, `unit`, `observed_on` restate the record for review and must equal it exactly (`12` and `12.0` differ). |

An extract has `schema` `worldenergydata.underwriting.evidence-extract/1` and a
`records` list; each record carries `record_id`, `subject`, `label`, `value`,
`unit` and `observed_on`. The normalized locator is `<artifact>#record=<record_id>`.

The step refuses, and writes nothing, when: an extract's bytes differ from the
declared digest; a JSON object repeats a member; a source or record ID repeats;
a record is mapped twice (same extract digest and record ID, even under
different source names); a mapping names an unknown source or record; a
restated field differs; a schema version is unknown; an artifact path is
absolute, contains `.`/`..` or a backslash, or resolves (after symlinks)
outside the evidence root; the output directory exists; or an input changes
before the closing re-hash. `build_pack` then applies every rule of the input
contract to the result. The evidence root defaults to the bundle's directory
(`--evidence-root` overrides it). The step reads at most 10 extract files,
each at most 1 MB, and 5 MB in total with the bundle; these are operational
read limits, not engineering criteria. Larger sources need a separately
reviewed extract. Nothing is downloaded.

A digest match proves the extract bytes are the ones declared. It does not
prove the extract was transcribed correctly from the regulator's file, that the
source may be published, or that coverage is complete; those remain reviewed
declarations.

## Inputs and method

The committed example is **synthetic**, not downloaded regulator data. Its
invented inputs are one location observation, two well-identifier observations,
and a lease-level monthly oil observation of **12 bbl**. This value is a chosen
test input, with no engineering coefficient or acceptance implication. The
example has no pressure, permit/completion, infrastructure, HSE, or title data.
The inventory and matrix artifacts were not supplied.

There are no engineering equations or acceptance limits. The independent hand
calculation is simply row counting: one location row plus two well rows plus
one production row equals **four supplied observations**. The oil value stays
**12 bbl**. No production summation across periods or allocation to wells occurs.
All five empty sections are `NOT_EVALUATED`. Production additionally carries an
explicit gap about well allocation.

The synthetic source digest identifies the invented observation list, encoded
as UTF-8 JSON with sorted keys and compact separators: `json.dumps(observations,
sort_keys=True, separators=(',', ':')).encode()`. The summary's `input_sha256`
identifies the complete input file bytes. The generator verifies source digest
syntax, but does not open external artifacts to verify declared source digests.

## Worked answer

Open the [HTML diligence pack](../../examples/underwriting/index.html).
The [machine-readable summary](../../examples/underwriting/summary.json) remains
a separate artifact. Tests regenerate both from an LF-normalized input copy and
require byte equality after normalizing committed output line endings to LF.
Both LF and CRLF checkouts are exercised; the summary digest identifies the
LF-normalized input bytes for this comparison. Normal generation continues to
hash the exact supplied input bytes.

The answer supports requesting the missing evidence, not an investment or legal
decision. Obtain the inventory and matrix, qualified pressure observations,
permit/completion records, spatial overlays and independently sourced lease,
title and mineral records. The existing production observation cannot close
any ownership gap. Pressure and depletion remain unevaluated without test
basis, datum and comparability review.

## Verification and remaining work

Contract tests cover independent row-count expectations, unchanged measurements,
all report sections, source clearance, missing provenance, unsafe URLs, escaped
markup, nonfinite values, duplicate observations, date bounds, reproducible
artifacts, CLI execution and preservation of existing outputs.

Slice 1 supplies normalized evidence validation and explicit gaps. Slice 2
supplies the HTML report, separate summary and offline command. Slice 3 supplies
the synthetic worked answer and regression tests. Slice 4 supplies the
evidence-bundle verifier, which binds observations to verified extract records.

## Public lease example

The [New Mexico report](../../examples/underwriting/blm-nm/index.html) uses the
[archived BLM lease record](../../tests/unit/landman/test_blm_capture.py) for
NMNM105504584. The state, case disposition, acreage and production status come
directly from the record. No well or production volumes have been linked.
See the [field definitions and BLM terms](../data-sources/onshore/blm-capture.md).

To reproduce it, run the evidence-bundle command above with
`examples/underwriting/blm-nm/bundle.json` and a new output folder. Run the
report command on the resulting input with another new folder and
`--repository-url https://github.com/vamseeachanta/worldenergydata/blob/main/`.
The [receipt](../../examples/underwriting/blm-nm/receipt.json) links the
extract to the [summary](../../examples/underwriting/blm-nm/summary.json).
The regression test also compares the four values with the archived fields.

Checklist for further real-source packs:

- reviewed public extracts, each with its source URL, licence and retrieval date;
- extract bytes verified by the evidence-bundle step, receipt kept with the pack;
- the data inventory (#910) and U.S. onshore matrix (#911) referenced, or left `NOT_EVALUATED`;
- joins qualified upstream (#915) where the pack relies on them;
- every missing domain left visible as a gap;
- independent secret and publication checks before the pack leaves the repository.

Extending coverage to well and production records remains dependent on reviewed inventory/matrix artifacts and qualified
public source extracts from #910--#915. Native raw-data adapters, engineering
depletion calculations, legal opinions and automatic source-rights decisions
remain later work.
