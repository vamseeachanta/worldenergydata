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

## IMO reporting circular named in the code

| Where | Circular named |
|---|---|
| `importers/imo_importer.py` (module docstring and the parser docstring) | MSC-MEPC.3/Circ.4/Rev.1 |
| `importers/emsa_importer.py` (taxonomy comment and the `imo_alignment` metadata value) | MSC-MEPC.3/Circ.3 |
| `analysis/incidents/incident_taxonomy.py` | MSC-MEPC.3/Circ.4 |

Which circular each source's records follow is not established. The IMO's casualty reporting page
([imo.org, Reporting](https://www.imo.org/en/OurWork/IIIS/Pages/Reporting.aspx)) lists
MSC-MEPC.3/Circ.4/Rev.1 as the harmonized reporting procedure. The circular itself is hosted on
`wwwcdn.imo.org`, which this check could not reach, so its date and the circulars it supersedes were
not read and are not stated here. A proposal to revise it was put to MSC 110 (MSC 110/18/15) and
MSC 111 (MSC 111/19/4); whether a revision was adopted is not established. No code value was changed
on the strength of this record.
