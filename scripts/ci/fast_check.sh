#!/usr/bin/env bash
# Kept for old instructions and the Makefile: runs scripts/test_changed.sh,
# the one local pre-push command (PR selection against origin/main, pytest -n auto).
# Usage: bash scripts/ci/fast_check.sh [base-ref]
set -euo pipefail
exec bash "$(git rev-parse --show-toplevel)/scripts/test_changed.sh" --base "${1:-origin/main}"
