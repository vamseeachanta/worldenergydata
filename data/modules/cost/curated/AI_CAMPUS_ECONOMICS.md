# AI campus economics inputs

Inputs for the NPV and IRR of a representative campus with 1 GW of IT load. The model is
`digitalmodel.power.datacenter.campus_economics`; this repository holds the cited numbers only.

- `ai_campus_economics_inputs.csv`: one input per row, marked `sourced`, `derived` (method in `NOTE`) or
  `judgement` (reason in `NOTE`). Lists are separated by `;`.
- `ai_campus_economics_sources.csv`: publisher, title, URL and the date read.

Validate with `python -m worldenergydata.cost.ai_campus_economics`.

## Basis

- Compute revenue, not a building lease: what a customer pays for installed accelerators, per MW of IT load.
  Revenue and equipment cost come from the same contract (IREN and Microsoft, November 2025, GB300 chips).
- Flat nominal 2025 to 2026 US dollars. No currency conversion or inflation.
- The `_2026` rows are one operator's example and contract prices of November 2026. They belong together:
  newer contracts pay more per MW, and the equipment costs more per MW.

## Other operators' prices, not model inputs

`ai_compute_contracts.csv` (sources in `ai_compute_contracts_sources.csv`, with date read and licence or terms) holds compute rental prices from CoreWeave, Nebius and Bitdeer, all from company documents, and two building leases (Hut 8, Cipher Mining). It does not replace any input above. CoreWeave states USD 20 to 25 million per MW a year for new four and five year contracts, 18 to 47 % above the 17 used here for IREN in 2026. Nebius gives a floor only, from its shareholder letter. With IREN, four operators now have a price per MW. `ai_it_equipment_prices.csv` and `ai_data_center_lead_times.csv` add rack prices (Wolfe Research and a small-order review, for Blackwell, Blackwell Ultra and Rubin; the USD 20 to 40 million per MW range in use is unchanged) and 2026 lead times with their buyer scope. Leases are a different product: about USD 1.9 million per MW a year for space and power, without chips.

Bitdeer's [third-quarter call](https://ir.bitdeer.com/static-files/9da095c2-0a60-4c35-ab29-1078781f59cd#page=4) of 10 November 2026 states five-year average revenue rates for A102 and A201. The [September operations update](https://www.sec.gov/Archives/edgar/data/1899123/000121390026110703/ea030767901ex99-1.htm) of 19 October 2026 identifies IT load and chip platforms. Both read 20 December 2026. Reuse licence not established. All 9.5 MW at A102 was committed. More than 70% of 21.7 MW at A201 gives a threshold of 15.19 MW. A102's rate is approximate and A201's is a lower bound. The company describes prepayments across deployments. Site-specific prepayment is not established. The scenarios below retain their original inputs.

## The return with other operators' prices

`ai_campus_operator_cases.csv` runs the same campus with the CoreWeave and Nebius rates and terms selected on 19 December. The base case is unchanged: 5.6 % a year after tax, and 15.0 % at IREN's late 2026 prices.

**Table 1. Return a year after tax, by price, contract length and capital cost**

| Operator | Price, USD million per MW a year | Contract, years | Return at late 2026 capital (60 per MW) | Return at base capital (45 per MW) |
|---|---:|---:|---:|---:|
| IREN, base case | 9.7 | 5 | | 5.6 % |
| IREN, late 2026 | 17 | 5 | 15.0 % | |
| CoreWeave, low end | 20 | 4 | 16.1 % | 27.3 % |
| CoreWeave, low end | 20 | 5 | 20.5 % | 30.9 % |
| CoreWeave, high end | 25 | 4 | 25.1 % | 37.6 % |
| CoreWeave, high end | 25 | 5 | 28.8 % | 40.6 % |
| Nebius, second quarter 2026 | more than 20 | up to 5 | 20.5 % at 20 and 5 years | 30.9 % |
| Nebius, third quarter 2026 | more than 25 | up to 5 | 28.8 % at 25 and 5 years | 40.6 % |

Read the late 2026 column. CoreWeave and Nebius quoted their prices in late 2026, when equipment cost more; the base column sets those prices against a 2025 equipment cost and overstates the return. For the same price and contract length the model gives the same return whoever the operator is, so CoreWeave's 25 for five years and Nebius's third quarter give one number, not two pieces of evidence.

**Table 2. Where each input comes from**

| Input | CoreWeave | Nebius |
|---|---|---|
| Price per MW a year | stated, 20 to 25; "moving to" that level | stated as a floor, a weighted average of deals of one to five years |
| Contract length | stated, four and five years | only the longest, five years |
| IT load or other MW in the price | not stated; taken as IT load | not stated; taken as IT load |
| Building and equipment cost per MW | not stated; IREN's figures used | not stated; IREN's figures used |
| Chip generation | not stated | not stated |
| Price after the first contract | not stated; taken as the same for all three terms | not stated; same |
| Prepayment | stated for the company, left out of the model | stated as over 100 % of capital cost in the third quarter, left out |
| Power price, PUE, utilisation, other operating cost, phasing, power dates, tax | not stated; base case inputs used | not stated; base case inputs used |

- The contract length sets the life of the equipment, because nobody states a price after the contract ends. With four years the campus earns for 12 years instead of 15, so the return is lower at the same price.
- CoreWeave also sells short contracts at more than 40. It gives no contract length, so that price is not run.
- If the stated MW is not IT load, the revenue per MW of IT load is different and so is the return.
- At late 2026 capital a 10 % return needs 14.54 a year on five-year contracts and 16.96 on four-year contracts.

Rebuild with digitalmodel on the path: `python -m worldenergydata.cost.ai_campus_operator_cases --write`. The stored results used digitalmodel commit `45dcff19`.

## Known gaps

- The IREN call was read as a transcript; the company's own page refused automated access.
- The rent for 10 MW and up is a reproduction of a CBRE chart. The CBRE page confirms the 6.7 % rise, not the amount.
- Insurance, overheads and state income tax are not in the operating cost.
- Phasing, block size, utilisation and the number of equipment generations are judgement.
