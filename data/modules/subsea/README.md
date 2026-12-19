# Subsea equipment tables

| File | Rows | Content | Fit for |
| --- | ---: | --- | --- |
| `curated/manifold_suppliers.csv` and `.parquet` | 10 | Subsea manifold suppliers, each with source links, collected 21 June 2026 | Market context |
| `curated/mooring_components.csv` | 14 | Chain, rope, anchor and connector sizes | Demonstrations only |
| `curated/rigid_jumper_specs.csv` | 14 | Rigid jumper pipe sizes and ratings | Demonstrations only |

**Do not design with the two component tables.** Their source column names a
catalogue or standard but gives no page or address, and the values do not hold up:

- **Rigid jumpers:** 10 of 14 pressure ratings are above the pressure at which the
  stated pipe yields (2 x yield x wall / outside diameter). The worst is 1.54 times
  that pressure.
- **Chain:** all 6 break loads are 14 to 21% below the usual formula for their
  grade, `c x d^2 x (44 - 0.08 d)` in kN with d in mm and c = 0.0223 (R3),
  0.0274 (R4) or 0.0320 (R5).

Units are in the column names: `_IN` inches, `_FT` feet, `_KIPS` thousand pounds,
`_PSI`, `_MM`, `_KN`, `_KG_PER_M`. For anchors, `SIZE_MM` holds the anchor mass in
kilograms, not a size.

Loaders: `worldenergydata.subsea`.
