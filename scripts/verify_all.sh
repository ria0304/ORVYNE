#!/usr/bin/env bash
set -euo pipefail

PROJECT="/home/user/Downloads/ORVYNE-main/ar-vr"

echo "=== ORVYNE Test Summary ==="
echo ""

# Run all tests at once
cd "$PROJECT"
echo "--- All Backend Tests ---"
RESULT=$(PYTHONPATH=backend python -m pytest tests/ -q --tb=line 2>&1)
echo "$RESULT"

# Parse counts
TOTAL=0
PASSED=0
FAILED=0
SKIPPED=0

if [[ "$RESULT" =~ Totals:\ \(\)\ Total:\ ([0-9]+)\] ]]; then
    TOTAL=${BASH_REMATCH[1]}
fi
if [[ "$RESULT" =~ Passed:\ ([0-9]+) ]]; then
    PASSED=${BASH_REMATCH[1]}
fi
if [[ "$RESULT" =~ Failed:\ ([0-9]+) ]]; then
    FAILED=${BASH_REMATCH[1]}
fi
if [[ "$RESULT" =~ Skipped:\ ([0-9]+) ]]; then
    SKIPPED=${BASH_REMATCH[1]}
fi

# Fallback parsing
if [ "$TOTAL" -eq 0 ]; then
    # Parse per-line
    PASSED=$(echo "$RESULT" | grep -oP '[0-9]+ passed' | grep -oP '[0-9]+' | awk '{s+=$1} END {print s+0}' || echo 0)
    FAILED=$(echo "$RESULT" | grep -oP 'FAILED \(\d+\)' | grep -oP '[0-9]+' | awk '{s+=$1} END {print s+0}' || echo 0)
    SKIPPED=$(echo "$RESULT" | grep -oP '[0-9]+ skipped' | grep -oP '[0-9]+' | awk '{s+=$1} END {print s+0}' || echo 0)
    TOTAL=$((PASSED + FAILED + SKIPPED))
fi

echo ""
echo "=== Summary ==="
echo "Total: $TOTAL"
echo "Passed: $PASSED"
echo "Failed: $FAILED"
echo "Skipped: $SKIPPED"

if [ "$FAILED" -eq 0 ]; then
    echo "Status: ALL GOOD"
else
    echo "Status: SOME TESTS FAILED - review needed"
fi
