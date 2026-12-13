# Draft pull request CI port

The saved branch `ci/draft-prs-skip-heavy-gate` at `faed85b4c67f58701b68fa60c2f18672fcdfe063` was ported onto lean main `42f15dd` in the worktree. The ready transition and draft cancellation behavior follow [worldenergydata PR 2085](https://github.com/vamseeachanta/worldenergydata/pull/2085).

## Changes and conflict resolutions

- **CI scheduling.** Draft runs use a concurrency group keyed by run ID and have cancellation disabled. Rerunning an older draft therefore cannot cancel an active ready run or displace a pending run on the same PR ref. Marking the PR ready starts the normal PR gate on that ref.
- **CI jobs and metadata edits.** The draft guard was added to the existing `mode` job. Lean main already propagates a skipped mode to every dependent job. Draft jobs receive distinct check names so a skip cannot supply a required check. A first-attempt title/body-only edit retains its existing metadata label, including on a draft. Retargets and metadata reruns on ready PRs keep lean main’s behavior.
- **Wheel ownership.** Draft PRs skip the wheel build. The workflow subscribes to `ready_for_review` alongside its previous PR events. Manual dispatch remains available.
- **Runner selection and dependencies.** Both workflows retain lean main’s `WED_PR_RUNNER` selectors, fork handling, helper steps and action versions. The port required no changes to `pyproject.toml` or `uv.lock`. The `assetutilities` pin remains `v0.2.1`.
- **Duplicate metadata changes.** The saved PR-validation workflow edits, ruleset README wording, replay-checkout tests, three hygiene test edits and runner-routing test edits were already represented on lean main. Those hunks were omitted. PR validation continues to run on draft code updates.
- **Workflow tests.** The new draft tests reuse lean main’s expression evaluator and job-state helper. They cover draft skips, required check names, metadata-label precedence, lightweight validation, the ready transition and an older draft rerun on the same ref. The wheel test checks the actual manual-dispatch event. The two existing trigger assertions were updated so only CI gains the ready event among the metadata-edit subscribers.

## Verification

Requested test command, run from the worktree root:

```sh
uv run --frozen --extra dev pytest tests/workflows/test_draft_prs.py tests/workflows/test_ci_triggers.py tests/workflows/test_metadata_edits.py tests/workflows/test_ci_runner_routing.py tests/ci/test_runner_routing.py tests/ci/test_replay_checkout.py tests/unit/hygiene/test_pack_lint_ruleset.py tests/unit/hygiene/test_pack_lint_workflow.py tests/unit/hygiene/test_sensitive_files_workflow.py --no-cov -p no:cacheprovider -q
```

`uv` exited with status 2 before pytest started. The sandbox made the uv cache read-only, preventing creation of the temporary file needed to acquire its lock (OS error 30). No tests ran. There was no test failure to compare with unmodified main.

`git diff --check` passed. A parsed YAML comparison against `42f15dd` confirmed that only the described triggers, concurrency expressions, job names and job guards changed. The requested pytest run remains open in an environment with a writable uv cache.
