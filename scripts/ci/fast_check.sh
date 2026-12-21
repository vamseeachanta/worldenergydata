#!/usr/bin/env bash
# One command to run before opening a pull request (about 2 to 3 minutes).
# Runs the tests the PR gate would select for the files changed against
# origin/main, with the same markers, timeout and quarantine as CI.
# Usage: bash scripts/ci/fast_check.sh [base-ref]
set -euo pipefail
export UV_PYTHON=3.12
cd "$(git rev-parse --show-toplevel)"
base="${1:-origin/main}"
if [[ "$base" == origin/main ]]; then git fetch -q origin main; fi
if ! git rev-parse --verify -q "$base" >/dev/null; then
  echo "fast_check: base ref $base not found; fetch it or pass one as the first argument" >&2; exit 2
fi
committed=$(git diff --no-renames --name-only "$base"...HEAD) || { echo "fast_check: cannot diff against $base" >&2; exit 2; }
changed=$( { printf '%s\n' "$committed"; git diff --no-renames --name-only HEAD; git ls-files --others --exclude-standard; } | sort -u)
if [ -z "$changed" ]; then echo "fast_check: no changed files against $base"; exit 0; fi
selection=$(printf '%s\n' "$changed" | GITHUB_EVENT_NAME=pull_request python3.12 scripts/ci/select_test_targets.py --files-from -)
echo "$selection"
xdist=$(printf '%s\n' "$selection" | sed -n 's/^xdist_targets=//p')
seq=$(printf '%s\n' "$selection" | sed -n 's/^seq_targets=//p')
deselect=()
while read -r node; do deselect+=(--deselect "$node"); done \
  < <(sed -e 's/#.*//' -e '/^[[:space:]]*$/d' scripts/ci/quarantine.txt)
run() { # exit code 5 means no tests collected, which is not a failure
  set +e; WED_FAST_GATE=1 uv run pytest --no-cov -p no:cacheprovider --timeout=60 --durations=50 -p no:dash -p no:faker -q --tb=short "$@" "${deselect[@]}"
  rc=$?; set -e; [ "$rc" -eq 0 ] || [ "$rc" -eq 5 ] || exit "$rc"; }
# shellcheck disable=SC2086 # targets are space-separated lists
[ -z "$xdist" ] || run $xdist -n logical --maxprocesses=4 --dist=worksteal
# shellcheck disable=SC2086
[ -z "$seq" ] || run $seq
echo "fast_check: passed"
