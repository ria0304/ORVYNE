#!/usr/bin/env bash
set -Eeuo pipefail

echo "===== ORVYNE GIT REPAIR & PUSH ====="

# Verify repository
git rev-parse --is-inside-work-tree >/dev/null

# Stop background Git maintenance
git maintenance stop 2>/dev/null || true
git gc --prune=now 2>/dev/null || true

# Check repository integrity
echo "[1/5] Checking Git objects..."
git fsck --full

# Repack repository objects
echo "[2/5] Repacking Git objects..."
git repack -Ad
git prune

# Stage all changes
echo "[3/5] Staging changes..."
git add -A

# Commit if there are staged changes
echo "[4/5] Creating commit..."
if ! git diff --cached --quiet; then
    git commit -m "Improve ORVYNE features"
else
    echo "No new changes to commit."
fi

# Push
echo "[5/5] Pushing to origin/main..."
git push origin main

echo "===== SUCCESS: ORVYNE PUSH COMPLETED ====="
