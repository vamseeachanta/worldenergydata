# Offshore wind farm foundations

Curated public dataset of commissioned offshore wind farms (fixed and
floating) with turbine foundation type, pile or foundation size, soil,
installation method and hammer energy. One row per separately built farm or
phase. Compiled 2026-12-16.

## Files

| File | Contents |
|------|----------|
| `offshore_wind_farm_foundations.csv` | 150 farms, one row each, SI units (MW, m, mm, t, kJ) |
| `sources.csv` | 263 cited public sources (`source_id`, `title`, `publisher`, `url`, `accessed`) |
| `schema.yaml` | Column types, units and enumerations |

Load with:

```python
from pathlib import Path
from worldenergydata.wind import load_offshore_foundations, summarize_offshore_foundations

root = Path("data/modules/wind/offshore_foundations")
data = load_offshore_foundations(
    (root / "offshore_wind_farm_foundations.csv").read_bytes(),
    (root / "sources.csv").read_bytes(),
)
summary = summarize_offshore_foundations(data)
```

The loader is offline and strict: wrong headers, unknown enumerations,
out-of-range numbers, duplicate IDs, unsourced values or unknown source IDs
raise `ValueError`.

## Provenance

`field_sources` holds `field:source_id` pairs separated by semicolons. Every
filled field from `commissioning_year` to `anchor_type` cites at least one
source, and every `source_id` exists in `sources.csv`. `farm_id`, `farm`,
`country` and `notes` are not individually sourced.

Sources are public only: English and German Wikipedia articles and list
pages, developer and operator project pages, fabricator and installer
releases and project sheets (for example Sif, EEW, Bladt, Boskalis, DEME, Van
Oord, Seaway7, Heerema), trade press (offshoreWIND.biz, Power Technology,
Offshore Magazine), the Belgian Offshore Platform, Tethys (PNNL), BOEM and
conference papers.

Some values were read from the search result summary of the cited page
because the page itself refused automated access (HTTP 403 or 429). Those
cases are mostly offshoreWIND.biz, Vattenfall and a few contractor PDFs. Check
the cited page before relying on a single value for design work.

## Blanks and conflicts

A blank cell means the value was not published or was not found in the
sources reviewed. It never means zero. No values were estimated or inferred.
Where two sources disagree, the row uses the cited one and `notes` gives the
other value.

Field conventions:

- `water_depth_min_m` equals `water_depth_max_m` when only one depth is
  published (stated in `notes`).
- `pile_diameter_m` is the monopile outer diameter, or the pin pile diameter
  for jackets, tripods and tripiles (stated in `notes`). Transition piece and
  tower diameters are not used.
- `pile_or_foundation_mass_t` is the monopile mass, or the jacket, gravity
  base or floater mass (stated in `notes`). Project total tonnages are kept in
  `notes` only.
- `hammer_energy_kj` is the maximum rated energy of the named hammer.
- `foundation_type` = `mixed` when a farm uses more than one type; `notes`
  gives the split.
- Decommissioned farms are kept, with the year in `notes`.

## Coverage (150 rows)

| Field | Filled |
|-------|--------|
| commissioning_year, turbine_count, foundation_type | 150 |
| capacity_mw | 148 |
| water_depth_min_m / water_depth_max_m | 129 / 132 |
| installation_method | 70 |
| pile_or_foundation_mass_t | 65 |
| pile_diameter_m | 62 |
| pile_length_m | 52 |
| soil_summary | 18 |
| hammer_energy_kj | 12 |
| anchor_type (floating only) | 5 |
| wall_thickness_mm | 1 |

Countries: United Kingdom 46, Germany 31, Denmark 14, Netherlands 10,
Belgium 9, France 6, Japan 6, Taiwan 6, United States 5, Sweden 4, China 3,
Norway 3, Finland 2, South Korea 2, Ireland 1, Italy 1, Portugal 1.

Known gaps: China is under-represented (few public foundation sources in
English). Farms without a citable foundation type were left out (Donghai
Bridge, Zhong Neng, Southwest Offshore demonstration, Samso, Frederikshavn,
Ronland, Avedore Holme, Yttre Stengrund). Farms not fully commissioned by
2026-12-16 are excluded (for example Dogger Bank A and B, East Anglia Three,
He Dreiht, Calvados, Dieppe-Le Treport, Hollandse Kust West VI, Hai Long,
Coastal Virginia Offshore Wind commercial). Wall thickness is rarely
published.

## Licence and attribution

Facts taken from Wikipedia are used under the Creative Commons
Attribution-ShareAlike 4.0 licence (CC BY-SA 4.0); the cited article URLs in
`sources.csv` are the attribution, and derived rows that rely on Wikipedia
should keep that attribution and share alike. Other sources are cited for
individual factual values only; no text or figures were copied from them.
