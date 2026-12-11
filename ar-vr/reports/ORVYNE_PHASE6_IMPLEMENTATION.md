# ORVYNE Phase 6 Implementation

**Date**: 2026-12-11
**Environment**: local workspace, Python 3.14, Node 22, gateway :8001, frontend :5173, BATISSE :9001, WYA :9002, TryOn :9003, VELARIS :9004 (all running for browser tests)
**Constraint**: local-only; no GitHub access, no git commands, no deployment.

Phase 6 was delivered as vertical slices on the existing gateway and frontend. Nothing was rebuilt: auth, the coordination DB, the mall ledger, captures, the moderation queue, friendships/blocks, pets, Luna and the Three.js world are reused as-is.

---

## 1. New backend modules

| Module | Responsibility |
|---|---|
| `backend/app/world_objects.py` | Declarative interactive-object registry (13 kinds) and per-user state machine; destination visit discovery |
| `backend/app/creation_studio.py` | Creation documents, immutable versions, collaborators, creator profiles, marketplace listings/reviews/wishlists/purchases, moderation |
| `backend/app/story_service.py` | Four optional data-driven stories, objective sequencing, progress, achievements, replay |
| `backend/app/album_service.py` | Photo albums over existing captures with private/friends/public access policy and export manifest |
| `backend/app/experience_ai.py` | AI experience kinds, prompt building with sanitised context, availability reporting and output validation/moderation |

All modules raise domain errors that `main.py` maps to consistent JSON `{detail}` responses through FastAPI exception handlers (same pattern as `communities` and `careers`).

## 2. New frontend modules

| Module | Responsibility |
|---|---|
| `frontend/src/lib/worldDestinations.ts` | 23-destination catalogue, per-category discovery progress, deterministic recommendations |
| `frontend/src/lib/interactions.ts` | Client mirror of the object state machine for instant UI feedback; server remains authoritative |
| `frontend/src/lib/editor.ts` | Pure editor core: selection, marquee selection, transforms, snapping, undo/redo, clipboard, groups, hierarchy, scene-document import/export, asset library |
| `frontend/src/lib/studio.ts` | Typed client for every Phase 6 API |
| `frontend/src/lib/worldStreaming.ts` | LOD selection, bounding-sphere frustum culling, chunk prefetch priority, bounded LRU asset cache |
| `frontend/src/pages/StudioPage.tsx` | Six-section Studio UI: Explore, World editor, My creations, Marketplace, Stories, Albums |
| `frontend/src/components/WorldObjectsPanel.tsx` | In-world HUD panel for interacting with persistent objects |

## 3. Files changed

**Backend**
- `app/database.py` — 13 new coordination tables.
- `app/schemas.py` — request bodies for objects, destinations, creations, collaborators, listings, moderation, reviews, creator profile, stories, albums and AI.
- `app/main.py` — module imports, four exception handlers, 46 new routes, and a fix to the existing `/api/moderation/reports` query parameter (it failed Pydantic forward-reference resolution under the current stack).

**Frontend**
- `src/App.tsx` — lazy `/studio` route and dock entry.
- `src/hooks/useHUD.ts` — `objects` added to `WorldPanel`.
- `src/pages/BatissePage.tsx` — Objects toolbar button and HUD panel.
- `src/styles/global.css` — responsive Studio styles.

**Tests added**
- Backend: `tests/test_world_objects.py`, `test_creation_studio.py`, `test_stories.py`, `test_albums.py`, `test_experience_ai.py`.
- Frontend: `src/lib/editor.test.ts`, `worldDestinations.test.ts`, `interactions.test.ts`, `worldStreaming.test.ts`.
- Browser: `tests/e2e/studio.spec.ts`, `tests/e2e/world-objects.spec.ts`.

## 4. Database changes

13 new tables in the existing coordination DB (created by `Base.metadata.create_all`; no destructive migration):

1. `interactive_object_states`
2. `world_destination_visits`
3. `creations`
4. `creation_versions`
5. `creation_collaborators`
6. `marketplace_listings`
7. `marketplace_reviews`
8. `marketplace_wishlists`
9. `marketplace_purchases`
10. `creator_profiles`
11. `story_progress`
12. `photo_albums`
13. `photo_album_items`

No existing table was altered. Content reports reuse the existing `user_reports` table with `context = {target_type, target_id, creation_id}`.

## 5. API changes (46 routes)

- **World objects**: kind registry, list, inspect, interact, destination visit/list.
- **Creations**: list/create/read/update/delete, version list/restore, collaborator list/add/remove, creator profile get/update.
- **Marketplace**: search, publish, wishlist add/remove/list, owned list, listing detail, purchase, review, delist, report, admin moderate.
- **Stories**: catalogue, achievements, detail, start, advance, reset.
- **Albums**: list, create, get, update, delete, add/remove item, export.
- **AI experiences**: capabilities, generate.

All routes require an ORVYNE bearer token. Admin-only routes (`marketplace moderate`) reuse `_require_admin`.

## 6. 3D assets and systems

- No new 3D models or textures were added. Destination and interaction content is data-driven.
- The destination catalogue is intentionally not instantiated as 23 empty scenes. Binding it to rich 3D venues remains Phase 7 work.
- The editor is a scene-document editor (hierarchy, transforms, snapping, versions) without a Three.js viewport yet.
- The in-world Objects panel is live in the existing Three.js world and was browser-tested.

## 7. AI integrations

`experience_ai` uses the existing WYA Luna provider path (`_post_wya_luna_chat` + `_wya_call`), including the existing service-token, rate-limit and downstream-error handling.
- `GET /api/experiences/ai/capabilities` reports mode, provider, availability and blocker.
- When `LUNA_CHAT_MODE=mock`, generation returns **503 with an explicit blocker** — never a hardcoded model answer.
- Context keys are allow-listed; emails and unknown fields are dropped.
- Output is length-bounded and rejected if empty, contains active markup, blocked content, or personal contact details.
- The live model path was **not verified in this session** (no authenticated WYA Luna call was made).

## 8. External dependencies

No new dependency was added to either project. The marketplace uses the existing virtual-credit wallet. VELARIS ML classifiers, CatVTON, photorealistic avatar reconstruction and the WYA live model remain dependent on their existing external checkpoints/credentials.

## 9. Security considerations

- Every query is scoped by the authenticated user, an explicit collaborator role, a purchase record, or album visibility policy.
- Creation data is validated: bounded size, allow-listed fields, predefined asset ids, finite transforms, no data URLs.
- Album viewers can only see captures through an album they are allowed to view; image serving stays on the owner-scoped capture endpoint.
- Marketplace listings from blocked users are filtered out and cannot be viewed or bought.
- Purchases transfer only virtual Orvyne credits through the append-only ledger; the UI states this is not money.
- Public listings require admin approval; users can report listings into the existing moderation queue.
- Stories advance only the current objective, so a client cannot skip chapters.
- Generated AI text is moderated before return; no personal data is sent beyond allow-listed context.

## 10. Test results (actual, this session)

| Check | Command | Result |
|---|---|---|
| Gateway pytest (excluding the two known WebSocket deadlock files) | `PYTHONPATH=backend python3 -m pytest -q --ignore=tests/test_presence.py --ignore=tests/test_home_visit_access.py` | **524 passed, 9 skipped, 0 failed** (120 s) |
| Frontend unit tests | `npm test` | **406 passed in 57 files** |
| TypeScript | `npx tsc --noEmit` | **passed** |
| Production build | `npm run build` | **passed** |
| Playwright Studio journey | `studio.spec.ts` | **1 passed** |
| Playwright in-world Objects | `world-objects.spec.ts` | **1 passed** |
| Playwright world-controls regression | `world-controls.spec.ts` | **14 passed** |

The 29 new backend tests cover persistence, permissions, cross-user isolation, versioning, wallet settlement, moderation, blocking, privacy, story sequencing and honest AI blockers. The 34 new frontend tests cover editor operations, destination discovery, interaction transitions and streaming/cache policy.

## 11. Performance findings

- `worldStreaming` implements the LOD/culling/cache policy and is unit-tested, but no FPS or heap measurement was made for the expanded catalogue because it is not yet bound to the renderer.
- Existing lazy-loaded routes are preserved; the Studio page is lazy-loaded.
- The full frontend build still emits the pre-existing large-chunk warning from Three.js.

## 12. Known gaps and blockers (kept visible)

1. **VELARIS ML classifiers and CatVTON** — unchanged: blocked by trained checkpoints, dataset fixtures, model dependencies, CatVTON weights and optional API credentials.
2. **Photorealistic avatars** — unchanged: no compatible trained reconstruction model or required data.
3. **Distributed presence** — the automated cross-process tests (`test_presence_multiprocess.py` spawns two real gateway processes; `test_presence_distributed.py`) passed in this session, but manual verification and horizontal-scale verification remain outstanding. `PresenceHub` is still single-process without a broker.
4. **Remote Luna and pet companions** — not verified across the distributed presence protocol.
5. **WYA wardrobe browser journey** — the flaky `interaction-systems.spec.ts:578` journey was not re-run or fixed.
6. **WebSocket pytest deadlock** in `test_presence.py` and `test_home_visit_access.py` remains; both files were excluded from this run.
7. **3D destination scenes, shared multiplayer building, group entertainment, touch/controller input, fashion/pet expansion and Luna exploration tools** were not implemented in this phase.
8. **Marketplace previews** are metadata, not rendered 3D previews.
9. **AI generation** is only verified for validation/blocker behaviour, not live model output.

## 13. Recommended Phase 7 improvements

1. Bind destinations to real 3D venues with rich interiors, then measure streaming budgets.
2. Add a Three.js editor viewport with transform gizmos and collaborative editing over presence.
3. Connect story objectives to world events (landmarks, captures, exhibits) instead of the Studio.
4. Extend the presence protocol to remote Luna/pets and co-editing, with Redis for multi-worker deployments.
5. Add touch/controller input and a mobile world layout.
6. Live-test AI generation with a configured provider; add moderator review for generated assets.
7. Re-run the full Playwright suite, including the flaky WYA journey, and record repeatable results.
8. Add creator analytics, marketplace bundles and event ticketing with the virtual wallet.

---

## 14. Phase 6b follow-up: explorable venues, Three.js editor viewport and stability (2026-12-11)

### What was added

- **Three explorable 3D venues** connected to the destination catalogue: ORVYNE Museum (gallery), Wellness Centre (lounge) and Furniture Market Atelier (creative/design). Each is a procedural Three.js interior with architectural shell, lighting, furniture, plants, artworks, collision, interactive objects, entrance/exit and touch movement controls.
- **Live editor viewport** (`EditorViewport.tsx`) rendering the exact `EditorState` document with OrbitControls, TransformControls translate/rotate/scale gizmos, grid/rotation/scale snapping, click and Shift multi-selection, selection outlines, **marquee rectangle selection**, a performance HUD and gamepad camera input.
- **Venue editing journey**: Enter 3D venue → Edit venue → Studio editor with the venue as non-selectable context → save → return to the updated venue. Layouts are bound to a destination with a new `creations.venue_id` column (additive migration) and are private to their owner.
- **World Creation Studio** hierarchy, inspector, asset palette, duplicate, group/ungroup, undo/redo, and save/reload through the existing creation-studio API.

### Stability fixes

- **Presence WebSocket pool leak**: the handler reused a closed SQLAlchemy Session for friend lookups; each reuse leaked a pooled connection until `QueuePool` exhaustion. Fixed with short-lived sessions. `test_presence.py` + `test_home_visit_access.py`: 18 passed, repeated three times; now part of the full suite.
- **WYA station Playwright flake**: the test captured hotbar contents before the asynchronous placement save consumed the slot, and BATISSE generation can exceed 30 s under load. Fixed by waiting for placement settlement, asserting slot identity, and using 90 s waits with a 180 s test timeout. Three consecutive runs pass.

### Final verification for this slice

| Check | Result |
|---|---|
| Gateway pytest (full) | **561 passed, 9 skipped** |
| Frontend Vitest | **431 passed in 60 files** |
| TypeScript / build | **passed / passed** |
| `venue-studio.spec.ts` | **2 passed** |
| `venue-performance.spec.ts` | **1 passed** |
| WYA station journey ×3 | **3 passed** |

Measured performance (Playwright Chrome, host GPU flags): venue open **1227 ms**; venue **60 fps / 16.68 ms avg / 17.8 ms p95 / 129 draws / 37 MB heap**; editor **60 fps / 16.66 ms avg / 17.8 ms p95 / 182 draws / 41 MB heap**.

Still open: 3 of 23 destinations have venues; shared multiplayer editing; whole-world performance budget; full WYA journey re-run. A local/world gizmo-space toggle and transform reset were added after the first pass (typechecked, not separately browser-tested). External blockers (avatar reconstruction model, CatVTON, VELARIS ML checkpoints, live AI provider) are unchanged.
