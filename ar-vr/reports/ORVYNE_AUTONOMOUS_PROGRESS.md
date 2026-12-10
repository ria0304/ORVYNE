# ORVYNE Autonomous Implementation Progress

**Branch:** `main` · **Local HEAD before sprint:** `dd38eca` · **Sprint commit (local, not pushed):** `346bcaf` · **Date:** 2026-12-09
**Working tree:** clean after commit. **No GitHub operations were performed.**

## Sprint summary

| Metric | Value |
|---|---|
| Backend pytest (non-WebSocket) | **372 passed, 8 skipped, 0 failed** |
| Backend WebSocket tests | **BLOCKED** — Starlette TestClient nested-connection deadlock |
| Frontend Vitest | **296 passed, 43 files** (3 flaky under parallel load; clean rerun passed) |
| TypeScript | **passed** |
| Production build | **passed** (dist 1.5 MB, 9 JS assets) |
| Playwright full suite (last full run) | **118 passed, 2 failed, 12 skipped, 20 did not run** (152 total) |

## Tasks

### TASK-201 — BATISSE upload 500
- Status: **VERIFIED** · Cause: `Wall` schema lacked `material` while `builder.py` read/wrote it. Fix: added `material: Optional[str] = None`. Evidence: upload returns 3 rooms.

### TASK-202 — /api/identity/progress 500
- Status: **VERIFIED** · Cause: new `GarmentRepresentations` columns missing from `_ADDITIVE_COLUMNS`. Fix: added them. Evidence: endpoint 200; gamification journey passes.

### TASK-203 — Email leak via public username
- Status: **VERIFIED** · Fix: registration derives `name_xxxxxx`; startup redacts legacy `username == email`. Evidence: public profile contains no email.

### TASK-204 — Presence hub WebSocket defects
- Status: **VERIFIED** · Cause: `activities_in_scope`/`snapshot`/`is_online` nested in `broadcast()`; blocking lock. Fix: moved to class methods; non-blocking acquire with yield. Evidence: socket flows verified against uvicorn.

### TASK-205 — Luna HUD click interception
- Status: **VERIFIED** · Fix: HUD `inert` while the prompt is open. Evidence: interaction-systems test 8 passes.

### TASK-206 — Luna canonical command tokens
- Status: **VERIFIED** · Fix: normalize underscores, accept bare `closer`/`studio`. Evidence: 12/12 luna-chat, 6 unit tests.

### TASK-207 — Server-side BATISSE GLB export
- Status: **VERIFIED** · Fix: `home_glb_export.py` builds a validated GLB from geometry (trimesh). No BATISSE change. Evidence: 6 backend tests incl. round-trip.

### TASK-208 — Two-user multiplayer browser journey
- Status: **VERIFIED** · New `multiplayer.spec.ts` (5 tests): friends → visit → shared activity → chat/emote → revocation → reconnect denied → isolation; plus 403, duplicate request, stranger scope, host-disconnect.

### TASK-209 — Wardrobe-hangers mesh-failure test
- Status: **VERIFIED** · Updated to the retired stand-in preview; re-verified passed (7.6s).

### TASK-210 — Full browser suite
- Status: **PARTIAL** · 118/152 passed in the last full run. Remaining: `interaction-systems.spec.ts:13` (WYA station prompt in a stateful serial test).

## Remaining blockers
1. WebSocket pytest deadlock (Starlette TestClient).
2. `interaction-systems:13` WYA station prompt.
3. Full WYA browser wardrobe journey not green.
4. TryOn is not cloth simulation; VELARIS ML deferred.
5. FPS/memory unmeasured; no LOD.
6. PresenceHub single-process.

## Commands
```bash
cd ar-vr && PYTHONPATH=backend python3 -m pytest -q --ignore=tests/test_presence.py --ignore=tests/test_home_visit_access.py
cd ar-vr/frontend && npx vitest run && npx tsc --noEmit && npm run build
cd ar-vr/frontend && PLAYWRIGHT_CHANNEL=chrome npx playwright test --workers=2
```
