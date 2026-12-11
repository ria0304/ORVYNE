# ORVYNE Master Audit

**Date**: 2026-12-11
**Status**: PARTIAL (core platform reliable; several externally blocked capabilities)
**Scope**: monorepo integration gateway `ar-vr/` plus BATISSE, WYA, TryOn, VELARIS and Luna Stylist.

## 1. What was inspected

- Architecture: FastAPI gateway (:8001), React 19 + Three.js frontend (:5173), BATISSE (:9001), WYA (:9002), TryOn (:9003), VELARIS (:9004), SQLite coordination database (Postgres in compose).
- Backend modules: auth, home generation, world objects, destinations, presence/store/bridge, Luna (identity, state, context, tools, memory, reminders, briefing), pets, NPCs, crafting, mall, progression, creation studio, marketplace, albums, stories, agents, AI readiness and ML adapters, avatar generation and reconstruction.
- Frontend modules: Three.js world viewer, venues, editor viewport, presence, Luna controller, input abstraction, cloth simulation and garment fit, streaming/LOD, performance instrumentation.
- Existing reports under `ar-vr/reports/` and the root README.
- Current tests: 562 gateway tests, 445 frontend unit tests, Playwright E2E specs.

## 2. Baseline test results

| Check | Result |
|---|---|
| Gateway pytest | **562 passed, 9 skipped, 0 failed** |
| Frontend Vitest | **445 passed in 60 files** |
| TypeScript `tsc --noEmit` | passed |
| Production build | passed |
| Venue browser journey | 2 passed |
| Venue performance | 1 passed |
| All-24-venue browser coverage | 1 passed |
| 8× venue transition lifecycle | 1 passed |
| WYA station journey ×3 | 3 passed (after fix) |
| TryOn + VELARIS station journeys | 2 passed |

Skipped: 8 optional live-downstream smoke tests and 1 Redis contract test (no broker/package).

## 3. Reliability findings

| Finding | Status | Evidence |
|---|---|---|
| WebSocket TestClient deadlock | **resolved earlier**: a closed SQLAlchemy Session was reused in the presence handler, leaking pooled connections. Handler now uses short-lived sessions. | presence/home-visit suites pass repeatedly inside the full run |
| WYA browser journey flake | **root-caused and fixed this session**: selected station was not included as an interaction candidate unless it was already nearest, so a nearby resource node won the prompt and the E action. Prompt and handler now include the selected station within 4 m. | 1/3 failed before, 3/3 passed after; assertions unchanged |
| Presence sync | cross-process outbox/bridge verified by automated tests, including two real gateway processes | `test_presence*.py` |
| Service startup | gateway, BATISSE and Vite were already running; no startup failure observed | browser specs connected successfully |
| Auth and isolation | JWT-scoped tests and two-user browser tests pass | `test_sso_and_gateway.py`, `multiplayer.spec.ts`, creation/venue isolation tests |

## 4. Persistence

| Data | Persistence | Verification |
|---|---|---|
| Home and furniture | coordination DB, user-scoped | gateway furniture/world tests; browser reload test (`interaction-systems.spec.ts` #10) |
| Avatar identity/customisation | `AvatarProfiles` | `test_avatar_generation.py`, avatar unit tests |
| Wardrobe inventory | gateway + WYA storage | inventory/wardrobe suites |
| World objects | `world_objects` location state | `test_world_objects.py` |
| User-created layouts | `Creations` + versions | `test_creation_studio.py`, venue E2E |
| Social relationships, companion identity | friends tables, `LunaCompanion` unique row | social/Luna suites |
| Concurrent updates | optimistic version checks | `test_stale_editor_cannot_overwrite_a_newer_version` |

Manual process-restart testing was **not** performed: the running gateway belongs to another session and must not be stopped. Persistence across sessions is covered by tests that open independent database sessions.

## 5. Service integration

| Service | Integration state |
|---|---|
| BATISSE | browser-verified floor plan → walkable home |
| WYA | wardrobe browse stubbed in browser tests; live service not running here |
| TryOn | station journey passes with stubbed generation; live service not running |
| VELARIS | design/mesh station journey passes with stubs; live service not running |
| Luna | mock/live boundary explicit; live provider unverified |

Downstream failure handling is exercised by the WYA error/retry journey and gateway contract tests: the world reports the error instead of faking results.

## 6. Known limitations and blockers

- Photo-to-3D avatar reconstruction: **BLOCKED** (no trained checkpoint, dataset, PyTorch, GPU).
- TryOn photoreal path (CatVTON): **BLOCKED** (weights, packages, GPU).
- VELARIS trained classifiers: **BLOCKED** (checkpoints, training data, torch stack).
- Luna live AI: **UNVERIFIED** (no provider key).
- Redis presence transport: **UNVERIFIED** (no package/broker).
- Real-time collaborative editing and venue-scoped presence: **NOT IMPLEMENTED**.
- Hardware controller and multi-host manual verification: **TEST BLOCKED**.

## 7. Status

**PARTIAL.** The platform is reliable and broadly functional on the paths that can run locally; the remaining gaps are either external-resource blockers or multiplayer depth, not regressions.
