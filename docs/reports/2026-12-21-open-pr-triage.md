# Pull request checks, 21 December 2026

All ten branches have local merge commits against main at `d85048a657`.
Each commit has the reviewed PR head as its first parent and main as its second.
No change was fully superseded on main. No PR was merged or closed.

| PR | Reviewed head | Local merge | Tests passed | Resolution |
| --- | --- | --- | ---: | --- |
| [#2531](https://github.com/vamseeachanta/worldenergydata/pull/2531) | `e001928391` | `c22c1dae96` | 1,789 | LNG review remains the base for #2538. |
| [#2530](https://github.com/vamseeachanta/worldenergydata/pull/2530) | `2d20e15c9f` | `43fb2b45d9` | 3,245 | Includes #2462 plus further campus evidence. |
| [#2529](https://github.com/vamseeachanta/worldenergydata/pull/2529) | `82d8d34f59` | `ebc1fce7ad` | 1,459 | Retains the wind comparison and policy updates. |
| [#2528](https://github.com/vamseeachanta/worldenergydata/pull/2528) | `851dd125fe` | `8afd8c32e6` | 8,522 | Retains monthly discounting and missing-input checks. |
| [#2527](https://github.com/vamseeachanta/worldenergydata/pull/2527) | `140f4f044d` | `f695f97d1d` | 1,726 | Kept both EIA reviews as revisions 6 and 7. |
| [#2484](https://github.com/vamseeachanta/worldenergydata/pull/2484) | `d92e01118c` | `a0fd1e85b9` | 1,324 | Kept explicit policy overrides, added checkout discovery and fixed test formatting. |
| [#2462](https://github.com/vamseeachanta/worldenergydata/pull/2462) | `b1e38684bd` | `eaac1b214b` | 3,243 | Included in open #2530, absent from main. |
| [#2258](https://github.com/vamseeachanta/worldenergydata/pull/2258) | `d6821294de` | `5b5048a64e` | 2,286 | Recounted the catalog and fixed a duplicate selector lock in the combined test run. |
| [#2257](https://github.com/vamseeachanta/worldenergydata/pull/2257) | `9c2963fe82` | `eb91818a2e` | 2,755 | Reconciled the fleet inventory, retired samples and survey pointer with main. |
| [#2256](https://github.com/vamseeachanta/worldenergydata/pull/2256) | `9118b87b1d` | `0ef7cf3afb` | 1,476 | Kept the 9.1 archive and verified both foundation tables against the catalog. |

Counts come from `scripts/ci/fast_check.sh` on Python 3.12 and exclude subtests.
The suites overlap. Additional runs passed 220 policy and publisher tests
for #2484 and 97 catalog, fleet and well-data tests for #2257.
Conflict resolution changed no engineering values.

The combined CI and workflow tests exposed a second acquisition of the
same file lock. Both fixture registrations now share one scanner in each
pytest session. The 60-second timeout stays in effect.

## GitHub checks

The five blocked heads (#2531, #2530, #2529, #2528 and #2462) passed Lint,
Check Sensitive Files, Security Scan, GitGuardian Security Checks and
Test (PR gate). GitHub reported no checks on their proposed merge commits
and continued to report them as blocked.

The titles of #2462, #2258 and #2257 were shortened. The seven stale title
runs passed on retry. The original #2484 lint failure needs the local
formatting fix. The local merge commits have not been pushed.
