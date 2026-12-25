# BSEE Data Dictionaries

> **Purpose**: Field definitions for all BSEE datasets
> **Format**: Reference tables (Field | Type | Description | Example)
> **Last Updated**: 2026-01-18

---

## Quick Reference

| Category | Primary Dataset | Fields | Status |
|----------|-----------------|--------|--------|
| [Wells](wells/) | Borehole | 27 | Complete |
| [Production](production/) | Production Data | 11 | Complete |
| [Platforms](platforms/) | Platform Structures | 28 | Complete |
| [Pipelines](pipelines/) | Pipeline Location | 13 | Complete |
| [Leasing](leasing/) | Lease Area Block | 15 | Complete |
| Company | Company Detail | 10 | Not written |
| [Common](common/) | Shared Codes | - | Complete |

---

## Wells

| Document | Description | Fields |
|----------|-------------|--------|
| [borehole-fields.md](wells/borehole-fields.md) | Borehole/well master data | 27 |
| [apd-fields.md](wells/apd-fields.md) | Application for Permit to Drill | 20+ |
| api-lookup-fields.md (not written) | API number lookup | 15 |
| directional-survey.md (not written) | Survey data structure | 12 |
| bhps-fields.md (not written) | Bottomhole pressure surveys | 18 |
| [status-codes.md](wells/status-codes.md) | Well status codes | 11 |
| [type-codes.md](wells/type-codes.md) | Well type codes | 7 |
| ewell-fields.md (not written) | eWell submission data | Varies |

---

## Production

| Document | Description | Fields |
|----------|-------------|--------|
| [production-fields.md](production/production-fields.md) | Monthly production data | 11 |
| ogor-reports.md (not written) | OGOR-A, B, C reports | 15+ |
| fmp-fields.md (not written) | Facility Measurement Points | 12 |
| planning-area.md (not written) | Production by planning area | 8 |
| by-platform.md (not written) | Production by platform | 10 |

---

## Platforms

| Document | Description | Fields |
|----------|-------------|--------|
| [structure-fields.md](platforms/structure-fields.md) | Platform structure data | 28 |
| deepwater-structures.md (not written) | Deepwater (>1000ft) | 20 |
| authority-codes.md (not written) | Authority type codes | 10+ |
| structure-types.md (not written) | Platform type codes | 15+ |
| offshore-stats.md (not written) | Stats by water depth | 8 |

---

## Pipelines

| Document | Description | Fields |
|----------|-------------|--------|
| [location-fields.md](pipelines/location-fields.md) | Pipeline location data | 13 |
| permit-fields.md (not written) | Pipeline permits | 18 |
| row-descriptions.md (not written) | Right-of-Way data | 10 |
| product-codes.md (not written) | Product type codes | 8 |

---

## Leasing

| Document | Description | Fields |
|----------|-------------|--------|
| [lease-fields.md](leasing/lease-fields.md) | Lease data, status codes, royalty rates | 25+ |
| [area-codes.md](leasing/area-codes.md) | OCS area/protraction codes (GOA, AK, PAC, ATL) | 70+ |
| [block-numbering.md](leasing/block-numbering.md) | Block system, aliquots, dimensions | - |
| owner-fields.md (not written) | Lease ownership | 12 |
| assignment-fields.md (not written) | Ownership assignments | 10 |
| decom-cost-fields.md (not written) | Decommissioning costs | 8 |

---

## Company

| Document | Description | Fields |
|----------|-------------|--------|
| company-detail.md (not written) | Company information | 10 |
| inc-fields.md (not written) | Incidents of Non-Compliance | 15 |

---

## Common/Shared

| Document | Description |
|----------|-------------|
| [api-number-format.md](common/api-number-format.md) | API 10/12/14 digit explanation |
| [region-codes.md](common/region-codes.md) | GOA, Pacific, Alaska, Atlantic |
| [nad-projections.md](common/nad-projections.md) | NAD27, NAD83 coordinate systems |
| [date-formats.md](common/date-formats.md) | Date handling and conventions |
| [unit-conversions.md](common/unit-conversions.md) | BBL, MCF, depth, pressure units |
| district-codes.md (not written) | District identifiers |
| company-codes.md (not written) | Operator identifiers |

---

## Reference Table Format

All data dictionary files use this standard format:

```markdown
## [Dataset Name] Fields

| Field | Type | Description | Example |
|-------|------|-------------|---------|
| field_name | VARCHAR(50) | Brief description | "G00123" |
| numeric_field | INT | What this measures | 5280 |
| date_field | DATE | When this occurred | 2025-01-15 |

### Code Lookups

| Code | Description |
|------|-------------|
| APD | Application for Permit to Drill |
| COM | Borehole Completed |
```

---

## Data Type Reference

| Type | Description | Example |
|------|-------------|---------|
| VARCHAR(n) | Variable-length string, max n chars | "WELL-001" |
| CHAR(n) | Fixed-length string, exactly n chars | "G " |
| INT | Integer number | 12345 |
| DECIMAL(p,s) | Decimal with p precision, s scale | 1234.56 |
| DATE | Date value | 2025-01-15 |
| DATETIME | Date and time | 2025-01-15 14:30:00 |
| BIT | Boolean (0/1) | 1 |

---

## Units Reference

| Measurement | Unit | Abbreviation |
|-------------|------|--------------|
| Oil volume | Barrels | BBL |
| Gas volume | Thousand cubic feet | MCF |
| Water depth | Feet or Meters | ft / m |
| Measured depth | Feet | ft |
| True vertical depth | Feet | ft |
| Coordinates (GOA) | NAD27 | Degrees |
| Coordinates (Other) | NAD83 | Degrees |
