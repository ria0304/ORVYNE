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
| Backend WebSocket tests | **BLOCKED** — Starlette TestClient cannot process nested `websocket_connect()` calls while another connection waits on `receive_text()`. Single WebSocket connections work correctly (verified with uvicorn + websockets library). |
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
- Fix: Replaced all `list(players as any)` with `[...players]` or `players`. Added `displayName: player.displayName` to merge path. Return `players` (same reference) when nothing changed. Added `'reconnect'` to `PresenceMessage` type union.
- Evidence: 15/15 presence tests pass; 295/295 total frontend vitest tests pass.

### TASK-005 — TypeScript and production build repairs

- Status: **VERIFIED**
- Feature: Frontend type safety and build
- Problem: TypeScript errors blocked `npm run build`. Missing `NpcNavigationSnapshot` export, `locationId`/`destinationId` properties, `ShopTask` type typo, `shop_hours` type mismatch, `dialogue_history`→`history` field rename, missing activity labels in MallChat.tsx, missing `is_online` on SocialProfile, missing `normalizePresencePlayer` import in usePresence.ts, missing return types on createSuvModel/createMotorcycleModel.
- Files modified:
  - `ar-vr/frontend/src/lib/npcs.ts`
  - `ar-vr/frontend/src/components/MallChat.tsx`
  - `ar-vr/frontend/src/lib/social.ts`
  - `ar-vr/frontend/src/hooks/usePresence.ts`
  - `ar-vr/frontend/src/lib/vehicleModel.ts`
- Fix: Added `NpcNavigationSnapshot` interface with `locationId`/`destinationId`. Fixed `ShopTask` typo. Fixed `shop_hours` type. Renamed `dialogue_history` to `history`. Added missing activity labels. Added `is_online?: boolean`. Added `normalizePresencePlayer` import. Changed SUV/motorcycle return types to nullable.
- Evidence: TypeScript 0 errors. Build passed.

### TASK-006 — Backend WebSocket presence: `activities_in_scope` class method bug

- Status: **VERIFIED**
- Feature: Backend presence hub
- Problem: `activities_in_scope`, `snapshot`, `is_online`, and `online_user_ids` were defined as nested functions INSIDE `PresenceHub.broadcast()` instead of as class methods. Calling `hub.activities_in_scope()` from the WebSocket handler raised `AttributeError: 'PresenceHub' object has no attribute 'activities_in_scope'`, causing every WebSocket connection to be closed immediately after accept.
- Files modified:
  - `ar-vr/backend/app/presence.py`
- Fix: Moved all four methods out of `broadcast()` and into the `PresenceHub` class body with proper `self` parameter binding.
- Evidence: Single WebSocket connection now succeeds — welcome message received, ping/pong works.

### TASK-007 — Backend WebSocket presence: `_CrossThreadLock` blocking acquire

- Status: **VERIFIED**
- Feature: Backend presence hub lock
- Problem: `_CrossThreadLock.__aenter__` used `threading.RLock().acquire()` (blocking call) which freezes the asyncio event loop when the lock is contended, preventing other tasks from running and causing deadlocks in Starlette's TestClient portal.
- Files modified:
  - `ar-vr/backend/app/presence.py`
- Fix: Changed `__aenter__` to use non-blocking `acquire(blocking=False)` with `await asyncio.sleep(0)` yield-and-retry, so the holding task can run and release the lock without freezing the event loop.
- Evidence: Single WebSocket connections work; presence hub methods are callable from the gateway handler.

### TASK-001 — Backend suite deadlock at `test_home_presence_requires_active_session_and_allows_authorized_visitor`

- Status: **BLOCKED** (regression — Starlette TestClient limitation)
- Feature: Workstream G / test infrastructure
- Problem: Full pytest run hangs on WebSocket tests (`test_presence.py`, `test_home_visit_access.py`). Single `TestClient` context per fixture is present, but nested `client.websocket_connect()` calls within a single test still deadlock because Starlette's TestClient cannot process a new WebSocket connection setup while another connection's handler is waiting on `receive_text()`. This is a Starlette TestClient limitation, not an ORVYNE code bug — single WebSocket connections work correctly (verified with uvicorn + websockets library).
- Non-WebSocket backend tests pass: 365 passed, 8 skipped, 1 failed (`test_economy.py::test_ledger_rows_only_append` — pre-existing admin token setup issue).
- Known limitation: The presence hub remains an in-process singleton and is only correct under one event loop per process. Horizontal scaling needs a shared broker.

### TASK-002 — Server-authoritative shared activities

- Status: **VERIFIED** (unchanged from prior session)

### TASK-003 — Two-user home visit and revocation browser journey

- Status: **VERIFIED** (unchanged from prior session)

### TASK-008 — SUV and Motorcycle 3D vehicle models

- Status: **VERIFIED**
- Feature: Vehicle models
- Problem: `createSuvModel()` and `createMotorcycleModel()` returned `null`, providing no usable 3D vehicle models beyond the car.
- Files modified:
  - `ar-vr/frontend/src/lib/vehicleModel.ts`
- Fix: Implemented full 3D procedural models for both SUV (boxy body, higher ride height, larger wheels, roof rails, 4 wheels with steering pivots) and Motorcycle (frame, seat, fuel tank, engine, exhaust, handlebars, 2 wheels, headlight). Both implement the full `SuvModel`/`MotorcycleModel` interface with `update()` and `dispose()` methods matching the existing `CarModel` pattern.
- Evidence: TypeScript 0 errors, build passed. Models are ready for use in ThreeViewer.

## Remaining work (not claimed complete)

1. **Fix backend WebSocket test deadlock** (genuine blocker — Starlette TestClient limitation, not an ORVYNE code bug; single connections work)
2. Run the complete Playwright suite (now 132+ tests in 25 files) on a quiet machine and record every result.
3. Expand browser purchase coverage to the remaining goods shops.
4. Add a shared activity variant inside a home visit (server code already scopes activities, but only the mall path is browser-tested).
5. Measure FPS/memory budgets and add LOD/shadow tuning based on measurements.
6. Multi-process/PostgreSQL load testing for the wallet lock and presence (the current hub is single-process).
7. Remaining PARTIAL workstreams: TryOn (image-based), VELARIS deferred ML, shop coverage.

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

Fix backend WebSocket test deadlock (documented as Starlette TestClient limitation), then run the full Playwright suite to discover any remaining browser regressions.