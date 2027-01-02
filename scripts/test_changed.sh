#!/usr/bin/env bash
# Run locally the tests the PR gate would run for this branch, in parallel.
#
#   bash scripts/test_changed.sh              # PR selection vs origin/main, pytest -n auto
#   bash scripts/test_changed.sh --base REF   # compare with another ref
#   bash scripts/test_changed.sh --dry-run    # print the targets and stop
#   bash scripts/test_changed.sh --all        # the full set the nightly Main full run uses
#   bash scripts/test_changed.sh -- -x -k foo # anything after -- goes to pytest
#
# Selection is the workflow's own: scripts/ci/select_test_targets.py --emit-matrix
# in pull-request mode (the same call domain-matrix.yml makes), with the CI test
# runner's markers (WED_FAST_GATE=1: no nightly_only, no network), 60 s timeout
# and quarantine. CI spreads the shards over several jobs; here every xdist
# shard runs in one pytest -n auto session and the seq shards run after it.
# If the selector fails, the script falls back to the changed test files plus
# a smoke subset for diagnostics and still exits nonzero.
set -uo pipefail

all=0 dry=0 base=origin/main extra=()
while [ $# -gt 0 ]; do
  case "$1" in
    --all) all=1 ;;
    --dry-run) dry=1 ;;
    --base) base="${2:?--base needs a ref}"; shift ;;
    --base=*) base="${1#--base=}" ;;
    -h|--help) sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    --) shift; extra=("$@"); break ;;
    *) echo "test_changed: unknown option $1 (see --help)" >&2; exit 2 ;;
  esac
  shift
done

root=$(git rev-parse --show-toplevel) || exit 2
cd "$root" || exit 2
export UV_PYTHON=3.12 PYTHONUTF8=1

# Python for the stdlib-only selector, and the pytest command.
if command -v uv >/dev/null 2>&1; then
  py=(uv run --no-project --python 3.12 python)
  pytest_cmd=(uv run --python 3.12 --extra test pytest)
else
  py=()
  for cand in python3.12 python3 python; do
    if command -v "$cand" >/dev/null 2>&1 && "$cand" -c 'import sys' >/dev/null 2>&1; then
      py=("$cand"); break
    fi
  done
  if [ ${#py[@]} -eq 0 ] && command -v py >/dev/null 2>&1; then py=(py -3.12); fi
  [ ${#py[@]} -gt 0 ] || { echo "test_changed: no uv and no Python found" >&2; exit 2; }
  pytest_cmd=("${py[@]}" -m pytest)
fi

# Quarantine: deselect each listed node in both spellings, as domain-matrix.yml does.
deselect=()
while IFS= read -r node; do
  node="${node%$'\r'}"; node="${node%%#*}"
  node="${node#"${node%%[![:space:]]*}"}"; node="${node%"${node##*[![:space:]]}"}"
  [ -n "$node" ] || continue
  case "$node" in tests/*) alt="${node#tests/}" ;; *) alt="tests/$node" ;; esac
  deselect+=(--deselect "$node" --deselect "$alt")
done < <(cat scripts/ci/quarantine.txt 2>/dev/null)

run() { # run <env-assignment> <pytest args...>; exit code 5 (nothing collected) is a pass
  local envset="$1"; shift
  echo "+ $envset pytest $*" | cut -c1-400
  env "$envset" "${pytest_cmd[@]}" --no-cov -p no:cacheprovider -p no:dash -p no:faker \
    -q --tb=short "$@" "${deselect[@]}" ${extra[@]+"${extra[@]}"}
  local rc=$?
  [ "$rc" -eq 5 ] && rc=0
  return "$rc"
}

started=$(date +%s)
status=0
if [ "$all" -eq 1 ]; then
  # Same split as .github/workflows/main-full-run.yml (WED_NIGHTLY=1: every marker).
  unset WED_FAST_GATE
  targets=()
  for p in tests/*; do
    case "$p" in tests/integration|tests/performance|tests/__pycache__) continue ;; esac
    if [ -d "$p" ]; then targets+=("$p"); else case "${p##*/}" in test_*.py) targets+=("$p") ;; esac; fi
  done
  echo "test_changed --all: ${#targets[@]} parallel targets, then tests/integration tests/performance"
  [ "$dry" -eq 1 ] && { printf '%s\n' "${targets[@]}" tests/integration tests/performance; exit 0; }
  run WED_NIGHTLY=1 "${targets[@]}" -n auto --dist=worksteal --timeout=300 --durations=20 || status=$?
  run WED_NIGHTLY=1 tests/integration tests/performance --timeout=300 --durations=20 || status=$?
  echo "test_changed --all: $([ "$status" -eq 0 ] && echo passed || echo "FAILED ($status)") in $(( $(date +%s) - started )) s"
  exit "$status"
fi

# Changed files: committed on the branch, staged or unstaged, and untracked.
if [ "$base" = origin/main ]; then
  git fetch -q origin main 2>/dev/null || echo "test_changed: could not fetch origin/main; using the local copy" >&2
fi
if ! git rev-parse --verify -q "$base^{commit}" >/dev/null; then
  echo "test_changed: base ref $base not found; fetch it or pass --base REF" >&2; exit 2
fi
changed=$(
  {
    git diff --no-renames --name-only "$base"...HEAD &&
    git diff --no-renames --name-only HEAD &&
    git ls-files --others --exclude-standard
  } | tr -d '\r' | sort -u
) || { echo "test_changed: could not list changes against $base" >&2; exit 2; }
if [ -z "$changed" ]; then echo "test_changed: no changed files against $base; nothing to run"; exit 0; fi
echo "test_changed: $(printf '%s\n' "$changed" | wc -l | tr -d ' ') changed file(s) against $base"

# PR selection, exactly as domain-matrix.yml computes it, flattened into two lists.
read_matrix='
import json, sys
xdist, seq = [], []
for line in sys.stdin:
    if line.startswith("matrix="):
        for shard in json.loads(line[len("matrix="):])["include"]:
            (xdist if shard["mode"] == "xdist" else seq).extend(shard["targets"].split())
if not xdist and not seq:
    sys.exit("selector printed no matrix")
def keep(targets):
    out = []
    for t in dict.fromkeys(targets):
        if not any(t != p and t.startswith(p.rstrip("/") + "/") for p in targets):
            out.append(t)
    return " ".join(out)
print("xdist=" + keep(xdist))
print("seq=" + keep(seq))
'
xdist="" seq="" how=selector
if sel=$(printf '%s\n' "$changed" | GITHUB_EVENT_NAME=pull_request "${py[@]}" scripts/ci/select_test_targets.py --emit-matrix --files-from - 2>&1) \
   && flat=$(printf '%s\n' "$sel" | "${py[@]}" -c "$read_matrix" 2>&1); then
  xdist=$(printf '%s\n' "$flat" | sed -n 's/^xdist=//p')
  seq=$(printf '%s\n' "$flat" | sed -n 's/^seq=//p')
  printf '%s\n' "$sel" | grep '^scope='
else
  how=fallback
  status=2
  echo "test_changed: selector failed; running changed test files plus smoke" >&2
  printf '%s\n' "${sel:-}" "${flat:-}" | tail -5 >&2
  for t in tests/unit/core tests/unit/common tests/contracts tests/workflows tests/governance; do
    [ -e "$t" ] && xdist="$xdist $t"
  done
  while IFS= read -r f; do
    case "$f" in tests/*.py) [ -f "$f" ] && case "${f##*/}" in test_*.py|*_test.py) xdist="$xdist $f" ;; esac ;; esac
  done <<< "$changed"
fi
echo "xdist targets ($how): ${xdist:-none}"
echo "seq targets ($how): ${seq:-none}"
[ "$dry" -eq 1 ] && exit "$status"

# shellcheck disable=SC2086 # targets are space-separated lists of paths
[ -z "${xdist// /}" ] || run WED_FAST_GATE=1 $xdist -n auto --dist=worksteal --timeout=60 --durations=10 || status=$?
# shellcheck disable=SC2086
[ -z "${seq// /}" ] || run WED_FAST_GATE=1 $seq --timeout=60 --durations=10 || status=$?
echo "test_changed: $([ "$status" -eq 0 ] && echo passed || echo "FAILED ($status)") in $(( $(date +%s) - started )) s"
exit "$status"
