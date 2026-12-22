#!/usr/bin/env bash
# Pre-PR check: Black and isort on the changed Python files, at the versions CI
# pins in uv.lock and with CI's file selection (scripts/ci/select_lint_targets.py),
# then scripts/test_changed.sh (the PR gate's test selection, pytest -n auto).
# Formatting caused 16 of 41 PR CI failures on 20-22 Dec 2026 (batch c146).
#
# Usage: bash scripts/ci/fast_check.sh [base-ref]   # default origin/main
#        bash scripts/ci/fast_check.sh --format-only [base-ref]
set -uo pipefail

format_only=0
if [ "${1:-}" = --format-only ]; then format_only=1; shift; fi
base="${1:-origin/main}"

root=$(git rev-parse --show-toplevel) || exit 2
cd "$root" || exit 2

if command -v uv >/dev/null 2>&1; then
  py=(uv run --no-project --python 3.12 python)
else
  py=()
  for cand in python3.12 python3 python; do
    command -v "$cand" >/dev/null 2>&1 && { py=("$cand"); break; }
  done
  [ ${#py[@]} -gt 0 ] || { echo "fast_check: no uv and no Python found" >&2; exit 2; }
fi

if [ "$base" = origin/main ]; then
  git fetch -q origin main 2>/dev/null || echo "fast_check: could not fetch origin/main; using the local copy" >&2
fi
if ! git rev-parse --verify -q "$base^{commit}" >/dev/null; then
  echo "fast_check: base ref $base not found; fetch it or pass a ref" >&2; exit 2
fi

# The versions the CI Lint step reads from uv.lock.
pinned='import tomllib
lock = tomllib.load(open("uv.lock", "rb"))["package"]
v = {p["name"]: p["version"] for p in lock}
print(v["black"], v["isort"])'
if ! versions=$("${py[@]}" -c "$pinned"); then
  echo "fast_check: could not read the black and isort versions from uv.lock" >&2; exit 2
fi
read -r black isort <<< "$versions"

# Same changed set as scripts/test_changed.sh: branch commits, working tree, untracked.
work=$(mktemp -d) || exit 2
trap 'rm -rf "$work"' EXIT
{ git diff --no-renames --name-only --diff-filter=d "$base"...HEAD
  git diff --no-renames --name-only --diff-filter=d HEAD
  git ls-files --others --exclude-standard; } | tr -d '\r' | sort -u > "$work/changed.txt"
git ls-files -ci --exclude-standard -- src tests > "$work/ignored.txt"
selection=$("${py[@]}" scripts/ci/select_lint_targets.py --files-from "$work/changed.txt" \
  --ignored-from "$work/ignored.txt" --out-dir "$work/lists") || exit 2
mode=$(sed -n 's/^mode=//p' <<< "$selection")

if command -v uvx >/dev/null 2>&1; then
  black_cmd=(uvx --python 3.12 "black==$black")
  isort_cmd=(uvx --python 3.12 "isort==$isort")
else
  # Without uv, use the installed tools only at CI's exact versions.
  black_cmd=("${py[@]}" -m black) isort_cmd=("${py[@]}" -m isort)
  have_black=$("${black_cmd[@]}" --version 2>/dev/null | sed -nE '1s/^black,? ([0-9][^ ]*).*/\1/p')
  have_isort=$("${py[@]}" -c 'import isort; print(isort.__version__)' 2>/dev/null)
  if [ "$have_black" != "$black" ] || [ "$have_isort" != "$isort" ]; then
    echo "fast_check: need black $black and isort $isort (found '${have_black:-none}', '${have_isort:-none}'); install uv" >&2
    exit 2
  fi
fi

echo "fast_check: black $black, isort $isort on changed files against $base (mode $mode)"
format_status=0
case "$mode" in
  full)
    "${black_cmd[@]}" --check --diff src/ tests/ || format_status=1
    "${isort_cmd[@]}" --check-only --diff src/ tests/ || format_status=1
    ;;
  changed)
    xargs -0 -r "${black_cmd[@]}" --check --diff < "$work/lists/format.lst" || format_status=1
    xargs -0 -r "${isort_cmd[@]}" --check-only --diff --filter-files < "$work/lists/format.lst" || format_status=1
    ;;
  none) echo "fast_check: no changed Python files under src/ or tests/" ;;
  *) echo "fast_check: unknown lint mode '$mode'" >&2; exit 2 ;;
esac
if [ "$format_status" -ne 0 ]; then
  echo "fast_check: formatting FAILED; CI's Lint check would fail the same way." >&2
  echo "  Fix: uvx black==$black <files> && uvx isort==$isort <files>" >&2
fi
[ "$format_only" -eq 1 ] && exit "$format_status"

# Run the tests even when formatting failed, so one pass reports both.
bash scripts/test_changed.sh --base "$base"
test_status=$?
[ "$format_status" -ne 0 ] && exit 1
exit "$test_status"
