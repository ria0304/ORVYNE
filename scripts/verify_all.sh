#!/usr/bin/env bash
set -euo pipefail

PROJECT="/home/user/Downloads/ORVYNE-main/ar-vr"

echo "=== ORVYNE Test Summary ==="
echo ""

cd "$PROJECT"
echo "--- Running all backend tests ---"
PYTHONPATH=backend python -m pytest tests/ -q --tb=line 2>&1 | tail -5

echo ""
echo "=== Summary (from pytest output) ==="
# Just show the last line which has the totals
PYTHONPATH=backend python -m pytest tests/ --tb=no 2>&1 | grep -E "passed|failed|skipped|total"
