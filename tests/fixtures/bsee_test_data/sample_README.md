# BSEE Test Data Documentation

## Overview
This directory contains BSEE-formatted test data for WorldEnergyData testing.

## File Descriptions

### Production Data (sample_production.csv)
- Monthly production volumes for oil, gas, and water
- Production dates in YYYYMM format
- API well numbers (12-digit format)
- Days on production and average rates

### Well Data (sample_wells.csv)
- Well identification and location information
- Spud and completion dates in YYYYMMDD format
- Depth measurements (MD, TVD)
- Surface coordinates

### Lease Data (sample_leases.csv)
- OCS lease numbers and block information
- Lease effective and expiration dates
- Water depth ranges
- Lease holder information

### Completion Data (sample_completions.csv)
- Completion information linked to wells
- Perforation depths (MD and TVD)
- Completion types and sand control methods
- Reservoir names

## Column Specifications

These synthetic records use the following conventions:
- Dates: YYYYMM (monthly) or YYYYMMDD (daily)
- API Numbers: 12 digits (state + area + sequence + wellbore)
- Volumes: Integer values in BBL (oil/water) or MCF (gas)
- Depths: Integer values in feet

## Usage

A standalone call defaults to Green Canyon. The saved wells have different
identifiers because `save_test_data` generates leases first and uses each
lease's area.

```pycon
>>> from worldenergydata.testing.data.bsee_data_converter import BSEEDataConverter
>>> BSEEDataConverter(seed=42).generate_api_number()
'608114190601'

```

```python
import pandas as pd

# Load production data
production = pd.read_csv('sample_production.csv')

# Convert date column to datetime
production['PRODUCTION_DATE'] = pd.to_datetime(
    production['PRODUCTION_DATE'],
    format='%Y%m'
)
```

## Data Quality Notes

- All data is synthetic and for testing purposes only
- Production profiles follow realistic decline curves
- Wells use the lease area, block and water depth range. Spud and well
  completion dates fall within the lease term.
- Coordinates, production months and separate completion records are
  synthetic samples, with no geographic or chronological guarantees.
- [BOEM area codes](https://www.data.boem.gov/Main/HtmlPage.aspx?page=boreholeFields)
  give GC 60811, MC 60817, WR 60812 and AT 60818.
- [NTL 2009-G33, page 5](https://www.bsee.gov/sites/bsee.gov/files/notices-to-lessees-ntl/notices-to-lessees/09-g33.pdf#page=5)
  describes the field widths of 2, 3, 5 and 2 digits and sequences 1 through
  60,000 used in these samples. The notice expired on November 3, 2014.

## Continual improvement

Check the area mapping against BOEM when adding new lease areas.
