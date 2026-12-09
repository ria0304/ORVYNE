# ORVYNE Autonomous Implementation Progress

**Branch:** `main`
**Base commit at session start:** `02ec26d` (`fixed the bugs`)
**Session date:** 2026-12-09
**Working tree:** modified (uncommitted; no commit or push performed)

This file is the persistent execution record. It is updated after each verified
milestone so a later session can resume without repeating completed work.

## Session summary

| Metric | Value |
|---|---|
| Backend pytest | **364 passed, 8 skipped** (32.50s) |
| Frontend vitest | **271 passed, 40 files** (3.18s) |
| TypeScript | **passed** (`tsc --noEmit`) |
| Production build | **passed** (chunk-size warning only) |
| Browser social suites | **5 passed** (29.9s): home visit/revocation, presence privacy, scope rejection, shared activity transport, shared activity UI |
| Services used | gateway 8001, frontend 5173, BATISSE 9001 |

## Task records

### TASK-001 — Backend suite deadlock at `test_home_presence_requires_active_session_and_allows_authorized_visitor`

- Status: **VERIFIED**
- Feature: Workstream G / test infrastructure
- Problem: full pytest run hung at 22%. Thread dump showed the test blocked in
  `ws_host.receive_json()`. Starlette's `TestClient.websocket_connect` starts a
  new blocking portal (event loop) per socket when the client is not used as a
  context manager. Two sockets therefore drove the global `PresenceHub` from two
  event loops and its `asyncio.Lock` never woke the host receiver.
- Files modified:
  - `ar-vr/tests/test_home_visit_access.py`
  - `ar-vr/tests/test_presence.py`
- Fix: both websocket test modules now use a `client` fixture that holds one
  `with TestClient(app)` context, so every WebSocket in one test shares one event
  loop. This matches production (one uvicorn loop).
- Also fixed an outdated guard test: `POST /api/collections` now requires
  `kind="room-layout"` and a valid payload, so the request reached the visit
  guard and returned the expected 403 instead of 422.
- Tests added/updated: fixture wiring; collection guard payload corrected.
- Evidence: full backend suite before fix hung > 300s; after fix 364 passed in
  32.50s.
- Known limitation: the presence hub remains an in-process singleton and is only
  correct under one event loop per process. Horizontal scaling needs a shared
  broker.

### TASK-002 — Server-authoritative shared activities

- Status: **VERIFIED**
- Feature: Workstream G shared activities
- Implementation:
  - `ar-vr/backend/app/presence.py`: added `SharedActivity`, activity kinds
    (`dance_circle`, `fountain_photo`, `high_five`), validation, proximity check
    (8 units), two-participant minimum, lobby/active/complete lifecycle, TTL
    pruning, host-disconnect cleanup, and scope isolation. The server owns
    membership and completion; clients only request actions.
  - `ar-vr/backend/app/main.py`: WebSocket protocol now handles
    `activity_start`, `activity_join`, `activity_leave`, `activity_finish`;
    broadcasts `activity` events; sends `activity_error` for invalid actions;
    includes visible activities in `welcome`; detaches users on disconnect.
    Completion writes one `shared_activity_completed` `ActivityEvents` row per
    participant.
  - New authenticated endpoint `GET /api/social/activities/recent` returns the
    signed-in user's recent shared activity records only.
- Frontend:
  - `ar-vr/frontend/src/lib/presence.ts`: activity types, normalisation,
    reducer, error messaging.
  - `ar-vr/frontend/src/hooks/usePresence.ts`: activity state, self id, action
    senders, welcome/error/event handling, cleanup on scope change.
  - `ar-vr/frontend/src/components/MallChat.tsx`: start/join/finish/leave UI
    with participant list and state, used in the mall and while visiting a home.
  - `ar-vr/frontend/src/pages/BatissePage.tsx`: wiring and props.
- Tests added:
  - Backend `tests/test_presence.py`: join→finish→per-user persistence,
    proximity rejection, host disconnect ends activity, sanitizers.
  - Frontend `src/lib/presence.test.ts`: normalisation, dedupe, welcome/ended
    reduction, error messages.
  - Browser `tests/e2e/presence.spec.ts`: two real accounts complete an activity
    through real WebSockets and both read their own recent activity record.
  - Browser `tests/e2e/shared-activity-ui.spec.ts`: two signed-in browser users
    enter the mall, start/join/finish through the UI, and both server records are
    asserted.
- Evidence: backend 12 presence tests pass; frontend 271 pass; browser 5/5 pass.
- Known limitation: activities are small real-time interactions (no shared
  building/editing, no cross-process activity registry). Activity state is
  in-memory and intentionally ephemeral; only the completion record persists.

### TASK-003 — Two-user home visit and revocation browser journey

- Status: **VERIFIED**
- Feature: Workstream G home visits / security
- Implementation: no product code change required for the core path; added a
  real two-user browser journey that proves the existing implementation.
- Test added: `ar-vr/frontend/tests/e2e/home-visit.spec.ts`
  - Host and visitor register; host uploads a plan and places furniture.
  - Visitor sends friend request, host accepts, sets `invite` policy, invites,
    visitor accepts → active session.
  - Visitor restores host furniture with `X-Visit-Host-Id` and sees the host
    lamp; the visitor UI opens Social → Friends → Visit home and shows
    "Visitor mode: viewing another user's home."
  - Visitor furniture mutation is rejected with 403.
  - Host revokes; the visitor's next guarded restore is 403 and a fresh
    `home:<host>` presence socket is rejected (browser close code 1006).
- Evidence: `home-visit.spec.ts` passed 9.4s; combined social browser run 5/5 in
  29.9s.
- Known limitation: revocation is enforced on the next request/message and by
  proactively closing the home presence socket; the visitor UI does not
  automatically navigate back to their own home, it surfaces the denial.

## Remaining work (not claimed complete)

1. Run the complete Playwright suite (now 132+ tests in 25 files) on a quiet
   machine and record every result.
2. Expand browser purchase coverage to the remaining goods shops.
3. Add a shared activity variant inside a home visit (server code already scopes
   activities, but only the mall path is browser-tested).
4. Measure FPS/memory budgets and add LOD/shadow tuning based on measurements.
5. Multi-process/PostgreSQL load testing for the wallet lock and presence (the
   current hub is single-process).
6. Remaining PARTIAL workstreams: TryOn is image-based (not 3D cloth), VELARIS
   ML is deferred, only two of twelve shops have individual browser purchases.

## Exact commands used

```bash
cd ar-vr && PYTHONPATH=backend python3 -m pytest -q -p no:cacheprovider
cd ar-vr/frontend && npm test -- --run
cd ar-vr/frontend && npm run typecheck
cd ar-vr/frontend && npm run build
cd ar-vr && python3 scripts/dev_services.py start --services gateway,frontend
cd ar-vr && python3 scripts/dev_services.py start --services batisse
cd ar-vr/frontend && PLAYWRIGHT_CHANNEL=chrome npx playwright test \
  tests/e2e/presence.spec.ts tests/e2e/shared-activity-ui.spec.ts \
  tests/e2e/home-visit.spec.ts --workers=1 --reporter=line
```

## Next automatically selected task

Run the full Playwright suite to discover any remaining browser regressions,
then expand shared activities to the home-visit path and browser-purchase
coverage for the remaining mall shops.
