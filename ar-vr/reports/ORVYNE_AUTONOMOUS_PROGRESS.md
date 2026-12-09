# ORVYNE Autonomous Implementation Progress

**Branch:** `main` · **Baseline:** `61af8c6` · **Sprint 89 commit:** `05bd364` · **Date:** 2026-12-09
**Working tree:** clean after commit.

## Sprint summary

| Metric | Value |
|---|---|
| Backend pytest (non-WebSocket) | **372 passed, 8 skipped, 0 failed** |
| Backend WebSocket tests | **BLOCKED** — Starlette TestClient nested-connection deadlock |
| Frontend Vitest | **296 passed, 43 files** |
| TypeScript | **passed** |
| Production build | **passed** |
| Playwright full suite | **118 passed, 2 failed, 12 skipped, 20 did not run** (152 total) |

The Playwright suite went from **28 failed / 49 passed** at the start of the sprint to **2 failed / 118 passed** after the fixes below.

## Tasks

### TASK-101 — BATISSE upload 500
- Status: **VERIFIED**
- Cause: `Wall` schema (batisse/backend/app/geometry/schema.py) lacked `material`, but builder.py reads `existing.material` and passes `material=` to `Wall(...)`; the BATISSE editor also uses it.
- Fix: added `material: Optional[str] = None` to the Wall model (additive).
- Evidence: floor-plan upload now returns 3 rooms.

### TASK-102 — /api/identity/progress 500
- Status: **VERIFIED**
- Cause: columns added earlier to `GarmentRepresentations` were missing from `_ADDITIVE_COLUMNS`, so existing DBs lacked them.
- Fix: added the migration entries.
- Evidence: endpoint returns 200 JSON; gamification journey passes.

### TASK-103 — Email leak via public username
- Status: **VERIFIED**
- Cause: registration set `username = email`; the public profile returns `username`.
- Fix: registration derives a handle (`name_xxxxxx`); startup redacts legacy `username == email` rows.
- Evidence: public profile no longer contains the email; multiplayer isolation test asserts it.

### TASK-104 — Presence hub WebSocket bugs
- Status: **VERIFIED**
- Cause: `activities_in_scope`/`snapshot`/`is_online` were nested inside `broadcast()`; the lock used a blocking acquire.
- Fix: moved them to `PresenceHub` methods; non-blocking lock acquire with yield.
- Evidence: single and multi socket flows verified against uvicorn.

### TASK-105 — Luna HUD click interception
- Status: **VERIFIED**
- Cause: the companion HUD overlapped the Luna prompt.
- Fix: `inert` (pointer-events: none) on the HUD while the prompt is open; telemetry stays visible.
- Evidence: interaction-systems test 8 passes.

### TASK-106 — Luna canonical command tokens
- Status: **VERIFIED**
- Fix: normalize underscores and accept bare `closer`/`studio`; commands run locally instead of hitting the LLM.
- Evidence: 12/12 luna-chat tests, 6 lunaCommands unit tests.

### TASK-107 — Server-side BATISSE GLB export
- Status: **VERIFIED**
- Fix: new `home_glb_export.py` builds a validated GLB from geometry JSON with trimesh (walls split around openings, floor slabs via ear-clipping). Endpoints replace the 501 stubs. No BATISSE code changed.
- Evidence: 6 backend tests incl. round-trip through trimesh; 2 outdated 501 assertions updated.

### TASK-108 — Two-user multiplayer browser journey
- Status: **VERIFIED**
- New `tests/e2e/multiplayer.spec.ts` (5 tests): friends → home visit → shared activity in home scope → chat + emote → revocation (socket closed) → reconnect denied → private-data isolation; plus revoked visitor 403, duplicate friend request, stranger scope rejection, host-disconnect ends activity.
- Evidence: 5/5 pass.

### TASK-109 — Full browser suite
- Status: **PARTIAL**
- 118/152 passed. Remaining 2 failures: `interaction-systems.spec.ts:13` (WYA station prompt text) and `wardrobe-hangers.spec.ts:334` (expired previews), both only executed when WYA is live. 20 did not run after serial-mode failures.

## Remaining blockers
1. WebSocket pytest deadlock (Starlette TestClient) — harness limitation.
2. Two WYA-linked browser failures.
3. TryOn is not cloth simulation; VELARIS ML deferred.
4. Performance/LOD unmeasured.
5. PresenceHub single-process.

## Commands
```bash
cd ar-vr && PYTHONPATH=backend python3 -m pytest -q --ignore=tests/test_presence.py --ignore=tests/test_home_visit_access.py
cd ar-vr/frontend && npx vitest run && npx tsc --noEmit && npm run build
cd ar-vr/frontend && PLAYWRIGHT_CHANNEL=chrome npx playwright test --workers=2
```
