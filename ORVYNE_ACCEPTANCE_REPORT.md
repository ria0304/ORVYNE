# ORVYNE Acceptance Report

**Local HEAD before sprint**: `dd38eca` · **Sprint commit (local, not pushed)**: `346bcaf` · **Date**: 2026-12-09
**Branch**: `main` · **Working tree**: clean · **No GitHub operations were performed.**

## Overall completion: 83% (evidence-backed)

The prior 88.5% figure credited several PARTIAL capabilities as complete. The 83% figure uses a 100-point matrix where COMPLETE earns full weight, PARTIAL half, and BLOCKED/NOT IMPLEMENTED/UNVERIFIED zero (see `ar-vr/reports/ORVYNE_MASTER_ACCEPTANCE.md` for all 23 rows). At 75% credit for PARTIAL the figure is ≈88%, bracketing the baseline; 83% is the conservative number.

## Verified checks

| Check | Result |
|---|---|
| Backend pytest (non-WebSocket) | 372 passed, 8 skipped, 0 failed |
| Backend WebSocket tests | BLOCKED (Starlette TestClient nested-connection deadlock; product sockets verified against uvicorn) |
| Frontend Vitest | 296 passed, 43 files |
| TypeScript | 0 errors |
| Production build | passed (dist 1.5 MB, 9 JS assets) |
| Playwright full suite (last full run) | 118 passed, 2 failed, 12 skipped, 20 did not run (152 total) |

## Fixed this sprint

- BATISSE floor-plan upload 500 (`Wall.material` missing from the schema).
- `/api/identity/progress` 500 (missing additive migration columns).
- Email leak through the public `username` field (now derived handles; legacy rows redacted).
- Presence hub WebSocket defects (`activities_in_scope` nested in `broadcast()`; blocking lock).
- Luna HUD intercepted prompt clicks; Luna parser ignored canonical tokens.
- `minimal-test.spec.ts` syntax error that aborted the Playwright suite.
- Server-side BATISSE GLB export implemented in the gateway (was 501).

## Still incomplete

- WebSocket pytest deadlock (Starlette TestClient limitation).
- `interaction-systems.spec.ts:13` (WYA station prompt in a stateful serial test).
- Full WYA browser wardrobe journey not green.
- TryOn is image-based + colour/type 3D garment, not cloth simulation.
- VELARIS trained ML models deferred (deterministic fallbacks only).
- FPS/memory unmeasured; no LOD.
- PresenceHub is single-process.

## Evidence

- New two-user journey: `ar-vr/frontend/tests/e2e/multiplayer.spec.ts` (5 tests).
- GLB export: `ar-vr/tests/test_home_glb_export.py` (6 tests).
- All work is committed locally as `346bcaf`; nothing was pushed to GitHub.
