# World field list of 2014

**The 7 August 2014 snapshot contains 2,149 fields in 83 countries and 836
facilities.** Of the 1,727 fields with a usable catalogue depth, 240 can be
compared with regulator depths. Of those, 203 (84.6%) agree within 5%.
The comparison covers Norway and the US Gulf. It cannot establish accuracy
elsewhere or current engineering conditions.

| Table | Rows | Contents |
|---|---:|---|
| [Fields](world_fields_2014.csv) | 2,149 | Name, location, depth in metres, fluid, dates, host type and public matches |
| [Facilities](world_facilities_2014.csv) | 836 | Name, operator, host type, location, depth in metres, fluid and status dates |
| [Depth check](world_fields_2014_depth_check.csv) | 240 | Catalogue depth, regulator depth, basis, source and difference |

## Origin and limits

AceEngineer compiled facts from public web pages. Each field and facility
cites its historical subseaiq.com address in `SOURCE_URL`. `SNAPSHOT_DATE`
dates the collection and `STATUS_AS_OF` dates the page's information when
known. The original pages are no longer reliably accessible. Treat
uncorroborated transcriptions as unverified. The corrections and public
matches below are later annotations.

The [owner's decision of 30 December 2026](https://github.com/vamseeachanta/worldenergydata/issues/2954#issuecomment-8206602962)
authorizes the abstracted field list. No other licence is claimed. The raw
export, descriptions, costs, pictures, contacts, host register, rigs, jackups,
centroids, coverage summary and crosswalks are excluded.

## Corrections and missing depths

Sources below were checked on 30 December 2026. The builder leaves disputed
water depths blank instead of substituting well depths or estimates. This
accounts for nine of the 422 missing field depths. The screen included
every field at or above 3,000 m and all facilities at that threshold.

| Row | Decision and evidence |
|---|---|
| Aje, OGF-0022 and OGP-0006 | Use Nigeria (NG) and retain YFP. The [OML 113 agreement](https://www.sec.gov/Archives/edgar/data/1029023/000119312504197144/dex102.htm) names the operator in §8.1.9. Neither 914 m nor 900 m was verified. |
| Huna, OGF-0943 | Use Brazil (BR). [JOGMEC, p. 5](https://journal.jogmec.go.jp/content/300521100.pdf#page=5) identifies Huna in BM-C-42 at 152 m. |
| Crawford, OGF-0502 | Use 1975 for discovery. [Petrofac](https://www.investegate.co.uk/announcement/rns/petrofac-ltd---pfc/re-investment-in-oil-field/1255150) identifies well 9/28-2 and production from 1989. |
| Alvheim, OGF-0058 | Withhold 410 m. The Sodir fixed-facility median is 124 m. A feet error is plausible since 410 ft converts to 125.0 m. |
| Dahoma, OGF-0531 | [Tullow](https://www.tullowoil.com/media/press-releases/dahoma-1-exploration-well-results/) gives 4,390 m total depth and 1,564 m of water. |
| Oki East, OGF-1485 | [ERHC](https://www.sec.gov/Archives/edgar/data/799235/000114036110001461/ex99_1.htm) gives 12,600 ft total depth (3,840.5 m) and 6,800 ft of water (2,072.6 m). |
| Yosemite, OGF-2122 | Withhold 3,414 m. [MMS, Deepwater Gulf of Mexico 2004](https://www.boem.gov/sites/default/files/boem-newsroom/Library/Publications/2004/2004-021.pdf) lists 4,150 ft (1,264.9 m) at GC516. |
| Benjarong, OGF-0234 | Withhold 3,220 m. [FAO, p. 347](https://www.fao.org/4/an020e/an020e.pdf#page=347) describes the shallow Gulf of Thailand. The exact well depth remains unverified. |
| San Marcos, OGF-1703 | Withhold 4,326 m. The [BSEE borehole export](https://www.data.bsee.gov/Well/Files/BoreholeRawData.zip) records 4,323 ft (1,317.7 m) for API 608174126700, MC983, in 2013. |
| Papa, OGF-1544 and Kina, OGF-1082 | Withhold both 3,000 m values. [ESRF, p. 7](https://esrf.or.tz/wp-content/uploads/2021/05/Discussion051.pdf#page=7) lists Papa-1 at 2,138 m. Kina's depth remains unverified. |
| Altair, OGF-0056 and Diamond, OGF-0574 | Retain 3,300 m and 3,042 m. The [Altair prospect report](https://petronorep.com/media/aptnhgxe/2014-04-22-competent-persons-report-april-2014.pdf#page=52) gives 3,300 m. [MMS](https://www.boem.gov/sites/default/files/boem-newsroom/Press-Releases/2009/press0505.pdf) lists Diamond at 9,975 ft (3,040.4 m). |

## Check against public lists

Candidates come from Sodir, BOEM and the repository's world projects table.
Names within a country and US block references provide candidates. A name
alone can refer to a different lease or discovery. The 34 retained world
project names have country counterparts in the cost register and regional
staging tables. Project phases and the original compiled links have not
been independently reconstructed.

| `CONFIRMATION` | Fields | Meaning |
|---|---:|---|
| `confirmed` | 279 | At least one accepted match |
| `later_phase_only` | 7 | Only a later project phase matched |
| `doubtful` | 138 | A candidate was found but not accepted |
| `not_confirmed` | 1,725 | No candidate recorded |

- Diamond is at Lloyd Ridge 370. The [BOEM field directory](https://www.boem.gov/regions/gulf-america-ocs-region/resource-evaluation/operations-field-directory)
  puts the namesake MC445 in Mississippi Canyon. The same directory supports
  Conger, OGF-0472, at Garden Banks 215 under field code GB171.
- Verdande, OGF-2031, matches the timing of 6608/10-16 in PL484, with
  shows in 2014. The PL128 discovery 6608/10-17 S and its later development
  are excluded. Hassel, OGF-0894, names PL537. A link to the 2024 PL1170
  discovery 7324/8-4 remains doubtful despite a matching name and block.
- Brynhild, OGF-0326, matches [well 15/3-9](https://factpages.sodir.no/en/wellbore/PageView/Exploration/Wdss/6354)
  in 2010, discovery 18212532. The previous link led to well 7/7-2 in 1992.

## Water depth comparison

| Regulator | Fields | Within 5% | Share |
|---|---:|---:|---:|
| Sodir | 140 | 116 | 82.9% |
| BOEM | 100 | 87 | 87.0% |
| **All** | **240** | **203** | **84.6%** |

The median absolute percentage difference in the published rows is 1.0%.
The difference is catalogue minus regulator depth, divided by regulator
depth for the percentage. The inclusive 5% test uses unrounded depths.

- For 79 fields, use the median positive depth of [Sodir fixed facilities](https://factpages.sodir.no/en/facility/TableView/Fixed)
  assigned to the field. For 61 others, use [Sodir discovery wellbores](https://factpages.sodir.no/en/wellbore/TableView/Exploration/All).
  Use the median for multiple qualifying values. [Sodir's reuse notice](https://factpages.sodir.no/en)
  specifies NLOD with exceptions for third-party rights.
- For 100 US Gulf fields, use the [BSEE 2024 Atlas](https://www.data.bsee.gov/Main/GandG.aspx)
  sands table. Its data dictionary defines `WDEP` as the average water depth
  across wells in the field, in feet. Multiply by exactly 0.3048 for metres.
  The download page gives no reuse licence.

## Loading and rebuilding

`load_subseaiq_fields()` uses the public tables in the checkout or installed
wheel. Missing and rejected depths become `None`. With `enrich_facilities=True`,
`SOURCE_PROJECT_ID` joins to facilities. A custom field file needs a companion
file or a configured private catalogue for enrichment. Either
`WORLDENERGYDATA_OFFSHORE_ASSETS_DIR` or `WORLDENERGYDATA_PRIVATE_DATA_DIR`
selects a private catalogue.

The Gulf crosswalk accepts an explicit `US_GOM_FLAG` of Y. Without that column
it requires a US country code and a recognized Gulf area. The 318 rows include
[SE](https://www.data.boem.gov/Main/HtmlPage.aspx?page=boreholeFields),
High Island A blocks, [Louisiana State 340](https://www.sec.gov/Archives/edgar/data/64279/000006427910000027/exhibit99_1.htm)
and [Mississippi 431](https://deepgulfenergy.com/project/son-of-bluto-2/).
Geographic inclusion alone does not assign a BOEM field code.

See the [schema](../schema.yaml) and `scripts/field_development/build_world_fields_2014.py`.
A full rebuild requires the original compiled CSVs. This revision replayed
their published columns and candidate outcomes, then recomputed the depth
check from the three regulator exports. The public tables cannot recover
unpublished candidate details.

## Continual improvement

Retain evidence for each candidate decision and independently verify the
remaining missing depths and the prospect history of Hassel.
