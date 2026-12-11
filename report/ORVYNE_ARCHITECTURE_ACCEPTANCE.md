# ORVYNE Architecture Acceptance

**Date:** 2026-12-11 · Criteria for calling the redesign successful. Status of each item is evidence-based: PASS (verified now), PARTIAL (implemented but incomplete), PENDING (planned, not implemented).

## A. Definition of success (from the product brief)

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | One coherent world architecture | PARTIAL | Target architecture + runtime modules implemented and tested; `BatissePage` still hosts the world during migration |
| 2 | Frontend is a world client, not a dashboard shell | PARTIAL | World is the root route and the runtime layer exists; dock still exposes separate pages |
| 3 | All subsystems behave as integrated world capabilities | PARTIAL | Service integration map defined; stations still modals/pages |
| 4 | Player and avatar identity are authoritative | PARTIAL | `avatar_profiles` + ORVYNE JWT are authoritative; surface forks remain |
| 5 | Destinations follow a common lifecycle | PASS (core) | `destinationSession` lifecycle implemented + tested; `VenueExplorer` not yet migrated |
| 6 | Interactions use consistent world contracts | PARTIAL | `interactions.ts` + `world_objects.py` share kind definitions; router not yet in runtime |
| 7 | Persistent state is clearly owned | PASS | `ORVYNE_DATA_AND_PERSISTENCE_ARCHITECTURE.md` ownership matrix |
| 8 | Multiplayer synchronization has defined authority | PASS | `ORVYNE_MULTIPLAYER_ARCHITECTURE.md`; existing presence verified |
| 9 | Luna integrates with world context | PARTIAL | Context port designed; runtime context not wired |
| 10 | Activities can generate meaningful progression | PASS (core) | `activityBridge` (8 categories) + `world_sessions` journey progress + `worldGateway` implemented + tested; UI wiring remains a Stage 3 increment |
| 11 | Existing independent services remain reliable | PASS | Baseline suite 562 passed, 9 skipped; no downstream code changed |
| 12 | Architecture can grow without tight coupling | PASS | Registry/declarative patterns; new destination or activity needs data, not gateway edits |
| 13 | Migration does not destroy working functionality | PASS | Additive only; full regression re-run |

## B. Technical acceptance checks

| Check | Command | Required | Result (2026-12-11) |
|---|---|---|---|
| Gateway suite | `cd ar-vr && PYTHONPATH=backend python3 -m pytest -q` | all pass | **569 passed, 9 skipped** (92 s) |
| Frontend unit | `cd ar-vr/frontend && npx vitest run src --testTimeout=30000` | all pass | **486 passed in 67 files** |
| TypeScript | `npm run typecheck` | 0 errors | **0 errors** |
| Build | `npm run build` | success | **built** (pre-existing chunk-size warning) |
| Runtime modules | `npx vitest run src/world` | all pass | **38 passed in 6 files** |
| Journey persistence | `tests/test_world_sessions.py` | all pass | **7 passed** |
| No destructive migration | schema diff review | only new tables/columns | **2 new tables** (`world_destination_sessions`, `world_journey_progress`); no existing table altered |

Note on the default frontend timeout: three CPU-heavy pathfinding tests (`district.test.ts`, `worldNavigation.test.ts`) exceed vitest's 5 s per-test default on this machine under load. They pass with `--testTimeout=30000` and are unrelated to the world-runtime changes (they fail identically when run alone). This matches the pre-existing note in `ORVYNE_ACCEPTANCE_REPORT.md`.

## C. User journey acceptance (PART 8 of the brief)

| Step | Supported by | Status |
|---|---|---|
| 1 Authenticate | `auth.py`, `login/register`, JWT | PASS (existing) |
| 2 Enter the universe | `/` world route | PASS (existing) |
| 3 Home & neighbourhood load | starter/floor-plan home, `house_assignments` | PASS (existing) |
| 4 Avatar appears | `avatar_profiles` + `avatar.ts` | PASS (existing) |
| 5 Move and interact | `usePlayerControls`, `player.ts`, `interactions.ts` | PASS (existing) |
| 6 Luna available | Luna HUD/companion | PASS (existing) |
| 7 Enter home | home scene | PASS (existing) |
| 8 Customize home | BATISSE upload/editor/furniture | PASS (existing) |
| 9 Wardrobe | WYA station | PASS (existing) |
| 10 TryOn visualization | fitting room | PASS (existing) |
| 11 VELARIS | display case / venue | PASS (existing) |
| 12 Explore destinations | 26 destinations with 26 interiors | PASS (existing) |
| 13 Meet friends and NPCs | social + NPC simulation | PASS (existing) |
| 14 Participate in activities | shared activities, stories, crafting | PARTIAL (activity bridge new) |
| 15 Create and save world content | Creation Studio | PASS (existing) |
| 16 World preserves state | coordination DB | PASS (existing) |
| 17 Disconnect and return | session restore | PASS (existing) |

## D. Performance acceptance

| Metric | Target | Status |
|---|---|---|
| Runtime per-frame allocation | no new per-frame allocation of descriptors | PASS by design + tests |
| HUD render rate | bounded, not per frame | PASS by design |
| Scene streaming | existing LOD/frustum/LRU policy reused | PASS (existing tests) |
| FPS/memory | measured, no regression | PENDING (Stage 7 profiling) |

## E. What is explicitly not accepted as done

- Full migration of `BatissePage`/`VenueExplorer` onto the runtime.
- Destination-scoped multiplayer and shared-object versioning.
- Server-authoritative journey replacing localStorage in the UI.
- Load-tested multiplayer capacity.
- Photorealistic avatar/try-on/AI models (checkpoint-blocked; deterministic fallbacks only).

## F. Sign-off procedure

A stage is accepted when: (1) all checks in §B pass, (2) the relevant user journey rows are PASS, (3) the status table in this document is updated with the command output or artifact path, (4) no new non-claim is violated (no faked previews, no MMO claims, no XP/payment gating of essentials).
