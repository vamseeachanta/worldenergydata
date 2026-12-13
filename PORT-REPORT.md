# Gulf well interventions article port

The port applies saved head `63c01a84976e2e28f138ae96f63897f268ce29f5` to lean main `42f15ddde26abad85c840bd8db3fe33748c3042a`. The main correction concerns the 13 November 2026 BSEE inputs. The downloader uses the snapshot date as a directory name and retrieves current files. A historical replay requires four archives whose SHA-256 digests match the published manifest.

## File reconciliation

The patch records five article pages as new files. All five already existed on main. Each row describes how the corresponding page was reconciled.

| File | Resolution |
| --- | --- |
| `README.md` | Added separate revision pins for the study method and published tables, with instructions for reading each source. Retained main’s study directory link, appendix index, references and support contact. |
| `cost-method.md` | Added the basis for the 10.5-day midpoint and pinned links to the method and full-precision estimates. Retained the published rates, 2015 dollar basis, scenario limits and the casing-jack allowance borrowed from the rigless spread. |
| `counting-rules.md` | Main already stated the permit approval assumption. The saved page preserves it and adds depth boundaries, bore and well depth fallback rules, and selection of complete well histories by inventory depth. |
| `detail.md` | Added cohort denominators, dated observations and pinned supporting tables. Paired the 2006 and 2025 approvals with the opening stock for each year. Retained main’s separate 2005 stock figure and deepwater context. |
| `reusable-prompt.md` | Replaced the dated download with the four-checksum comparison. The replay stops at the first failed analysis command. Fresh downloads use their actual date. The adaptation selects API10s first and rebuilds comparison totals and opening stocks from their complete histories. Retained main’s public-access guidance, archive roles and area selection option. |

The new `tests/unit/bsee/test_intervention_article_sources.py` matches the saved patch byte for byte. It checks the article digests against the manifest, checks archive bytes when the historical directory is present, and exercises the replay block with a failing first command.

All six saved paths are represented. Duplicate page content was merged once. The replay omits the old article-builder step because the pinned builder produces revision 4 and the pages describe revision 6. The port changes documentation and its regression test only. The dependency files have no diff, including the assetutilities v0.2.1 pin, so no lock refresh was required.

## Verification and open items

```sh
uv run --frozen --extra dev pytest tests/unit/bsee/test_intervention_article_sources.py --no-cov -p no:cacheprovider -q
```

The command exited 2 before pytest collection. The sandbox rejected creation of the uv cache lock temporary file with a read-only filesystem error. The same cache permission applies to unmodified main. No test result was produced and no alternate runner was used.

`git diff --check` passed. The targeted pytest run remains unverified. The historical archive directory is absent from this worktree. With a writable uv cache, the four archive-byte cases will skip unless those files are supplied. The manifest and replay-control cases can run without them.
