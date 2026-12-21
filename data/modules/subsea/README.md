# Subsea equipment tables

| File | Rows | Content | Fit for |
| --- | ---: | --- | --- |
| `curated/manifold_suppliers.csv` and `.parquet` | 10 | Subsea manifold suppliers, each with source links, collected 21 June 2026 | Market context |
| `curated/mooring_components.csv` | 360 | Offshore mooring chain: break load, proof load and stud-link mass, calculated from the class formula | Screening. Not a manufacturer rating |
| `curated/rigid_jumper_specs.csv` | 0 | Header only: rigid jumper pipe size and rating columns | Nothing yet; no public source gives a full row |

## Chain table (issue #2343)

Every value is **calculated from the class formula**. None is a manufacturer
rating. `scripts/build_mooring_chain_table.py` writes the table; `--check` tells
you if the held file differs.

With the nominal diameter `d` in mm:

- break and proof load in kN = `c x d^2 x (44 - 0.08 d)`
- stud-link mass in kg/m = `0.0219 x d^2`

| Coefficient `c` | R3 | R3S | R4 | R4S | R5 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Break load, both link types | 0.0223 | 0.0249 | 0.0274 | 0.0304 | 0.0320 |
| Proof load, studless | 0.0148 | 0.0174 | 0.0192 | 0.0213 | 0.0223 |
| Proof load, stud-link | 0.0148 | 0.0180 | 0.0216 | 0.0240 | 0.0251 |

**Studless rows have no mass.** The rule gives no formula: "Weight calculations
for each design are to be submitted." The studless formulas found elsewhere
(19.9 or 20 x d^2 with d in metres, in t/m) rest on a manufacturer's catalogue
or on a software manual that does not show its basis, so they are not used.

**Sizes.** 36 diameters from 50 to 222 mm: the list in Lloyd's Register Table
10.3.6, plus 76 and 84 mm. 222 mm is the largest diameter in the W22 tolerance
list. A listed size does not mean that a maker supplies it in every grade.

**Limits.** The loads are the test loads for new chain. They include no
corrosion, wear, fatigue or safety factor.

### Sources

All are offered free by their publishers and were opened on 19 December 2026.
They are not held in this repository.

| Use | Document | Where | Address | SHA-256 |
| --- | --- | --- | --- | --- |
| Every value | IACS Unified Requirement W22, Offshore Mooring Chain, Rev.6, June 2016 (listed by IACS as current) | Clause 3.2.7.1, Table 5, page 18 of 33 | [ur-w22rev6.pdf](https://iacs.s3.af-south-1.amazonaws.com/wp-content/uploads/2022/05/18142104/ur-w22rev6.pdf) | `38a3c91b79bc6f073d0418bd4e97f0c10e2e31217eda7a9a7be1b00ca187e9d4` |
| Check of all coefficients | ABS, Requirements for the Certification of Offshore Mooring Chain, August 2025 | Section 3, 9, Table 1, page 39 | [39-mooring_chain_reqts-aug25.pdf](https://ww2.eagle.org/content/dam/eagle/rules-and-guides/current/survey_and_inspection/39-requirements-for-the-certification-of-offshore-mooring-chain-2025/39-mooring_chain_reqts-aug25.pdf) | `855d497fd45959654e9c1d77615a6a3f4bbb34fba262169655596d80da006c7d` |
| Check of stud-link mass | Lloyd's Register, Rules for the Manufacture, Testing and Certification of Materials, July 2022 | Chapter 10, Section 3, Table 10.3.6 | [LRMAT_CH10_3.html](https://www.imorules.com/LRMAT_CH10_3.html) | `69de65a32dd6254fe13cdbf026b01ab365dc6b35717ab8ecd84f8124a3d8c623` |

PRS Publication 96/P (July 2024) is also free, but its site refused the
automated download, so nothing here rests on it.

### What replaced what

| Old row, removed | Old break load (kN) | Class formula (kN) | Old / new |
| --- | ---: | ---: | ---: |
| `MC-CH-R3-84` | 4,740 | 5,866 | 0.81 |
| `MC-CH-R3-100` | 6,580 | 8,028 | 0.82 |
| `MC-CH-R4-84` | 5,920 | 7,208 | 0.82 |
| `MC-CH-R4-100` | 8,230 | 9,864 | 0.83 |
| `MC-CH-R4-120` | 11,700 | 13,573 | 0.86 |
| `MC-CH-R5-84` | 6,670 | 8,418 | 0.79 |

The new ids carry the link type: `MC-CH-R4-SL-84` is studless, `MC-CH-R4-ST-84`
is stud-link. The old rows were studless.

## Removed, with no replacement

No public document gives these values with a page and a basis, so the numbers are
gone. The old `unverified/` folder is deleted; the rows are in git history only.

- **Ropes and connector (6).** `MC-WR-6S-76`, `MC-WR-6S-89`, `MC-WR-6S-102`,
  `MC-PR-160`, `MC-PR-200`, `MC-CON-H-LINK`.
- **Anchors (2).** `MC-AN-VLA-15`, `MC-AN-SEPLA-20`. The size column held the mass
  in kilograms, and the break load was that mass times g/10.
- **Rigid jumpers rated at or above the yield pressure of their own pipe (10).**
  `RJ-08-NOV-10K`, `RJ-08-HYD-15K`, `RJ-10-CAM-5K`, `RJ-10-NOV-10K`,
  `RJ-10-HYD-15K`, `RJ-12-CAM-5K`, `RJ-12-NOV-10K`, `RJ-12-HYD-15K`,
  `RJ-08-CAM-10K`, `RJ-10-CAM-10K`. Yield pressure is
  `2 x SMYS x wall / outside diameter`.
- **Other rigid jumpers (4).** `RJ-06-CAM-5K`, `RJ-06-CAM-10K`, `RJ-08-CAM-5K`,
  `RJ-06-NOV-5K`.

## Public documents on rigid jumper ratings

One public document gives a real rating with its test basis. It does not give the
wall thickness, weight or material beyond the grade, so it cannot fill a row of the
table, and the yield check cannot be made.

- **Katmai K1 well jumper.** 8.625 in outside diameter, X-65 pipe with Inconel 625
  cladding, about 91.9 ft long, designed for 15,000 psi. It was held at 18,750 psi
  or more (1.25 x the maximum allowable operating pressure) for 8 hours under
  30 CFR 250.1003(b)(1), and leak tested at 15,000 psi for 2 hours. Source: BSEE
  Panel Report 2023-001, "K1 Well Jumper" and "K1 Jumper Fabrication" sections,
  [report](https://www.bsee.gov/sites/bsee.gov/files/panel-investigation/bsee-panel-investigation-final-report-gc40.pdf),
  opened 19 December 2026.
- **Glider well 4 jumper.** 6 in, in a system rated at 10,000 psi. No wall or grade.
  Source: BSEE Panel Report 2018-001,
  [report](https://www.bsee.gov/sites/bsee.gov/files/panel-investigation/shell-glider-panel-report-gomr-leadership-review-completed-9-27-17b.pdf),
  opened 19 December 2026.

Also searched without a usable rating: BSEE research reports, BSEE scanned pipeline
files for segments 20199, 20198 and 14371 (the address tried returned a web page, not a file),
journal papers and theses.

## Who reads the tables

- `src/worldenergydata/field_development/integrations.py` (`hardware_picks`) shows
  `MC-CH-R4-SL-120` as the example chain for a floating host. It finds no jumper
  and says so. It no longer takes the highest break load, because in a formula
  table that is only the largest size and top grade.
- `src/worldenergydata/field_development/fdp_report.py` prints that pick.
- `src/worldenergydata/field_development/equipment_3d.py`
  (`build_jumper_from_catalog`) finds no jumper; `build_jumper_solid` still builds
  from a spec you supply.
- `scripts/demo/_mooring_live.py` uses the same chain for the mooring fatigue card.

To add a row, cite a public document with its address, page and retrieval date, and
keep the tests in `tests/unit/subsea/` passing.

Units are in the column names: `_IN` inches, `_FT` feet, `_KIPS` thousand pounds,
`_PSI`, `_MM`, `_KN`, `_KG_PER_M`.

Loaders: `worldenergydata.subsea`.
