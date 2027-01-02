# Unit Conversion Catalog — worldenergydata

All conversion factors are defined in `units.py` in this directory.
This document is the human-readable reference.

## Oil — Liquid Volume

| From        | To          | Factor     | Standard / Note                             |
|-------------|-------------|------------|---------------------------------------------|
| `sm3`       | `bbl`       | 6.2898     | API MPMS Ch. 11 — 1 standard m³ crude oil  |
| `bbl`       | `sm3`       | 0.158987   | Inverse of SM3→BBL                         |
| `tonne_oil` | `bbl`       | 7.33       | API convention — ~35°API crude oil          |
| `bbl`       | `tonne_oil` | 0.136428   | Inverse of TONNE→BBL                       |
| `m3`        | `bbl`       | 6.2898     | Same as sm3→bbl at standard conditions     |

## Gas — Volume

| From       | To       | Factor     | Standard / Note                                     |
|------------|----------|------------|-----------------------------------------------------|
| `sm3_gas`  | `scf`    | 35.3147    | ISO 13443; GPA 2145 — 15 °C / 1 atm               |
| `msm3`     | `mmscf`  | 35.3147    | 1 million Sm³ → million standard cubic feet        |
| `msm3`     | `bcf`    | 0.0353147  | 1 million Sm³ → billion cubic feet                 |
| `mmscf`    | `mcf`    | 1000.0     | 1 MMscf = 1 000 Mcf (exact)                        |
| `mcf`      | `mmscf`  | 0.001      | Inverse of MMscf→Mcf                               |
| `bcf`      | `tcf`    | 0.001      | 1 BCF = 0.001 TCF (exact)                          |

## Water — Volume

| From       | To    | Factor  | Standard / Note                                  |
|------------|-------|---------|--------------------------------------------------|
| `m3`       | `bbl` | 6.2898  | 1 m³ water ≈ 1 bbl (density ≈ 1 t/m³)           |
| `tonne`    | `bbl` | 6.2898  | water density at surface ≈ 1.0 tonne/m³          |

## Pressure

| From  | To    | Factor     | Standard / Note                      |
|-------|-------|------------|--------------------------------------|
| `psi` | `bar` | 0.0689476  | NIST SP 811                          |
| `bar` | `psi` | 14.5038    | Inverse of PSI→BAR                   |
| `kpa` | `psi` | 0.145038   | 1 kPa = 0.145038 psi (NIST SP 811)  |

## Energy / Barrel of Oil Equivalent (BOE)

| From  | To    | Factor  | Standard / Note                                     |
|-------|-------|---------|-----------------------------------------------------|
| `bbl` | `boe` | 1.0     | 1 barrel crude oil ≡ 1 BOE (definition)             |
| `mcf` | `boe` | 0.17862 | 1,036 Btu/cf (EIA, see below) / 5.8 MMBTU per BOE  |
| `mwh` | `boe` | 0.5883  | 1 MWh ≈ 0.5883 BOE (derived from 5.8 MMBTU/BOE)    |

**Gas heat content: 1,036 Btu per cubic foot.** It is set once, as
`GAS_HEAT_CONTENT_BTU_PER_CF` in `constants.py`, and every gas-to-energy and gas-to-BOE
factor in `common` follows from it. Source: US EIA,
[Monthly Energy Review, September 2026, Table A4](https://www.eia.gov/totalenergy/data/monthly/pdf/mer_A_FULL.pdf)
(p. 231), 2025 preliminary, dry production and total consumption.

Release note, 19 Dec 2026 (#2414): `constants.py` used 1,028 Btu/cf, EIA's value for 2006.
Gas converted to Btu or MMBTU rises by 0.78 %. The former BOE and GJ entries were rounded
(0.177, 5.64 and 1.084), so MCF to BOE rises by 0.92 %, BOE to MCF falls by 0.74 % and
MCF to GJ rises by 0.83 %. `mcf` to `boe` in `units.py` was 0.178 and rises by 0.35 %.
The Texas RRC factor (0.1714) is a separate convention and is unchanged.

Release note, 19 Dec 2026 (#2417): `gas_mcf_to_boe` in the BSEE adapters divided MCF by 5.8, which
is MMBTU per BOE. It now uses the shared 0.17862, so its result rises by 3.6 %. The Btu-based GJ
entries in `constants.py` follow from 1,055.056 J per Btu (NIST SP 811, B.8): Btu and MMBTU to GJ
rise by 0.053 % (1.0545 to 1.055056 GJ per MMBTU), BOE and barrel of oil to GJ fall by 0.011 %
(6.12 to 6.1193), and GJ to Btu and MMBTU change by less than 0.002 %.

Release note, 25 Dec 2026 (#2785): the GJ entries now use the exact International Table Btu,
1,055.05585262 J, the same Btu as the watt-hour entries, so a route through GJ and one through
MWh agree. MMBTU to GJ moves from 1.055056 to 1.05505585262 (-1.4e-7, about -0.000014 %); every
Btu, MMBTU, BOE, barrel-of-oil and MCF to GJ entry falls by the same fraction, and GJ to Btu or
MMBTU and TOE to Btu, MMBTU or BOE rise by it. All changes are below NIST's seven-figure rounding.

Release note, 20 Dec 2026 (PRO-116, #2506): two gas-to-BOE factors had no stated basis and are
withdrawn; neither is replaced by one of the named bases above, because that choice is not recorded.

- Texas RRC `ProductionProcessor` multiplied gas MCF by 0.1714. No source, comment, document or
  test in the repository names the basis of 0.1714, and the texas_rrc agent-pack (section 3)
  records it as UNVERIFIED. `boe_total` is now NaN (`None` in record dicts) wherever gas is
  reported, with the reason in `boe_status` or `attrs["boe_status"]`; oil-only rows keep
  1 bbl = 1 BOE. The production atlas reports `cumulative_boe`, `peak_boe`, `top_operator_boe`,
  `top_operator_share` and the top operator as not evaluated (NaN, empty) for any group with
  reported gas. Production months, activity and still-producing status use reported oil, gas
  and condensate volumes, so they do not change.
- SODIR `DatasetGenerator.create_production_dataset` gave `oil_production + gas_production / 6000`.
  Neither column declares a unit, no SODIR loader in the package produces them, and no
  repository source names the unit that 6000 assumes. `boe_production` is now NaN with the
  reason in `attrs["boe_status"]`; volumes and cumulative sums are kept.

Either conversion can return once a source for its basis (and, for SODIR, the column units) is
recorded beside the factor. Regressions: `tests/unit/audit/test_gas_units_pro116.py`.

Release note, 26 Dec 2026 (#2502): the SODIR `FieldProcessor` and `DiscoveryProcessor` used
6.29 bbl per Sm³ and 35.3 Bcf per billion Sm³. They now use `OilUnits.SM3_TO_BBL` (6.2898) and
`GasUnits.SM3_TO_SCF` (35.3147), so their oil, NGL, condensate and oil-equivalent barrels fall by
0.0032 % and their gas Bcf rises by 0.042 %. Their `_convert_to_*` methods also return `None`
for booleans, NaN, infinity, complex, masked, datetime and timedelta values (`np.datetime64` and
`np.timedelta64` included) and for a product that overflows. Regressions: `tests/unit/sodir/processors/test_sm3_factor_identity.py`.

---

## Python Usage

### Scalar conversion

```python
from worldenergydata.common.units import convert

# 1 000 Sm³ crude oil → barrels
bbl = convert(1000.0, "sm3", "bbl")   # → 6289.8

# 3 000 psi → bar
bar = convert(3000.0, "psi", "bar")   # → 206.8
```

### Vectorised (pandas Series)

```python
from worldenergydata.common.units import convert_series

df["oil_bbl"] = convert_series(df["oil_sm3"], "sm3", "bbl")
```

### Importing class constants directly

```python
from worldenergydata.common.units import OilUnits, GasUnits

factor = OilUnits.SM3_TO_BBL          # 6.2898
mmscf  = GasUnits.MMSCF_TO_MCF        # 1000.0
```

### Programmatic lookup via UNIT_REGISTRY

```python
from worldenergydata.common.units import UNIT_REGISTRY

factor = UNIT_REGISTRY[("sm3", "bbl")]  # 6.2898
all_pairs = sorted(UNIT_REGISTRY)       # list all registered conversions
```

---

## Adding New Conversions

1. Add the class constant to the appropriate `*Units` class in `units.py`.
2. Add the `(from_unit, to_unit)` key-value pair to `UNIT_REGISTRY`.
3. Add a row to this catalog table.
4. Write tests in `tests/unit/common/test_units.py` covering the new pair.

---

*Generated for WRK-259. Maintained alongside `units.py`.*
