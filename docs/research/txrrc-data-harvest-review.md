# Review: mlbelobraydi/TXRRC_data_harvest (issue #18)

**Answer: Don't adopt the code. Keep the repo as a layout reference for the RRC Full Wellbore EBCDIC file (`dbf900.ebc`).** Check the existing completion feed and online well records before porting any layouts.

Reviewed on 22 December 2026 against `main` and the public GitHub repository.

## What the repository holds

| Item | Detail |
| --- | --- |
| Licence | Unlicense (public domain); we may copy it without attribution terms |
| Last push | 30 May 2024; the README calls it alpha |
| Activity | 43 stars; no releases, no tests, no package on PyPI |
| `layouts_wells_dbf900.py` | Fixed-width layouts for the 28 record types of the Full Wellbore file: 01 root, 02 completion, 03 dates, 05 tubing, 06 casing, 07 perforations, 14 to 18 plugging, 20 drilling, 21 well ID, 22 14(b)(2) (its own comment says one position still needs revision), and others |
| `ebcdic_formats.py`, `ebcdic_main.py` | Decoders for EBCDIC text, signed numbers, packed decimal (COMP-3) and dates, plus a record parser driven by the layouts |
| `layouts_oilProd.py`, `layouts_gasProd.py` | Layouts for the oil and gas production ledgers; the README says gas is unfinished |
| Notebooks | Worked examples on the same files |

## What we already have

`packages/worldenergydata-texas_rrc` reads the RRC CSV and ASCII products listed in `texas_rrc/data/source_catalog.yml`:

- the monthly wellbore query report (`OG_WELLBORE_EWA_Report_<date>.csv`)
- the Production Data Query dump
- drilling permits, completion data, directional surveys and the GIS layers

It has no EBCDIC reader. A search of `src`, `packages` and `scripts` for `ebcdic`, `dbf900` and `cp037` finds nothing.

## Assessment

- **Production:** don't adopt. The PDQ CSV dump we already read covers the same lease production, and its format is easier to work with than the EBCDIC ledgers.
- **Well header:** don't adopt. The wellbore query CSV already serves as our spine.
- **Casing and tubing:** The RRC [Completion Data Subscriptions manual, PDF pages 16–17](https://www.rrc.texas.gov/media/ltudbyql/cmpldatasubscriptions_usermanual_20171101.pdf#page=16) describes separate G-1/W-2 records for sizes and setting depths. Our `lifecycle/completion_packets.py` reader extracts the main forms and skips those detail records.
- **Plugging:** The RRC provides W-3 plugging reports through [online well records](https://www.rrc.texas.gov/oil-and-gas/research-and-statistics/obtaining-commission-records/oil-and-gas-well-records-online/). Check whether those reports cover the wells and fields needed for the job.
- **Perforations:** Compare the required intervals with Full Wellbore record 07 and check coverage in the completion feed.
- **Code quality:** use the layouts, not the code. The parser has no tests, and one layout is flagged as wrong. If we port it, we should write our own reader and test it against a few records checked by hand against the RRC field manual.

## Open points

- The RRC download page answered HTTP 403 to an automated read on 22 December 2026. So this review has not confirmed that `dbf900.ebc` is still published, or where. Check this in a browser before planning a port.
- Before any port, check the layout positions against the RRC's own record descriptions for the Full Wellbore file, not just this repository's version.

## Recommendation for #18

Close #18 with a pointer to this note. If a job needs more detail, first compare extending the existing completion reader and using W-3 reports with building a Full Wellbore reader. Consider a port for gaps in field coverage, history or bulk access. Confirm the current file location and select only the layouts needed (05 tubing, 06 casing, 07 perforations, 14 to 18 plugging).
