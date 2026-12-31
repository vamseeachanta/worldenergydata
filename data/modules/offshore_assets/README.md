# Offshore reference data availability

## World field list of 2014 (public)

[Fields](curated/world_fields_2014.csv) | [Depth check](curated/world_fields_2014_depth_check.csv) | [Notes](curated/WORLD_FIELDS_2014.md) | [Schema](schema.yaml)

The 7 August 2014 snapshot has 2,149 fields in 82 countries.
After screening, 1,715 fields have a water depth. Fluid, discovery
year and first production year are withheld. Public lists confirm 277
fields. Of 238 regulator comparisons, 201 (84.5%) agree within 5%.

AceEngineer compiled the facts from public pages. Each row carries its
historical subseaiq.com address. The [notes](curated/WORLD_FIELDS_2014.md)
record the owner's publication decision, corrections, later regulator checks
and remaining uncertainties.

## Withheld

The rest of the historical offshore asset data set is held privately pending
redistribution review. The raw fields, production facilities, hosts, rigs,
jackups, centroids, coverage and crosswalks remain withheld. Notices beside the
former CSV locations identify the unavailable inputs.

The later contractor jackup replacement is also withheld: retained input bytes,
field-level extraction records and redistribution clearance are not established.
Publicly accessible pages alone do not establish redistribution permission.

`worldenergydata.field_development.data_availability.load_withheld_dataset(name)`
raises `DatasetUnavailableError` for each withheld public dataset.

## Loading a private copy

`load_subseaiq_fields()` reads the public 2014 table when no setting is made.
Set `WORLDENERGYDATA_OFFSHORE_ASSETS_DIR=/path/to/private/offshore_assets`
to select the directory containing `curated/fields.csv`. Alternatively, set
`WORLDENERGYDATA_PRIVATE_DATA_DIR=/path/to/private` to select its parent.
The dataset-specific setting takes precedence. With neither setting, the
readers of withheld tables look in `data/modules/offshore_assets`, which holds
no `curated/fields.csv`. A missing catalog or placeholder raises
`PrivateDataMissing`. Existing explicit CSV inputs remain
supported; supplying a path does not establish source rights.

## Independent regulator datasets

`curated/lt_reserves_discovery.csv`, `curated/lt_reserves_discrepancies.csv` and
`curated/LT_RESERVES_DISCOVERY.md` remain unchanged. Their basis is the
[BOEM Reserves Inventory Program](https://www.data.boem.gov/Main/HtmlPage.aspx?page=FieldReserves)
and [BSEE qualified fields](https://www.data.bsee.gov/Well/Qualified/Default.aspx).
Their companion source note records units, source versions and limitations.
No historical-scrape value is relabelled as a regulator observation.

## Catalog integration interface

`catalog_integration.CatalogEvidence(bundle)` provides exact-ID entity and record
views after bundle validation. Atlas extension fields carry optional
`research_evidence` with source URLs and scoped record groups; nonfield scopes
are exposed separately under `meta.catalog_extension.nonfield_entities`.
See the [reader guide and runnable synthetic example](../../../docs/data/angola-catalog-evidence.md)
for inputs, method, expected counts and publication limits.

`catalog_integration_schema.json` and the integration schemas in `schema.yaml`
define software interfaces; they contain no retained historical asset rows.
Explicit independent inputs remain supported by the integration API. The
historical catalog the integration reads (`curated/fields.csv` with its
digest) is not bundled; the default command-line reader needs a private copy.

Removing current payloads does not remove earlier Git objects or previously
published external copies. History and external-publication disposition remain
maintainer decisions.

## Public support and installation fleet

[Table](curated/support_fleet.csv) | [Schema](schema.yaml) | [Curation rules](../../catalog/CURATION.md)

The 16 December 2026 review covers 27 named vessels and three helicopter models.
Each hull counts once under its sampled role. The sample measures coverage.
It cannot establish market shares, geographic coverage or present availability.

| Role | Named hulls | Capacity per unit |
|---|---:|---|
| Platform supply (PSV) | 4 | Deck area in m² |
| Anchor handling tug supply (AHTS) | 4 | Bollard pull in tonnes |
| Subsea construction | 2 | Cargo deck in m² |
| Heavy lift | 3 | Crane lift in tonnes, including indicated tandem lifts |
| Pipelay | 2 | Pipe tension in tonnes |
| Cable lay | 2 | Combined carousel capacity in tonnes |
| Wind turbine installation (WTIV) | 4 | Main crane in tonnes |
| Saturation diving support (DSV) | 2 | Divers accommodated in saturation |
| Accommodation (floatel) | 4 | Beds |

Bristow's 30 September 2026 filing lists 57 S92, 30 AW189 and 54 AW139
aircraft across **all missions**, owned and leased. The filing does not split
each model by offshore assignment. Passenger counts are maxima. Build year
and flag do not apply to model aggregates.

Each row links to the specific fleet page, equipment sheet or filing. Prefer
the individual specification over availability listings. NOR and NIS denote
Norwegian registers. Delivery alone leaves build year blank. Historical
presentations describe the stated vintage. Check changes of operator, flag
and equipment quarterly. No source documents or historical scrape rows are
included.

Run `PYTHONPATH=src python -c 'from worldenergydata.offshore_assets import fleet_counts; print(fleet_counts())'`
from the repository root. The loader takes an optional CSV path.

## Continual improvement

Keep evidence for disputed field identities and track depth coverage separately
from agreement with regulators.
