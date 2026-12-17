#!/usr/bin/env bash
set -euo pipefail

PROJECT="/home/user/Downloads/ORVYNE-main/ar-vr"

echo "=== ORVYNE Test Summary ==="
echo ""

cd "$PROJECT"
echo "Running all backend tests (this may take ~2min)..."
PYTHONPATH=backend python -m pytest tests/ --tb=line -q 2>&1 | tail -1

echo ""
echo "=== Summary ==="
# Show the pytest totals line
PYTHONPATH=backend python -m pytest tests/ --tb=no -q 2>&1 | grep -oP '(passed|failed|skipped).+ Total: \d+' || echo "Could not parse totals"

echo ""
if [ $? -eq 0 ]; then
    echo "Status: ALL GOOD"
else
    echo "Status: Review test output above"
fi
