# ORVYNE Migration Roadmap

**Date:** 2026-12-11 · Strangler migration (ADR-013). Each stage leaves a working, tested application.

## Ground rules

1. No stage removes functionality before its replacement is verified.
2. Every stage ends with: backend pytest green, frontend vitest green, typecheck green, build green.
3. Feature flags gate UI cutovers (client-side registry + gateway config), defaulting to the old path until the new path is proven.
4. Data changes are additive; rollback is deleting the new table/column or flipping the flag.

## Stage 1 - Discovery (done)

- Mapped all systems, dependencies, databases, APIs, routes and test suites: `ORVYNE_ARCHITECTURE_AUDIT.md`, `ORVYNE_CURRENT_ARCHITECTURE.md`.
- Executed baseline: 562 backend tests passed, 9 skipped; frontend spot tests pass.
- Identified duplicate responsibilities (avatar, Luna, destination, progression, presence, wardrobe) and missing abstractions (runtime, destination lifecycle, event envelope, world session, activity definition, server journey, AI registry).

## Stage 2 - Architecture (done in documents)

- Compared three alternatives, selected C (`ORVYNE_TARGET_ARCHITECTURE.md` §1).
- Recorded decisions (`ORVYNE_ARCHITECTURE_DECISION_RECORDS.md`).
- Defined runtime, multiplayer, data and integration designs.

## Stage 3 - World foundation (partially implemented in this change)

Implemented now:
- `ar-vr/frontend/src/world/worldEvents.ts` - typed event envelope + ordered bus with unsubscribe.
- `ar-vr/frontend/src/world/destinationRegistry.ts` - validated descriptor registry.
- `ar-vr/frontend/src/world/destinationSession.ts` - lifecycle state machine with safe failure/unload.
- `ar-vr/frontend/src/world/activityBridge.ts` - declarative activity → progression mapping.
- `ar-vr/frontend/src/world/worldRuntime.ts` - orchestrator (enter/exit/dispatch/subscribe) built on the above.
- `ar-vr/frontend/src/world/worldGateway.ts` - the runtime's `WorldServicePort` implemented over the gateway API (interactions, destination sessions, progression, journey/session reads).
- `ar-vr/backend/app/world_sessions.py` - server-side destination session + journey progress with additive persistence, exposed at `/api/world/sessions/*` and `/api/world/journey*`.
- Unit tests for each (`src/world/*.test.ts`, `tests/test_world_sessions.py`).

Remaining in Stage 3 (next increments):
- Wire `worldRuntime` into `BatissePage` behind a flag (canvas/renderer ownership stays in the page).
- Migrate `VenueExplorer` to consume `destinationSession` instead of owning lifecycle.
- Unify `worldDestinations` and `district` venue ids in a compatibility map.
- Add a server journey endpoint consumed by `JourneyBar` (server becomes authoritative; localStorage becomes a cache).
- Correct the default presence scope so the neighbourhood is not advertised as the mall.

## Stage 4 - Integration of world capabilities

- Station workspaces become destination capabilities with world context passed to WYA/TryOn/VELARIS calls.
- Avatar surfaces all read `avatar_profiles` through `avatarIdentity.ts` (remove per-surface forks).
- Luna consumes runtime context (destination, activity, nearby entities) through a context port.
- BATISSE build mode becomes a runtime mode with the same object contract as venues.

## Stage 5 - Multiplayer

- Add destination instance/member state; extend presence scopes to `venue:<id>`.
- Shared objects gain owner + version; collaborative editing uses optimistic concurrency.
- Reconnection snapshot: full member/activity state on rejoin.
- Load test the hub and document measured capacity before any scale claim.

## Stage 6 - Progression

- Journey/quests fully server-owned; client journey becomes a projection.
- Activity definitions cover all eight categories (construction, wardrobe, fitting, exploration, creation, social, narrative, world-building).
- Collections, reputation, social/creator milestones consume the same event stream.
- Guardrail: essential functionality never requires XP or payment.

## Stage 7 - Optimization

- Profile the runtime tick and HUD; verify no per-frame React renders.
- Scene streaming: verify LOD/frustum/LRU budgets across the 26 destinations.
- Reduce gateway coupling: extract routers from `main.py` into domain routers without changing URLs.
- Verify persistence round-trips for every state class.

## Stage 8 - Acceptance

- Full regression: backend pytest, frontend vitest, typecheck, build.
- Playwright journeys: enter world → home → station → venue → exit → return with preserved state; two-user visit.
- User journey checklist from `ORVYNE_ARCHITECTURE_ACCEPTANCE.md` signed off with evidence.

## Migration risk register

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Runtime wiring breaks `BatissePage` | Medium | High | Flag-gated; page keeps renderer; runtime is pure TS with tests |
| Journey duplication (client + server) diverges | Medium | Medium | Server authoritative; client cache cleared on mismatch |
| Presence scope change breaks tests | Medium | Medium | Keep current default until tests updated; change explicitly |
| Object version conflicts frustrate users | Low | Medium | Friendly conflict UI; retry |
| Gateway router extraction regresses routes | Low | High | Route inventory test comparing OpenAPI paths |
| Performance regressions from event bus | Low | Low | Bounded queues; measured in Stage 7 |
| Downstream services unavailable during acceptance | High | Medium | Capabilities degrade honestly; core world unaffected |
| Scope creep into MMO claims | Medium | High | Explicit non-claims; measured capacity only |
