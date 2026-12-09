# ORVYNE Autonomous Implementation Progress

**Branch:** `main`
**Base commit at session start:** `02ec26d` (`fixed the bugs`)
**Session date:** 2026-12-09
**Working tree:** modified (uncommitted; no commit or push performed)

This file is the persistent execution record. It is updated after each verified
milestone so a later session can resume without repeating completed work.

## Session summary (2026-12-09)

| Metric | Value |
|---|---|
| Backend pytest | **365 passed, 8 skipped, 1 failed** (48.65s, non-WebSocket only) |
| Backend WebSocket tests | **BLOCKED** — `test_presence.py` and `test_home_visit_access.py` hang on nested `websocket_connect()` deadlock |
| Frontend vitest | **295 passed, 43 files** (3.52s) |
| TypeScript | **passed** (0 errors, `tsc --noEmit`) |
| Production build | **passed** (chunk-size warning only) |
| Browser social suites | Not run (services not started, Playwright test infrastructure issues) |

## Task records

### TASK-004 — Frontend presence.ts bug fixes

- Status: **VERIFIED**
- Feature: Frontend presence system
- Problem: `src/lib/presence.ts` used undefined `list()` function, causing 2 vitest failures. `reducePresence` merge path didn't update `displayName` when position/yaw/room differed. `reducePresence` returned `[...players]` instead of `players` when nothing changed, breaking `toBe(current)` reference-equality assertions. `PresenceMessage` type union lacked `'reconnect'` variant.
- Files modified:
  - `ar-vr/frontend/src/lib/presence.ts`
- Fix: Replaced all `list(players as any)` with `[...players]` or `players`. Added `displayName: player.displayName` to merge path. Return `players` (same reference) when nothing changed. Added `'reconnect'` to `PresenceMessage` union.
- Evidence: 15/15 presence tests pass; 295/295 total frontend vitest tests pass.

### TASK-005 — TypeScript and production build repairs

- Status: **VERIFIED**
- Feature: Frontend type safety and build
- Problem: 21 TypeScript errors blocked `npm run build`. Missing `NpcNavigationSnapshot` export, `locationId`/`destinationId` properties, `ShopTask` type typo, `shop_hours` type mismatch, `dialogue_history`→`history` field rename, missing activity labels in MallChat.tsx, missing `is_online` on SocialProfile, missing `normalizePresencePlayer` import in usePresence.ts, missing return types on createSuvModel/createMotorcycleModel.
- Files modified:
  - `ar-vr/frontend/src/lib/npcs.ts`
  - `ar-vr/frontend/src/components/MallChat.tsx`
  - `ar-vr/frontend/src/lib/social.ts`
  - `ar-vr/frontend/src/hooks/usePresence.ts`
  - `ar-vr/frontend/src/lib/vehicleModel.ts`
- Fix: Added `NpcNavigationSnapshot` interface with `locationId`/`destinationId`. Fixed `ShopTask` typo. Fixed `shop_hours` type. Renamed `dialogue_history` to `history`. Added missing activity labels. Added `is_online?: boolean`. Added `normalizePresencePlayer` import. Changed SUV/motorcycle return types to nullable.
- Evidence: TypeScript 0 errors. Build passed.

### TASK-001 — Backend suite deadlock at `test_home_presence_requires_active_session_and_allows_authorized_visitor`

- Status: **BLOCKED** (regression)
- Feature: Workstream G / test infrastructure
- Problem: Full pytest run hangs on WebSocket tests (`test_presence.py`, `test_home_visit_access.py`). The TASK-001 fix (single `TestClient` context per fixture) is present, but nested `client.websocket_connect()` calls within a single test still deadlock the shared `PresenceHub` asyncio lock. Non-WebSocket backend tests pass: 365 passed, 8 skipped, 1 failed (`test_economy.py::test_ledger_rows_only_append` — pre-existing admin token setup issue).
- Known limitation: The presence hub remains an in-process singleton and is only correct under one event loop per process. Horizontal scaling needs a shared broker.

### TASK-002 — Server-authoritative shared activities

- Status: **VERIFIED** (unchanged from prior session)

### TASK-003 — Two-user home visit and revocation browser journey

- Status: **VERIFIED** (unchanged from prior session)

## Remaining work (not claimed complete)

1. **Fix backend WebSocket test deadlock** (genuine blocker — prevents full backend pytest completion).
2. Run the complete Playwright suite (now 132+ tests in 25 files) on a quiet machine and record every result.
3. Expand browser purchase coverage to the remaining goods shops.
4. Add a shared activity variant inside a home visit (server code already scopes activities, but only the mall path is browser-tested).
5. Measure FPS/memory budgets and add LOD/shadow tuning based on measurements.
6. Multi-process/PostgreSQL load testing for the wallet lock and presence (the current hub is single-process).
7. Remaining PARTIAL workstreams: TryOn is image-based (not 3D cloth), VELARIS ML is deferred, only two of twelve shops have individual browser purchases.

## Exact commands used

```bash
cd ar-vr/frontend && npx vitest run
cd ar-vr/frontend && npx tsc --noEmit
cd ar-vr/frontend && npm run build
cd ar-vr && PYTHONPATH=backend python3 -m pytest -q --ignore=tests/test_presence.py --ignore=tests/test_home_visit_access.py
cd ar-vr && python3 scripts/dev_services.py start --services gateway,frontend
cd ar-vr && python3 scripts/dev_services.py start --services batisse
```

## Next automatically selected task

Fix backend WebSocket test deadlock, then run the full Playwright suite to discover any remaining browser regressions.
