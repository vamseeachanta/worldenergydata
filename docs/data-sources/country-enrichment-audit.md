# Country enrichment identity and provenance audit

## Summary

This bounded audit follows issue #1164. Missing field links are excluded from
SODIR joins, existing observation columns retain their values and origins, and
an exhausted FeatureServer byte budget prevents another request. Australia
requires a non-blank textual well identifier and integer byte limits. Offline
regressions exercise repeated enrichment, changed access terms and remaining
budgets. Partial enrichment pairs imported values with their own origins and
rejects orphan evidence. These checks establish software behavior, not current
source permissions.

## Revision history

| Revision | Date | Change and reason |
| --- | --- | --- |
| Initial | 2026-10-21 | Record inspected coverage, correct observed identity and budget defects, and provide reproducible synthetic cases. |
| 1 | 2026-10-25 | Pair imported values with their own origins, reject orphan evidence, and define the shared-source limit for partial enrichment. |
| 2 | 2026-11-06 | Align synthetic fixtures and expectations with merged main: nullable reservoir measurements, Canada depth provenance and required SODIR attributes. |
| 3 | 2026-12-21 | Check caller-supplied SODIR terms before each bounded FeatureServer read. |
| 4 | 2026-12-24 | Add an optional aggregate byte budget to the Brazil ANP monthly and semester downloads. |
| 5 | 2026-12-24 | Add an optional aggregate byte budget to the Spain CORES workbook downloads. |
| 6 | 2026-12-24 | Add an optional aggregate byte budget to the Mexico CNH bulk workbook download, covering discovery and the workbook. |
| 7 | 2026-12-25 | Add an optional aggregate byte budget to the Nigeria NUPRC PDF downloads. |
| 8 | 2026-12-25 | Add an optional aggregate byte budget to the UKCS NSTA production download, covering every ArcGIS page. |

## Scope and method

The inventory searched the Australia, Brazil ANP, Canada, Mexico CNH, SODIR,
Spain, UKCS and West Africa packages for field-concept adapters, enrichment,
field joins and source clients. Detailed inspection was limited to the paths
below. Existing Brazil missing-name protection is retained. Tests use synthetic
identities and distinguishable values; no regulator rows are downloaded.

| Country path | Inspection and exercised behavior | Limits |
| --- | --- | --- |
| Australia `metadata/well_enrichment.py` | Exact explicit field/well links; missing identifiers cannot select a well; measured depth and coordinate origins survive repetition, empty input and unusable new measurements. | Datum transformation and automatic field matching are outside scope. |
| Australia `metadata/nopta_wells.py` | Full terms-byte digest checked before queries; a retained licence sentence with an appended automation ban stops queries. Later requests receive the remaining data-byte budget; exhaustion stops requests. | Access preflight responses have separate existing response caps; the aggregate budget covers query responses only. Current terms and redistribution rights are NOT_EVALUATED. |
| Brazil ANP `field_concept.py` | Existing null-name guards and deterministic metadata reduction; supplied measured depth and source survive repeated concept conversion. | The reducer returns source metadata without an origin map. New provenance inference is outside scope. |
| SODIR `datasets.py` | Both wellbore and production joins exclude null/blank source identities, reject conflicting supplemental rows, and preserve existing observation columns. Repetition retains source evidence. | No unit conversion or physical eligibility is inferred by the join. |
| SODIR `feature_service.py` | Remaining-byte transport caps, exact-budget terminal pages, and no request after aggregate exhaustion. | Optional full-document check before metadata and every data page. The caller supplies the reviewed digest and current bytes. Live terms remain unverified. |
| SODIR, Canada, Spain and UKCS `field_concept.py` | Repeated conversion of supplied metadata preserves depth and source evidence without mutating input. Canada appends `; water_depth=provided` to the supplied source; SODIR, Spain and UKCS retain the exact source string. | These are sparse converters, not re-enrichment functions. Arbitrary origin dictionaries are not mapped into FieldConcept. |
| Brazil ANP `production/anp_client.py` | Optional `max_bytes` caps a month or a whole semester: each month reads only the remaining bytes, a spent budget starts no request, and an over-budget reply writes no cache. | No reviewed-terms comparison; policy-change safeguards are NOT_EVALUATED. Without `max_bytes` the download is unbounded. |
| UKCS `production/nsta_client.py` | Response bodies were read whole with no byte cap. Optional `max_total_bytes` caps one `download()`: each ArcGIS page or CSV reply streams only the bytes earlier pages left, a spent budget starts no request, and an over-budget reply writes no cache. A cache hit costs nothing. | No reviewed-terms comparison; policy-change safeguards are NOT_EVALUATED. Without `max_total_bytes` the download is unbounded. |
| Canada `production/cnloer_loader.py` | Inspected loader consumes local or injected content; runtime downloading is documented as a follow-on. | Network policy checks are not applicable to this loader. |
| Spain `production/cores_source.py` | Optional `max_bytes` caps the workbook bytes of one download or a whole refresh: each workbook reads only the remaining bytes, a spent budget starts no request, and an over-budget reply writes no file. | The statistics page is not counted. No reviewed-terms comparison; policy-change safeguards are NOT_EVALUATED. Without `max_bytes` the download is unbounded. |
| Mexico CNH `bulk_client.py` | Each response was capped by `max_bytes`, but discovery and the workbook could each read it, so one download read up to twice the budget. Optional `max_total_bytes` caps one `download()`: the workbook reads only what discovery left, a spent budget starts no request, and an over-budget reply writes no file. | No reviewed-terms comparison; policy-change safeguards are NOT_EVALUATED. Without `max_total_bytes` each response keeps its own cap. |
| West Africa Nigeria `nigeria/nuprc_client.py` | PDF replies were read whole with no byte cap. Optional `max_total_bytes` caps every `download_pdf` call of one client: each PDF may read the remaining allowance plus one probe byte, a spent budget starts no request, and an over-budget reply is not cached. Cache hits and retried error bodies cost nothing. If an interrupted read leaves no reliable byte count, the client charges the remaining allowance plus the probe byte and starts no retry. | The report-index scrape (`list_report_urls`) is not counted. No reviewed-terms comparison; policy-change safeguards are NOT_EVALUATED. Without `max_total_bytes` the download is unbounded. |
| Mexico CNH and West Africa | No FieldConcept adapter or dedicated field-metadata enricher found in the inventory. | West Africa EITI API client and other normalization/lookup paths remain unexamined. |

BSEE, EIA, service-specific Canadian clients, legacy SODIR transport, Spain's
`production/cores_live.py` oil/gas merge, and non-country enrichment engines
remain unexamined. Discovery is not a claim of complete connector coverage.
A NOT_EVALUATED entry is not permission to fetch.

## SODIR access checks

For bounded FeatureServer reads, pass
`feature_terms=FeatureTerms(reviewed_sha256, current_path.read_bytes)` to
`SodirAPIClient`. Import `FeatureTerms` from `worldenergydata.sodir.feature_service`.
The digest must come from an independently reviewed document. The caller must
keep the local file current. A stale copy cannot detect a change on the website.

The client reads the document again before each metadata request and each
query page. Missing, blank or changed bytes stop the request, even if a licence
sentence remains intact. Completed pages retain `terms_sha256` in
`feature_observations`. A failed continuation returns no partial result.
The existing response budget applies to the data pages. Without a configured
check the client records no terms evidence. Legacy API methods remain outside
this check. A digest match alone cannot establish permission to collect data.

## Identity and observation policy

[pandas DataFrame.merge, API reference (2026), Warning and validate parameter](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.merge.html)
documents that two null keys match by default, and that a many-to-one merge
requires unique right-side keys. SODIR instead excludes null and blank source
keys, collapses equal supplemental rows, and rejects conflicting rows with
`pandas.errors.MergeError`. Numeric identities retain their type; literal text
such as `nan` remains a name. No coercion joins numeric and textual identities.

Existing observation columns are authoritative, including unknown values.
Only new columns are added. Filling an unknown observation from field metadata
would require a separate value/origin policy. This also prevents `_x`/`_y`
suffixes on repeated joins. The wellbore completeness denominator excludes its
own previously calculated indicator so repetition does not inflate it.

Supplemental origin entries are restricted to newly imported value columns.
Entries for retained values, including null observations, are discarded before
supplemental rows are compared. New entries extend the existing origin map
without changing its retained entries or mutating either input. Supplemental
origin maps are dictionaries or null; other forms raise `pandas.errors.MergeError`.
Null evidence establishes no origin. Output origin maps are copied recursively
per row, so changing one output's evidence cannot alter another row or an input.

An existing origin entry for an absent value cannot label an imported fallback.
A matched record with that ambiguity raises `pandas.errors.MergeError` and
requires correction of the observation/evidence pair before enrichment. A
non-null existing source without any observation columns also raises when
new values would be imported. These checks apply to every matched record;
unlinked records receive no supplemental evidence.

The shared `source` column describes retained observations when it already
exists. It does not establish the source of supplemental additions. A new
supplemental `source` is copied only when the input has no observation columns,
so all non-key values come from the supplemental row. If any observation column
is retained, including an unknown value, a supplemental source is omitted.
Sources for new values in such mixed records remain unestablished; the join
does not invent a per-value source schema.

The wellbore entry point intentionally imports only field identity, name,
operator and discovery year. Supplemental depths, sources and origin maps
are excluded by that projection. Existing observation values and evidence
remain intact; provenance-bearing supplemental values are handled by the
production entry point.

Australia's normalized well schema declares `well_identifier` as string or
null (`packages/worldenergydata-australia/src/worldenergydata/australia/data/nopta_well.schema.json`).
Nontext and blank identifiers are therefore ineligible for explicit linkage.
The spatial-reference identifier used by the tests comes from the existing
synthetic layer fixture, not a newly assumed datum code.

## Worked example: explicit links and preserved measurements

The inputs below are synthetic software sentinels, not engineering data. The
depths distinguish an observation from a fallback; no acceptance threshold is
applied. The calculation is an explicit left join: only the `linked` identity
selects metadata; the missing identity selects nothing. The observation depth
and origin already exist, so they remain authoritative.

```python
import pandas as pd
from worldenergydata.sodir.datasets import DatasetGenerator

records = pd.DataFrame({
    "field_id": ["linked", None],
    "water_depth": [12, None],
    "source": ["synthetic measurement", None],
    "value_origins": [{"water_depth": "measured"}, None],
})
fields = pd.DataFrame({
    "field_id": ["linked", None],
    "field_name": ["synthetic", "unlinked"],
    "water_depth": [99, 99],
    "source": ["synthetic fallback", "synthetic fallback"],
})
generator = DatasetGenerator()
result = generator.create_production_dataset(records, fields)
assert result["field_name"].fillna("missing").tolist() == ["synthetic", "missing"]
assert result.loc[0, "water_depth"] == 12
assert result.loc[0, "source"] == "synthetic measurement"
assert result.loc[0, "value_origins"] == {"water_depth": "measured"}
pd.testing.assert_frame_equal(
    result, generator.create_production_dataset(result, fields)
)
```

Hand answer: two input rows produce two output rows, one linked field name,
and the retained measured depth of 12 m. No depth is inferred for the unlinked
record. This combines the missing-link and repetition cases exercised by the
offline regression tests.

## Worked example: policy changes and byte budgets

For synthetic reviewed terms `Synthetic licence sentence.`, the test supplies
their SHA-256 digest as the reviewed evidence. Appending
`Automated access forbidden.` changes the full digest while retaining the
licence sentence. Expected data-query count is zero. Unchanged terms allow the
synthetic terminal query. This exercises the existing preflight through the
fetch entry point; it does not replace the production reviewed digest.

The byte-budget rule in issue #1164 is pure accounting:
`remaining = aggregate_limit - sum(length_of_previous_query_responses)`.
In the tests, a first page has length L and the caller provides L + R bytes.
For R = 1 the second transport cap is exactly one byte; for R = 0 no subsequent
request starts. A terminal response of exactly L bytes succeeds with budget L.
These caller-selected software counts are not source rate limits or engineering
acceptance values. Policy requests are separate from the data-query budget.

## Verification and remaining coverage

The regression files are `tests/unit/sodir/test_enrichment_links.py`,
`tests/unit/sodir/test_feature_budget_audit.py`,
`tests/unit/australia/test_enrichment_audit.py`, and
`tests/unit/audit/test_country_enrichment.py`. Expected rows, source strings,
depth sentinels and budget arithmetic are specified independently in their
docstrings. Network boundaries are blocked in transport tests. Existing Brazil
link tests and the tests of all changed modules are included in validation.

Earlier validation recorded 58 passing new regression cases. Partial-enrichment
validation added 15 SODIR cases, bringing the enrichment file to 51 cases.
Eleven new cases failed before their corresponding fixes; four positive cases
exercise complete imports, a later-row guard and the wellbore projection with
and without existing observations.

After main was merged at `5150ea26`, test-first verification reproduced six
failures: three Australia snapshot mismatches, Canada's source expectation,
and both SODIR continuation-budget cases. The Australia fixture now includes
null `reservoir_depth_tvd_m`, `reservoir_pressure_psi` and
`reservoir_temperature_f` fields for `kingfish`, `without_source` and
`field_alias`, matching main's shared model change at `cec8fa25`.
The existing null `flowline_liquid_rate_bpd` entries are retained. No existing
fixture value, input, recording metadata, field set or private attribute changed.
Canada's expectation includes `; water_depth=provided`, matching `b0539abf`.
The SODIR synthetic page now supplies `fldName` and `fldNpdidField` alongside
`OBJECTID`, satisfying `7e97799f` so the tests reach continuation-byte accounting.
Production source and requested-attribute validation are unchanged.

Post-merge targeted verification passed all 227 cases across Australia,
country conversion, SODIR enrichment links and continuation-byte accounting.
The Australia snapshot cases now pass. Whole-directory audit and SODIR
verification produced 57 audit passes and 1,040 SODIR passes, with two
failures in unchanged SODIR tests:
`test_batch.py::TestProcessDataCollection::test_sequential_all_success`
requires positive elapsed time but measured `0.0`, and
`test_storage.py::TestDataStorageInit::test_init_default` expects `data/sodir`
where Windows renders `data\sodir`. Neither is an Australia snapshot failure.
The targeted run used Python 3.12.13; the whole-directory result used Python
3.11.15 with existing offline dependencies after incomplete dependency sets
prevented earlier attempts from passing. All runs used
`PYTHONDONTWRITEBYTECODE=1`, `--noconftest` and `-p no:cacheprovider`, with
plugin autoload and configured coverage disabled. Socket connections were
blocked and relative test outputs were confined to disposable worktree scratch
space. The full repository suite and live-source access were not run.

No engineering coefficients, datum conversions or classification thresholds
are added. Existing conversion constants and classifications are outside this
audit. Remaining work is source-specific policy evidence for the connectors
marked NOT_EVALUATED, plus audit of the unexamined clients. Independent review
is required before maintainer merge; issue #1164 remains open for that coverage.
