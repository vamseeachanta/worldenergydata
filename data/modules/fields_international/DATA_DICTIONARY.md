# International fields

[fields.csv](curated/fields.csv) is a selected inventory of 73 named units in
five countries. It contains 55 fields, five clusters, eight complexes and five
projects. Projects can include listed fields, so avoid summing across levels.
For example, the Shwe project already includes Mya and Shwe Phyu.

## Evidence and reuse

**Global Oil and Gas Extraction Tracker, Global Energy Monitor, March 2026 Release.**
[Tracker](https://globalenergymonitor.org/projects/global-oil-gas-extraction-tracker)
data are credited under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
The seed uses structured facts displayed on 31 public GOGET unit pages linked
in the rows. These pages can change independently of the release workbook.
No bulk workbook was obtained. GEM.wiki text has [separate terms](https://www.gem.wiki/Global_Gas_and_Oil_Extraction_Tracker_Methodology).
No narrative text, maps or report files are included.

Changes include selecting records, normalizing names and units, splitting the
Rajasthan block into individual fields, correcting dates and participants,
and adding primary records. The [source map](../../../docs/data-sources/international-fields-sources.md)
describes rights and gaps for national sources. Retain attribution when reusing
tracker data. The tracker licence covers only its contribution.

| Country | Cross-checked | Primary only | GEM only | Total | With annual output |
| --- | ---: | ---: | ---: | ---: | ---: |
| India | 11 | 12 | 1 | 24 | 13 |
| Pakistan | 10 | 0 | 1 | 11 | 9 |
| Bangladesh | 4 | 25 | 0 | 29 | 20 |
| Myanmar | 5 | 1 | 1 | 7 | 4 |
| Sri Lanka | 0 | 2 | 0 | 2 | 0 |
| Total | 30 | 40 | 3 | 73 | 46 |

## CSV schema, version 1

UTF-8, comma separated, header in loader order. The case-insensitive key is
`country` plus `field` for this snapshot. Blank cells load as `None` and
indicate unavailable, inapplicable or unresolved information. Never infer
zero production, no partners or current rights from a blank.

| Column | Type | Meaning |
| --- | --- | --- |
| country | required text | Country name |
| field | required text | Named reporting unit within country |
| unit_type | required enum | field, cluster, complex or project |
| basin | text | Sedimentary basin or reported subdivision |
| block | text | Licence or block at the cited date, pipe separated if multiple |
| setting | enum | onshore, shallow water, deep water or offshore when depth class is unresolved |
| operator | text | Operator in the cited record, possibly historical |
| partners | text | Other reported venture participants, pipe separated. Lists can be partial. |
| discovery_year | integer | Calendar year of discovery |
| first_production_year | integer | Earliest supported production of either stream for the named unit |
| hydrocarbon | required enum | oil, gas, oil and gas, or gas and condensate. Describes the resource. |
| status | enum | producing, suspended, ceased or discovered, as reported at source vintage |
| oil_value | number | Reported annual crude volume or full-year mean daily rate, nonnegative |
| oil_unit | enum | million bbl, thousand tonnes or bbl/d |
| oil_period | text | Source year or fiscal year for oil |
| gas_value | number | Reported annual gas volume or full-year mean daily rate, nonnegative |
| gas_unit | enum | million m3, million Sm3, Bcf, MMscf, MMcf/d or MMscf/d |
| gas_period | text | Source year or fiscal year for gas, independent of oil year |
| production_source | enum | primary uses source_url, gem uses gem_url. Blank if no output. |
| verification | required enum | cross_checked, primary_only or gem_only |
| gem_url | HTTPS URL | GOGET page for the unit or documented parent |
| source_url | required HTTPS URL | Main public record. Repeats gem_url on GEM-only rows. |
| supporting_urls | text | Space-separated HTTPS links for additional facts |
| accessed_on | required date | ISO YYYY-MM-DD of public evidence review for this row |
| notes | required text | Scope, evidence, exceptions and corrections |

**cross_checked** means a regulator, government, EITI or company publication
independently supports the identity and at least one attribute of a tracker
unit or resolves a component of a grouped unit. Other attributes can still
come from GEM. **primary_only** uses public reports directly without a tracker
match. **gem_only** awaits independent verification. Check production_source
separately. A cross-check of an operator alone does not verify production.

## Reading production

* Use the latest comparable observation located per stream in the cited
  material. YYYY is the source year without an assumed fiscal calendar.
  FYyyyy-yy is the fiscal interval ending in the second year. India and the
  2017-18 Myanmar report end in March, Bangladesh and Pakistan in June.
* Bcf means billion cubic feet. MMcf means million cubic feet. S or s in
  a volume unit denotes standard conditions. A /d suffix denotes the mean
  daily rate over the full year. No conversion, annualization or volume
  allocation is applied. Check reference conditions before comparing sources.
* Exclude capacity, cumulative volumes, sales, partial years, oil plus NGL
  and combined oil-equivalent figures. Keep condensate out of crude.
  The [KG-D6 history](../../../docs/data-sources/kg-d6.md) stays at block level.
  Some Indian assets only have provisional 2017-18 figures here.
* The 20 Bangladesh field volumes sum to 696.07 Bcf. The Hydrocarbon Unit
  prints 696.10 Bcf in table 4. Preserve the 0.03 Bcf discrepancy. The Shwe
  total reconciles the two blocks to the MEITI operator total. Yetagun uses
  the reconciled MMscf unit alongside table 42.

## Load and refresh

From the checkout root, run `PYTHONPATH=src python -m worldenergydata.international_sources.fields`
to validate the file and fail on future access dates or rows older than the
catalog's annual tolerance of 400 days. This measures review age. It says
nothing about the age of the published figures.

```python
from worldenergydata.international_sources.fields import load_fields

mj = load_fields(country="India", field="MJ")[0]
```

Review annually and after material changes in operators or status. Revisit
the linked tracker tables, then reconcile against the original reporting
unit in national publications. Document disagreements, update only reviewed
access dates and refresh counts and catalog metadata. Run the freshness
command and the tests in `tests/unit/international_sources/test_fields.py`.
