# Starting the first PR test jobs early

Update (22 December 2026, batch c132): six slots now start the first six shards, up from two; only shards beyond the sixth wait for discovery. The rest of this page records the original two-slot change.

The projected median is **104 s** for the four heads based on `dccd403b` and **131 s** across the 22 heads sampled. The measured median after this change is not established.

## What changes

The first two domains, normally smoke tests and the first touched module, start alongside discovery. Each worker runs the same selector on the same merge commit. The gate compares both selection digests with discovery and requires every assigned job to pass. A smoke-only PR pays for a second checkout and selection, but only one test environment. Larger PRs retain up to eight more concurrent test jobs, keeping the total limit at ten.

The [timings](domain-start.csv) come from the [100 most recent PR workflow runs](https://api.github.com/repos/vamseeachanta/worldenergydata/actions/runs?event=pull_request&per_page=100) sampled on 21 December 2026, ending at 06:09:40 UTC. Group by head SHA and take the longest completed success, failure or timeout, including queues. Exclude the partial head at the window boundary with no CI result. CI finished last for every included head. Twelve of the 22 heads had at most two domains.

## Calculation

Assume each early worker reaches Install uv when discovery finishes. Keep its observed duration from that step through cleanup. Keep the last domain's original delay to the final result. On wider matrices credit only the guaranteed first entry, smoke. Keep every other domain and parallel check at its observed finish. The model assumes available runners, unchanged queue times for other jobs and negligible partition time.

For [run 50735244578](https://github.com/vamseeachanta/worldenergydata/actions/runs/50735244578), discovery finished at 17 s. From Install uv to completion the CI tests took 72 s and smoke took 48 s. The last domain moves from 102 s to 17 + max(72, 48) = 89 s. The other checks took at most 86 s. Projected duration is max(86, 121 − 102 + 89) = **108 s**.

| Sample | Observed p50 (s) | Projected p50 (s) |
|---|---:|---:|
| Four heads based on `dccd403b` | (114 + 121) / 2 = 117.5 | (100 + 108) / 2 = 104 |
| All 22 heads | (143 + 143) / 2 = 143 | (130 + 132) / 2 = 131 |

The four heads include #2539 and #2542 with their own workflow changes. Their measured timings stay in both columns. The larger sample also includes older workflows. Neither sample establishes the effect on the rolling 14-day median.
