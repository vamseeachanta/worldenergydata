# CI update for 21 December 2026

#2544 is fixed, #2537 is current, and #2552 is superseded. Its head
`a43d9d52` is already in #2544, with 0 unique commits. Closure stays with the desk.

Both PR branches went from 2 commits behind main to 0 by merging `1f104a4f`.

| PR | Local branch | Merge | Python 3.12 fast check |
| --- | --- | --- | --- |
| #2544 | `desk/wedp50-feed-4` | `6c284f9b` | 2,169 passed, 27 skipped |
| #2537 | `desk/runner1190-feed-2` | `c5ac990a` | 2,187 passed, 27 skipped |

#2544 went from 3 workflow failures to 0. The tests distinguish runner selection
from whether early workers run. Bytecode coverage grew from 1 case to 5.
The full rerun passed after 11 timeouts with unchanged limits.

#2537 resolved 3 conflicts in PR validation and keeps hosted runners on every PR edit.
Both branches kept `Lint`, `Check Sensitive Files`, `Security Scan` and `Test (PR gate)`.
Each smoke run passed 42 tests with 5 skips.

A trial merge of the two PR branches found conflicts in
`docs/ci/linux-runners.md` and `tests/ci/test_runner_routing.py`.
Nothing was pushed or closed.
