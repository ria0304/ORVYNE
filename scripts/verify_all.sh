#!/usr/bin/env bash
set -euo pipefail

PROJECT="/home/user/Downloads/ORVYNE-main/ar-vr"

echo "=== ORVYNE Test Summary ==="
echo ""

TOTAL=0
PASSED=0
FAILED=0
SKIPPED=0

# Run all backend tests
echo "--- Backend Tests ---"
cd "$PROJECT"
for test_file in backend/tests/test_*.py; do
    if [ -f "$test_file" ]; then
        result=$(PYTHONPATH=backend python -m pytest "$test_file" -q --tb=line 2>&1 || true)
        # Parse counts from output
        p=0; f=0; s=0
        if [[ "$result" =~ ([0-9]+)\ passed\  ]]; then p=${BASH_REMATCH[1]}; fi
        if [[ "$result" =~ ([0-9]+)\ failed\  ]]; then f=${BASH_REMATCH[1]}; fi
        if [[ "$result" =~ ([0-9]+)\ skipped\  ]]; then s=${BASH_REMATCH[1]}; fi

        TOTAL=$((TOTAL + p + f + s))
        PASSED=$((PASSED + p))
        FAILED=$((FAILED + f))
        SKIPPED=$((SKIPPED + s))

        label=$(basename "$test_file")
        echo "  $label: $p passed, $f failed, $s skipped"
    fi
done

# Run presence and speed tests separately
echo ""
echo "--- Presence Tests ---"
cd "$PROJECT/backend"
result=$(PYTHONPATH=backend python -m pytest tests/test_presence.py tests/test_presence_speed_guard.py tests/test_presence_multiprocess.py -q --tb=line 2>&1 || true)
p=0; f=0; s=0
if [[ "$result" =~ ([0-9]+)\ passed\  ]]; then p=${BASH_REMATCH[1]}; fi
if [[ "$result" =~ ([0-9]+)\ failed\  ]]; then f=${BASH_REMATCH[1]}; fi
if [[ "$result" =~ ([0-9]+)\ skipped\  ]]; then s=${BASH_REMATCH[1]}; fi
TOTAL=$((TOTAL + p + f + s))
PASSED=$((PASSED + p))
FAILED=$((FAILED + f))
SKIPPED=$((SKIPPED + s))
echo "  presence: $p passed, $f failed, $s skipped"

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
