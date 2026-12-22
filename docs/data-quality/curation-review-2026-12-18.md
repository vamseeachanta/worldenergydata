# Dataset curation review, 18 December 2026

Most of the data can be used: 63 of 102 graded datasets are A or B. **Do not use the 7 graded D.** They hold BSEE wells with mixed-up rows, subsea components with impossible ratings, and incidents that never happened.

| Grade | Meaning | Held in the repository | Loaded at run time |
| :---: | --- | ---: | ---: |
| A | Cited, current for its source, documented, clean and tested | 26 | 6 |
| B | Usable; one gap to close | 30 | 1 |
| C | Use with care: old, thin, or the source is not recorded | 18 | 14 |
| D | Do not use: the values are wrong or invented | 7 | 0 |

One row can cover several files that share a source and a fault. One more row, the withheld asset tables, has no grade because the data is not here.

## Changes since the review

**19 December 2026, #2343.** The two subsea component tables graded D are repaired or empty, so 5 graded D remain from this review unless another fix is noted on its issue.

- `subsea/curated/mooring_components.csv`: now 360 chain rows, calculated from IACS UR W22 Rev.6 Table 5 and checked against ABS (August 2025) and Lloyd's Register (July 2022). **Regraded A.** The six old chain break loads were 14 to 21% low. Rope, connector and anchor rows are removed: no public source.
- `subsea/curated/rigid_jumper_specs.csv`: 0 rows. No public document gives a rating with the pipe wall, so there is nothing to grade.

The counts and rows below are as reviewed on 18 December.

## Top fixes

| | Fix | Issue |
| ---: | --- | --- |
| 1 | Rebuild the BSEE well table from the regulator's borehole file. Only 100 of 57,281 rows have a well number, and those rows mix different wells | #2342 |
| 2 | Withdraw the hurricane mooring infographic, or rebuild it. Its 65 incidents and 60 deaths are invented | #2344 |
| 3 | Rebuild the jumper and mooring tables from cited documents. 10 of 14 jumper ratings are above the pipe's yield pressure | #2343 |
| 4 | Decide whether the hull shapes may stay in a public repository. No licence is recorded | #2346 |
| 5 | Give the LNG terminal list real sources, or replace it with the two cited LNG tables | #2345 |
| 6 | Delete the 2020 wind map layers | #2347 |
| 7 | Correct or confirm 10 construction vessel IMO numbers that fail the check digit | #1215 |
| 8 | Record a first successful refresh for the run-time sources that have none | #720, #2340 |

## Fixed with this review

- The dashboard looked for data in a folder that does not exist. It now finds it, and refuses the faulty BSEE tables with a clear message.
- The catalog generator guessed wrong units for some columns. The generator and the schemas are corrected.
- Eight folders had no README or a wrong one.
- The oil price schema and three source register entries were missing.
- The infographic pages now say that their incidents are invented.
- New tests pin row counts, keys, units and labels. Four of them are marked as expected failures, and will flag when the faulty tables are repaired.

## How it was checked

- `scripts/validation/profile_tables.py` measured every held CSV and Parquet table. The numbers are in [curation-profile-2026-12-18.csv](curation-profile-2026-12-18.csv). An outlier there is a value more than three interquartile ranges from the middle half. It is a prompt to look, not an error.
- The BSEE well table was compared with the regulator's borehole file downloaded the same day.
- Digests in the manifests were compared with the held files. No held data file differs from its manifest.
- Source addresses were opened once, by script. Several agencies refuse scripts, so a refusal is not counted as dead.
- For run-time sources, dates and row counts come from the repository's own scorecard and refresh contract. Their values were **not** profiled, so a run-time A rests on freshness, documentation and tests only.
- YAML and JSON lists were read, not profiled.

Pull request #2257 proposes a curation standard and an inventory. This review adds the measured quality.

## Held in the repository

### BSEE and BOEM, held

| Dataset | Source and licence | Last refresh, and how often | Rows | Blanks, repeats, odd values | Schema, units, provenance | Test that pins it | Grade | Next |
| --- | --- | --- | --- | --- | --- | --- | :---: | --- |
| `bsee/current/wells/well_data.csv` | BSEE; US public domain | Not recorded; BSEE updates daily | 57,281 | 57,181 rows have no well number; the other 100 mix different wells | Units documented; no source file or date | Strict xfail | D | #2342 |
| `bsee/current/` samples with a shared well list (ten tables) | BSEE; US public domain | Not recorded | 100 each | Same 100 well numbers pasted beside unrelated rows; `production.csv` has no volumes | Units documented; no source file or date | Strict xfail | D | #2342 |
| `bsee/current/infrastructure/all_bsee_blocks.csv` | BSEE; US public domain | Not recorded | 100 | 78 repeated rows; 22 distinct blocks | Name says all blocks; it is a sample | No | D | #2342 |
| `fdas/enhanced/wells/well_data_enhanced.csv` | Copy of `well_data.csv` | Not recorded | 57,281 | Same fault | Says it is enhanced; adds one column | No | D | #2342 |
| `bsee/current/operations/` activity summary, test pressures, tree height (three tables) | BSEE; US public domain | Not recorded | 100 each | Test pressures: 24 repeats, 28% blank | Units documented; no source file or date | One of three | C | #2342 |
| `bsee/current/wells/well_directional_surveys.csv` | BSEE; US public domain | Not recorded | 100 stations, 2 wells | None blank or repeated in the real file | Committed as a Git LFS pointer, so a plain read fails | Strict xfail (new) | C | #2342 |
| `bsee/paleowells/` | BSEE paleontology text file | File date not recorded | 6,362 | 110 repeats, also in the source text; 3% blank | No source address or date | Yes | C | Record the source |
| `bsee/atlas/2023` and `2024` | BOEM sands atlas; US public domain | 2024 edition, the latest held; yearly | 119 plays, 50 chronozones per year | None | Manifest with digests | Yes | A | None |
| `bsee/fieldreserves/` (manifest only) | BOEM; no licence stated by the source | 18 Dec 2026; yearly | Tables are loaded, not held | Not applicable | Manifest and schema | Yes | A | None |
| `bsee/borehole_status/` | BSEE; US public domain | 18 Dec 2026; weekly | 268 wells | None | Manifest with digests | Yes | A | None |
| `bsee/leases/` | BOEM; US public domain | 18 Dec 2026; weekly | 20 leases, 727 operators, 729 owners | None; gaps listed in `missing.json` | Manifest with digests | Yes | A | None |
| `bsee/jackup_liftboat_activity/` | BSEE activity reports; US public domain | Data to Jan 2026; source weekly | 38,492 | Report water depth 93% blank; release date empty; 2 reversed dates; 6 records over 31 days | Manifest with digests | Yes | B | Refresh |
| `bsee/directional_survey_validation/` | BSEE; US public domain | Fixed evidence, Nov 2026 | 108 stations, 1 well | None | Digests and criteria held | Yes | A | None |
| `bsee/series_basis/` | BSEE and company filings | Fixed snapshot, 23 Nov 2026 | 46 sources | Not applicable | Digests held | Yes | A | None |
| BSEE manifests for activity, rig fleet, surveys, boreholes (data kept outside the repository) | BSEE; US public domain | 13 Nov 2026; source daily | 13 tables | Not checked: files are not in the repository | Manifests with digests | Yes | B | Refresh |
| `bsee` well-sample manifest (`pub61121024711`) | BSEE; US public domain | 26 Nov 2026 | Manifest only | Not checked | Manifest | Yes (`tests/unit/bsee/test_pub61121024711_manifest.py`, #1089) | B | None |

### Field economics and prices, held

| Dataset | Source and licence | Last refresh, and how often | Rows | Blanks, repeats, odd values | Schema, units, provenance | Test that pins it | Grade | Next |
| --- | --- | --- | --- | --- | --- | --- | :---: | --- |
| `economics/bp_gulf/` | BSEE and BOEM; US public domain | 17 Dec 2026; data to Sep 2026 | 26,813 well-months, 160 fields, 62 wells, 60 leases | No repeats, no negative volumes | Sources with digests | Yes, through the study | A | None |
| `economics/julia_life_to_date/` | BSEE; US public domain | Fixed study, Nov 2026; data into 2026 | 12 production years | Early years 8 to 16% blank | 15 of 15 digests match | Yes | A | None |
| `operator_statements/` | Company filings; facts with links | Nov 2026 | 45 operator-years | Only 2 of 45 checked against the source | Links held | Yes | C | #343 |
| `wti-monthly.csv` | EIA through a public mirror; US public domain | To Nov 2026; monthly | 491 months | No gaps or repeats | Note with digests | Yes | A | None |
| `oil_price/us_crude_oil_first_purchase_price.csv` | EIA; US public domain | 18 Dec 2026; monthly, data to Sep 2026 | 800 | No repeats | Digest held; schema rewritten here | Yes (new) | A | None |

### Costs and projects, held

| Dataset | Source and licence | Last refresh, and how often | Rows | Blanks, repeats, odd values | Schema, units, provenance | Test that pins it | Grade | Next |
| --- | --- | --- | --- | --- | --- | --- | :---: | --- |
| `cost/curated/cost_component_timeseries.csv` | FRED, BLS, EIA, cited figures; mixed | 18 Dec 2026; monthly | 407 | No repeats; two columns empty | Source on every row | Yes | A | None |
| `cost/curated/abex_observations.csv` | BSEE, UK regulator, company reports; mixed | 14 Dec 2026; monthly | 2,200 | No repeats | Manifest with digests | Yes, the code; not the rows | A | None |
| `cost/curated/cost_revision_trails.csv` and qualifiers | Company filings; facts with links | Nov 2026 | 49 and 16 | None | Links held | Yes | A | None |
| `cost/curated/sanctioned_projects.csv` and cost years | Company and press pages; facts with links | 15 Jul 2026; quarterly, so overdue | 80 and 10 | No repeats; 19% blank | Links and access dates | Yes | B | #1897 |
| `cost/curated/sanctioned_projects_2026.csv` | Derived from the row above | 18 Dec 2026 | 83 | No repeats | Input digests and method on each row | Yes | A | None |
| `cost/curated/contract_awards.csv` | Company pages; facts with links | 15 Jul 2026; quarterly, so overdue | 110 | No repeats | Links held | Yes | B | #1897 |
| `cost/curated/` cost map identity, requirement, statement and link tables (seven tables) | Company pages; facts with links | Nov 2026 | 1 to 19 each | No repeats; three columns empty in the identity tables | Digest manifest; one code digest out of date | Yes | B | Refresh the manifest |
| `cost/curated/` project and field crosswalks (two tables) | Derived | 18 Dec 2026 | 227 and 23 | None | Input digests | Yes | A | None |
| `cost/curated/` LNG export megaprojects, with sources and sites | Company and press pages; facts with links | 17 Dec 2026 | 66 projects, 230 sources | 48 sources could not be opened; 21 of 66 sites not confirmed | Links and access dates | Yes | B | Confirm the sites |
| `cost/curated/lng_operating_plants.csv` | Company and agency pages | 17 Dec 2026 | 54 | None | Every row confirmed from its source | Yes (`tests/unit/cost/test_lng_operating_plants.py`, #1092) | B | None |
| `cost/curated/lng_pre_fid_projects.csv` | Company pages | 17 Dec 2026 | 20 | 8 rows only partly confirmed | Links held | Yes | B | Confirm 8 rows |
| `cost/curated/` LNG trade and sources | EIA and cited publications; mixed | 17 Dec 2026 | 126 and 22 | No figure without a source | Links held | Yes | A | None |
| `cost/curated/` data centre campuses and sources | Company and press pages | 16 Dec 2026 | 47 and 81 | 15 sources could not be opened; 25% blank | Links held | Yes | B | #2261 |
| `cost/staging/` project registers (three tables) | Company and press pages | 12 Nov 2026 | 33, 43 and 66 | 37 to 44% blank; 14 empty columns | Links held; not merged into the curated tables | Routing test only | C | #1897 |
| `field_development/past_projects.yml` | Derived from files in this repository | Nov 2026 | Reference list | Not profiled (YAML) | Source files named for each entry | Yes | B | None |
| Fiscal decks in `fdas` (US Gulf, UK, Norway) | Tax law and regulator pages | Nov 2026; yearly | 3 decks | Not profiled (YAML) | Sources listed | Yes | B | Yearly check |
| Day rates in cost and field economics settings | Press and company pages | 24 Feb 2026; quarterly | Settings | Some rates are stand-ins | Marked as stand-ins | Yes | B | Refresh |

### Assets and companies, held

| Dataset | Source and licence | Last refresh, and how often | Rows | Blanks, repeats, odd values | Schema, units, provenance | Test that pins it | Grade | Next |
| --- | --- | --- | --- | --- | --- | --- | :---: | --- |
| `offshore_assets/curated/lt_reserves_*.csv` | BOEM; US public domain | 18 Dec 2026; yearly | 11 and 3 | Differences from operator figures are listed | Source note | Yes | A | None |
| `offshore_assets/` and `facility_specs/` withheld tables | Terms under review | Not applicable | Notices only | Not applicable | The loader refuses them with a clear error | Yes | n/a | Owner's existing decision |
| `facility_specs/curated/mooring_facility_matrix.csv` | Not recorded | Not recorded | 21 | 15% blank | No source | Yes | C | Cite or drop |
| `frontier_basins/curated/frontier_discoveries.csv` | Company and press pages | 26 Jun 2026 | 51 | 35 without a resource figure, 13 without water depth | Links held | Yes (new) | B | Refresh |
| `offshore_value_chain/` company financials and metrics | Annual reports; facts with links | 18 Dec 2026; yearly | 159 and 23 | Every blank has a reason | Source and page on each row | Yes | A | None |
| `offshore_value_chain/` production by operator, by company and world | Regulators and annual reports | 18 Dec 2026; yearly | 323, 110 and 4 | Basis kept separate | Source and page on each row | Yes | A | None |
| `offshore_value_chain/` FPSO fleets and counts | Annual reports and fleet pages | 18 Dec 2026; yearly | 77, 22 and 14 | First oil year blank for 36, field for 25 | Source and page on each row | Yes | B | Fill from field data |
| `offshore_value_chain/` support vessels and counts | Fleet pages | 18 Dec 2026; yearly | 539 and 15 | 137 without an IMO number; those held pass the check digit; no repeats | Source and page on each row | Yes | B | Fill IMO numbers |

### Vessels, rigs and equipment, held

| Dataset | Source and licence | Last refresh, and how often | Rows | Blanks, repeats, odd values | Schema, units, provenance | Test that pins it | Grade | Next |
| --- | --- | --- | --- | --- | --- | --- | :---: | --- |
| `vessel_fleet` drilling rigs | BSEE activity reports, contractor pages; mixed | Last activity 29 Sep 2025; source weekly | 2,329 | 2,073 without an owner; 1,430 with generic dimensions; 35 repeated IMO numbers; one rig named N/A | Schema held; operator and moonpool columns empty | Yes | C | #2298 |
| `vessel_fleet` construction vessels | Company pages; mixed | Dec 2026 | 163 | 51 without an IMO number; 10 numbers fail the check digit; 12 empty columns | Address missing for 3 rows | Yes | C | #1215 |
| `vessel_fleet` crane ratings and evidence | Manufacturer and owner pages | Dec 2026 | 20 | None | Quote, page and date on each row | Yes | A | None |
| `vessel_fleet` rig hulls and name links | Owner and registry pages | 18 Dec 2026 | 196 and 271 | 76 without an IMO number; 41 names not resolved, each with a reason | Source and date on each row | Yes | B | Resolve 41 names |
| `vessel_fleet` drilling riser components | Standards only | Not recorded | 36 | 53% blank | No manufacturer document cited | Yes | C | #2298 |
| `vessel_fleet` subsea equipment observations | Manufacturer pages | 21 Oct 2026 | 16 | None | Source, page and date on each row | Yes | A | None |
| `vessel_fleet` liftboats, incidents and seed links | Owner pages, US investigation reports | Nov 2026 | 74, 4 and 158 | 85% blank, each gap marked | Source and confidence on each field | Yes | B | Fill gaps |
| `vessel_fleet` raw rig specification files | Contractor sheets, vessel tracking site | Nov 2026 | 2,268 rig summaries and 15 small tables | Up to 29% blank in the sheets | Company named in each file; no licence noted for the tracking site | Some | B | Record terms |
| `vessel_fleet` intervention vessel lists, identity links, ownership events and day-rate snapshot | Company and press pages | 18 Dec 2026 | 6 YAML files | Not profiled (YAML) | Two of six files have no links | Four of six | B | Add links and dates |
| Well intervention reference tables in `bsee` (eight files) | Derived from BSEE records and held fleet lists | Nov 2026 | 8 YAML files | Not profiled (YAML) | Seven of eight have no links or dates | Seven of eight | B | Add links and dates |
| `vessel_hull_models/` hull shapes | Look like software vendor example files; no licence recorded | May 2026 | 174 files | 81 distinct, 93 exact copies (16.5 MB) | No source address | Loader only | C | #2346 |
| `vessel_hull_models/csv/rig_hulls/sample_rigs.csv` | Fleet pages, no address | May 2026 | 5 | 4 columns empty | All marked as measured | Loader only | C | #2346 |
| `subsea/curated/rigid_jumper_specs.csv` | Catalogues named, no address or page | May 2026 | 14 | 10 of 14 ratings are above the pipe's yield pressure | Units documented | Strict xfail | D | Emptied 19 Dec, #2343 |
| `subsea/curated/mooring_components.csv` | Catalogues named, no address or page | May 2026 | 14 | All 6 chain break loads are 14 to 21% low | Anchor mass sits in a size column | Yes | D | Rebuilt 19 Dec, now A, #2343 |
| `subsea/curated/manifold_suppliers` | Company pages | 21 Jun 2026 | 10 | None; CSV and Parquet agree | Links held | Yes (new) | B | Yearly check |

### Pipelines, held

| Dataset | Source and licence | Last refresh, and how often | Rows | Blanks, repeats, odd values | Schema, units, provenance | Test that pins it | Grade | Next |
| --- | --- | --- | --- | --- | --- | --- | :---: | --- |
| `pipeline/screening/` | US pipeline regulator, NOAA; US public domain | 26 Oct 2026 | 100, a sample | 15 empty columns, listed in the checks file | Manifest, schema and checks held | Yes | A | None |
| `pipeline/api_5l_pipe_schedule.csv` | Standard; values not shareable | Not applicable | 0, by design | Header only | Documented | Yes | A | None |
| `pipeline/raw/kaggle_pipe_thickness_loss/` | Kaggle; MIT | Fixed | 1,000, synthetic | 119 rows lose more than the whole wall | Labelled as synthetic | No | C | Do not use for design |
| `pipeline_safety/raw/kaggle_usdot_pipeline/` | US pipeline regulator through Kaggle; CC0 | Ends Jan 2017; source monthly | 2,795 | 3 longitudes have the wrong sign | README corrected here | Yes (new) | C | #1930 |

### Safety, held

| Dataset | Source and licence | Last refresh, and how often | Rows | Blanks, repeats, odd values | Schema, units, provenance | Test that pins it | Grade | Next |
| --- | --- | --- | --- | --- | --- | --- | :---: | --- |
| `hse/incident_statistics/` | BSEE; US public domain | 18 Dec 2026; yearly | 200 (2007 to 2025) | None | Manifest with digests | Yes | A | None |
| `hse/offshore/` pilot and source inventory | UK, Norwegian, Australian and other regulators; varies | 18 Dec 2026 | 38 sources: 7 held, 2 in part, 2 links only, 27 not held | Not applicable | Source and terms listed | Yes | B | Widen coverage |
| `marine_safety/input/` | Invented sample data | Not applicable | 65 incidents | Not real; used in a published infographic | Labelled here | Label test (new) | D | #2344 |
| `marine_safety/raw/` | US Coast Guard, IMO, OSHA and data.gov pages | Nov 2026 or earlier | 77 files | Three `.json` files are web pages; two searches are empty | Schema lists files, not content | No | C | #1938 |
| `safety_analysis` public cases and text settings | Cited public cases | Nov 2026 | 4 YAML files | Not profiled (YAML) | Sources listed | One of four | B | Add a test |

### Weather, wind and LNG, held

| Dataset | Source and licence | Last refresh, and how often | Rows | Blanks, repeats, odd values | Schema, units, provenance | Test that pins it | Grade | Next |
| --- | --- | --- | --- | --- | --- | --- | :---: | --- |
| `metocean/` first station set | US buoy archive; US public domain | Archive to Dec 2025; yearly | 56 and 56 | None; missing hours are counted | Manifest held | Yes, the station list | B | Add a test for the values |
| `metocean` source register and table sources | NOAA, Copernicus and others; varies | 1 Dec 2026 | 23 sources | Not applicable | Terms listed | Yes | B | One address is dead |
| `wind/uswtdbCSV.zip` | US Wind Turbine Database; US public domain | 18 Dec 2026, release 9.1; quarterly | 77,839 | No repeats; hub height 7% blank | Digest held | Yes | A | None |
| `wind/` map layers and codebook | US Wind Turbine Database; US public domain | Release 3.2, Oct 2020 | 65,548 | 12,291 turbines behind the table | Old codebook still used in the docs | No | C | #2347 |
| `wind/irena_offshore_installed_cost_2010_2024.csv` | IRENA cost report; terms not recorded | 17 Dec 2026; yearly | 15 years | None | Source noted, no address | Yes (new) | B | Record address and terms |
| `wind/offshore_wind_policy_events.csv` | Government and press pages | 17 Dec 2026 | 33 | None; blanks apply to chart labels only | Link on each row | No | B | Add a test |
| `lng_terminals` terminal list | Trade body reports and company home pages | May 2026; weekly job is off | 227 | 152 without a source address; 100 of low confidence; 99 without capacity; 12 without a position | Collector caches are empty | Yes | C | #2345 |

### Other regions, held samples

| Dataset | Source and licence | Last refresh, and how often | Rows | Blanks, repeats, odd values | Schema, units, provenance | Test that pins it | Grade | Next |
| --- | --- | --- | --- | --- | --- | --- | :---: | --- |
| `canada` east coast sample | Synthetic, labelled | Fixed | 10 | Not real | Labelled in each row | No | C | Keep out of reports |
| `australia` Gippsland sample | State of Victoria; CC BY 4.0 | Not recorded | 4 | Three dates look like placeholders | Metadata held | Yes | C | Check the dates |
| `spain` oil sample and density factors | CORES; credit required | Dec 2026 | 6 months | Gas column empty for an oil field | Source noted | Yes | A | None |
| `landman` recorder coverage | County recorder pages | Nov 2026 | JSON list | Not profiled | Links held | Yes | B | Yearly check |
| `field_development` terrain and bathymetry sources | USGS, NOAA, GEBCO; public | Nov 2026 | Source list | One tile address is dead | Terms listed | Yes | B | Replace the dead address |

## Loaded at run time

### Loaded at run time

| Dataset | Source and licence | Last refresh, and how often | Rows | Blanks, repeats, odd values | Schema, units, provenance | Test that pins it | Grade | Next |
| --- | --- | --- | --- | --- | --- | --- | :---: | --- |
| BSEE weekly load | BSEE and BOEM; US public domain | 18 Dec 2026; weekly | 2,043,054 | Not measured here | Contract and scorecard | Yes | A | None |
| EIA US production, prices and storage | EIA; US public domain | 18 Dec 2026; monthly | 789,493 | Not measured here | Contract and scorecard | Yes | A | None |
| Norway offshore (Sodir) | Norwegian Offshore Directorate; open data | 18 Dec 2026; daily | 11,864 | Not measured here | Contract and scorecard | Yes | A | None |
| UK offshore | North Sea Transition Authority; open data | 18 Dec 2026; monthly, data to 30 Sep | 2,782 | Not measured here | Contract and scorecard | Yes | A | None |
| Spain production | CORES; credit required | 18 Dec 2026; monthly | 4,988 | Not measured here | Contract | Yes | A | None |
| Weather forecasts and buoys | NOAA, Open-Meteo; open | 18 Dec 2026; daily | 48 | Not measured here | Contract and scorecard | Yes | A | None |
| Safety incidents, penalties and releases | BSEE, OSHA, EPA; US public domain | 18 Dec 2026; weekly | 482,663 | Not measured here | Contract and scorecard; some listed addresses answer with a web page | Yes | B | Check the addresses |
| Marine safety (Coast Guard, NTSB) | US agencies; US public domain | None recorded | Not recorded | Not measured here | The Coast Guard archive address is dead | Yes | C | #153, #1938 |
| Brazil | ANP; open data | No success recorded; monthly | 0 | Not measured here | Contract | Yes | C | First refresh |
| Mexico | CNH; open data | None recorded | 0 | Not measured here | The source register lists old addresses that no longer answer; #720 has a working one | Yes | C | #720 |
| Canada | Alberta, British Columbia and offshore regulators; open data | None recorded | 0 | Not measured here | Two addresses are dead | Yes | C | #2340 |
| Texas | Railroad Commission; public | None recorded | 0 | Not measured here | Source list held | Yes | C | Record a refresh |
| Kansas, Colorado, Oklahoma, Arkansas, Indiana | State regulators; public | None recorded | 0 | Not measured here | Source lists for some | Yes | C | Record a refresh |
| Land and lease records | BLM, states and counties; public | None recorded | 0 | Not measured here | Some pages are dead | Yes | C | Replace dead addresses |
| US federal acreage | BLM and BOEM; US public domain | None recorded | 0 | Not measured here | Evidence model in code | Yes | C | Record a refresh |
| West Africa | Regulators and company pages; no licence to copy | None recorded | 0 | Not measured here | Evidence links held | Yes | C | Record a refresh |
| Australia wells | National and state agencies; CC BY 4.0 | None recorded | 0 | Not measured here | Schema held | Yes | C | Record a refresh |
| Argentina, Colombia, Italy | National agencies; open data | None recorded | 0 | Not measured here | Readers only | Yes | C | Record a refresh |
| Rig count | Baker Hughes; terms not recorded | None recorded; weekly | 0 | Not measured here | Terms not recorded | Yes | C | Record terms |
| IRENA energy mix | IRENA; right to copy not established | None recorded; yearly | 0 | Not measured here | Method in docs | Yes | C | Record a refresh |
| IEA methane | IEA; terms to be confirmed for each download | None recorded; yearly | 0 | Not measured here | Method in code | Yes | C | Record terms |
