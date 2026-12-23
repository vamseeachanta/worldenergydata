# Marine safety source formats: position, time, units and reporting circular

Record for [#2445](https://github.com/vamseeachanta/worldenergydata/issues/2445), checked against the
importer code on 19 Dec 2026. Each entry states what the code does with the field and whether the
source's own convention is established. "Not established" means the source documentation was not
read for that field; the code does not convert it, so a value is stored as the source file gives it.

## Position (latitude, longitude)

| Source | Importer and field | What the code does | Datum | Sign convention |
|---|---|---|---|---|
| MAIB (UK) | `maib_importer.py`, `_extract_location_fields`: CSV columns `Latitude`, `Longitude` | Parsed as a float, no conversion | Not established | Not established; a value is stored with the sign in the file |
| TSB (Canada) | `tsb_importer.py`, `_build_location_data`: `Latitude`, `Longitude` | Parsed as a float, no conversion | Not established | Not established; a value is stored with the sign in the file |
| IMO GISIS | `imo_parser.py`, `parse_position`: one position string | Decimal pair `lat, lon` taken as signed; degree-minute(-second) form with N/S/E/W converted to decimal degrees, S and W negative | Not established | Stored as north and east positive, by the code's conversion |
| ATSB, EMSA, MISLE, NTSB | column maps `LATITUDE`/`LAT`, `LONGITUDE`/`LON`/`LONG` | Taken as given | Not established | Not established |
| NOAA ORR | `noaa_importer.py`, `_parse_coordinates`: fields `lat`, `lon` | Parsed as floats; a pair outside -90 to 90 or -180 to 180 is dropped | Not established | Not established |

The database (`database/models.py`, `Location`) accepts latitude -90 to 90 and longitude -180 to 180.
It cannot detect a western longitude stored as positive.

## Date and time zone

| Source | Importer | What the code does | Time zone |
|---|---|---|---|
| MAIB | `maib_importer.py`, `_parse_date` | `YYYY-MM-DD`; no time of day kept | Not established |
| TSB | `tsb_importer.py`, `_parse_date` | `YYYY-MM-DD HH:MM:SS.0000000`; the time of day is dropped | Not established |
| IMO GISIS | `imo_importer.py`, `imo_mappings.py` (`TIME_OF_OCCURRENCE`, `TIME`) | Time passed through to `incident_time` | Not established |
| EMSA | `emsa_importer.py` maps `UTC_DATE`, `UTC_TIME` separately from `LOCAL_TIME` | Both kept under different keys | UTC where the `UTC_*` columns are present, by their names; the source definition was not read |
| Boating (USCG BARD) | `boating_importer.py` | `%m/%d/%y`, then `%m/%d/%Y` | Not established |
| NOAA ORR | `noaa_importer.py` | Tries `%m/%d/%Y` before `%d/%m/%Y`, so a day of 12 or less is read as a US month-first date | Not established |

`Incident.incident_time` is a time-zone-aware column, but no importer attaches a zone, so a stored time
carries no zone information.

## Units

| Quantity | Source and field | Unit as stored |
|---|---|---|
| Vessel length | MAIB `LOA_Length_Overall_in_Metres` | m, as given |
| Vessel length | TSB `Length_Meters` | m, as given |
| Vessel length | Boating, length in feet | Converted to m by 0.3048 (exact by definition of the international foot) |
| Wind speed | TSB `WindSpeed_Knots` | knots, as given |
| Visibility | TSB `VisibilityDistance_Nm` | nautical miles, as given |
| Distance to nearest place | TSB `NearestLocationDistance_Nm` | nautical miles, as given |
| Maximum potential release | NOAA ORR `max_ptl_release_gallons` | US gallons by the field name, as given; a value of 0 is read as absent |
| Casualties | all sources | persons; a negative count is refused (`cross_database._casualty_count`) |

## Casualty reporting sources

Checked 21 December 2026. These references describe reporting procedures.
A circular cannot identify the format of an individual export without its
source record or data dictionary.

| Importer or mapping | Evidence and boundary |
|---|---|
| IMO GISIS MCI | The [IMO reporting page](https://www.imo.org/en/ourwork/iiis/pages/reporting.aspx) points to MSC-MEPC.3/Circ.4/Rev.1 of 18 November 2014. Paragraphs 4 and 5 describe the change in reporting format, paragraph 9 addresses GISIS, and paragraph 10 supersedes MSC-MEPC.3/Circ.3. No CSV field order or historical export edition is inferred. |
| EMSA EMCIP | [EMSA platform background](https://portal.emsa.europa.eu/web/emcip/background) describes a taxonomy drawing on CASMET, CREAM and IMO reporting formats under the European framework including Directive 2009/18/EC. The specific IMO edition is not established. |
| MAIB, USCG and NTSB taxonomy maps | These maps rename local fields. An IMO reporting edition is not established. The investigation code is [resolution MSC.255(84)](https://wwwcdn.imo.org/localresources/en/KnowledgeCentre/IndexofIMOResolutions/MSCResolutions/MSC.255%2884%29.pdf), distinct from the reporting circular. |
| Other source formats listed above | No per-record IMO edition is established by the importer. Retain the source format and obtain its export documentation before asserting equivalence. |

[IMO circular, pages 1-3](https://wwwcdn.imo.org/localresources/en/OurWork/MSAS/Documents/MSC-MEPC3/MSC-MEPC.3-Circ.4%20Rev%201%20%20Revised%20harmonized%20reporting%20procedures%20-%20Reports%20required%20under%20SOLAS%20regulations%20I21.pdf).
The checked edition is the one linked by IMO. Later revisions and source-specific
implementation dates are not established here.
