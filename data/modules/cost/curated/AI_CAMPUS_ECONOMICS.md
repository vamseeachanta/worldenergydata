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

`ai_compute_contracts.csv` (sources in `ai_compute_contracts_sources.csv`, with date read and licence or terms) holds compute rental prices from CoreWeave and Nebius, both from company documents, and two building leases (Hut 8, Cipher Mining). It does not replace any input above. CoreWeave states USD 20 to 25 million per MW a year for new four and five year contracts, 18 to 47 % above the 17 used here for IREN in 2026. Nebius gives a floor only, from its shareholder letter. With IREN, three operators now have a price per MW. `ai_it_equipment_prices.csv` and `ai_data_center_lead_times.csv` add rack prices (Wolfe Research and a small-order review, for Blackwell, Blackwell Ultra and Rubin; the USD 20 to 40 million per MW range in use is unchanged) and 2026 lead times with their buyer scope. Leases are a different product: about USD 1.9 million per MW a year for space and power, without chips.

## Known gaps

- The IREN call was read as a transcript; the company's own page refused automated access.
- The rent for 10 MW and up is a reproduction of a CBRE chart. The CBRE page confirms the 6.7 % rise, not the amount.
- Insurance, overheads and state income tax are not in the operating cost.
- Phasing, block size, utilisation and the number of equipment generations are judgement.
