# ORVYNE Stage Progress

**Date**: 2026-12-13
**Scope**: Stage 1 (city), P0 district venues, P1 collaboration, P1 avatar/cloth, with the Luna and model-provisioning limits recorded honestly.

## Delivered in this pass

### 1. Continuous city street network (`ar-vr/frontend/src/lib/cityNetwork.ts`)

- A street grid with home, district plaza, city centre and mall anchors, and one distinct entrance for all 24 catalogue destinations.
- Roads, two sidewalks per street segment, crosswalk markings at every junction and an entrance pad per destination. Geometry is merged per material into four meshes (`city-roads`, `city-sidewalks`, `city-crosswalks`, `city-entrance-pads`) so the network costs four draw calls.
- `planCityPath(start, destinationId, plan)` A* routing snaps the player to the street grid; `findCityDestinationAt(position, radius, plan)` is the proximity-entry query.
- Wired into `ThreeViewer` (the network is part of the main world scene) and `BatissePage`/`StudioPage`: walking up to a destination entrance routes to that venue, so ordinary city navigation no longer depends on the Travel panel.
- Tests: `cityNetwork.test.ts` covers anchors, 24 distinct entrances, adjacency, crosswalks, a walkable path to every destination, proximity detection and the merged scene meshes.

### 2. District venue catalogue (`ar-vr/frontend/src/lib/district.ts`)

- Removed five duplicate ids/positions (`orvyne-museum`, `library`, `tech-lab`, `art-gallery`, `fitness-center` appeared twice).
- 24 unique venues at 24 unique positions, every one reachable from the district entry in both the plain and the home-offset navigation tests.
- Venue station type widened to `StationKind | WorldObjectKind`; `isStationKind` guards station opening; new venues use varied interior kinds (bench, info display, workbench, wardrobe).
- Pre-existing baseline breakage fixed: the unescaped `Children's Park` string, committed merge-conflict markers in `avatar.ts`.

### 3. Multiplayer collaboration (P1 #3)

- Backend `creation_collab.py`: ephemeral editing sessions with per-user cursor, selection, colour, active-editor list and a 30 s TTL; editor/owner permission checks.
- Three-way per-object scene merge (`merge_scene`) that keeps disjoint edits and reports same-object conflicts.
- Routes: `POST /api/creations/{id}/collab/join|heartbeat`, `DELETE .../collab`, `GET .../collab/editors`, `POST .../merge`.
- Frontend `collab.ts` (presence reducer, visible cursors, badge, client-side merge), `studio.ts` API functions, and `StudioPage` wiring: join while editing, heartbeat the selection every 3 s, active-editor colours in the toolbar, and merge-on-409 instead of losing work.
- Tests: `test_creation_collab.py` (3) and `collab.test.ts` (5).

### 4. Luna navigation and world awareness (P1 #5, first slice)

- `parseLunaNavigation` resolves "go to / take me to / walk to <place>" against the destination catalogue (id, exact name, prefix, then word overlap), and `parseLunaCommand` classifies it as a new `navigate` intent (specific commands like "go to studio" keep priority).
- `useLunaController` gained an `onNavigate` action; `BatissePage` plans a city route with `planCityPath`, drops the beacon waypoint at the destination entrance and confirms through Luna's speech.
- Tests: `lunaCommands.test.ts` navigation cases.

### 5. Live collaborator cursors in the editor viewport (P1 #3)

- `EditorViewport` accepts `collaborators` and draws a coloured cone + ground ring per peer cursor, disposed with the scene.
- The Studio heartbeat now publishes the primary selected object's position as the cursor, and peers' cursors are passed into the viewport.

### 6. Whole-world multiplayer performance harness (Stage 2)

- New Playwright spec `world-multiplayer-performance.spec.ts`: three authenticated clients explore the full world concurrently and their live frame stats (fps, avg/p95 frame time, draw calls, heap) are asserted and logged as a baseline.

### 7. Cruiser routing and parking on the street network (Stage 1)

- `planCityPath` now snaps to the nearest street segment as well as nodes, so a route exists from anywhere in the city (default snap covers a full grid cell; driving uses a wider snap).
- `parkingSpotFor` puts the cruiser kerbside beside a destination entrance and `planCityDriveRoute` appends that spot to the street route.
- Luna's navigation action switches to the drive route while the player is riding the cruiser, marking the parking beacon instead of a walking route.
- Tests: path from an arbitrary mid-block position, kerbside parking geometry and drive-route endpoints.

### 8. Whole-world presence and round-trip continuity (Stage 1 + 2)

- The gateway accepts a public `city` presence scope (`ALLOWED_SCOPES`), and the main world now connects presence in that scope whenever it is walking (or in the mall), instead of only inside the mall. Avatars, companions and pets therefore synchronise across the whole neighbourhood; visiting another host still switches to that host's private `home:<id>` scope.
- Leaving a venue that was entered by walking to its street entrance returns to the city (the player position is restored from the saved navigation state) instead of the Studio list; the arrival router state is consumed once.
- Tests: presence scope sanitisation test extended.

### 9. Luna knows which venue you are in (P1 #5)

- The chat `zone` may now be a validated catalogue venue id (`venue:<id>`) in addition to the five named world zones; anything else is rejected with 422, so a client still cannot inject text.
- `VenueExplorer` publishes `venue:<destinationId>` for the mounted venue and clears it on unmount, so Luna's answers follow the player from the street into an interior.
- Tests: `test_luna_chat.py` covers an accepted venue zone and rejected malformed ones.

### 10. Shared world-object state over presence (Stage 2)

- The presence protocol has a new `object` message: a client that interacts with a venue object broadcasts the resulting state to everyone in the same scope, locally and across gateway instances through the outbox bridge.
- State is sanitized server-side: bounded scalar entries only, object keys restricted to `[A-Za-z0-9._:-]`, oversized keys and non-scalar values rejected.
- Frontend: `normalizePresenceObject`, `sendObjectState` from `usePresence`, and `VenueExplorer` applies a peer's state through the same handle path as a local interaction and broadcasts its own after a successful `/api/world/objects/interact`.
- Tests: presence sanitizer test and frontend normalizer tests.

### 11. Anisotropic fabric and a faster district graph (P1 #4)

- `relaxCloth` gained `anisotropy` (0..1): per-edge structural stiffness is derived from the edge's direction, so weft threads stay taut while warp threads stretch. Garment drape and the live avatar re-drape use a mild weave.
- `ColliderIndex` (uniform grid over wall colliders) replaces brute-force collider scans in the district navigation graph and its edge validation: `createDistrict` fell from ~2.3 s to ~0.74 s with identical routes for all 24 venues.
- Tests: directional stretch and determinism cases for anisotropy; district and world-navigation suites pass.

### 12. Real-time Studio collaboration over presence (P1 #3)

- New `studio:<creationId>` presence scope, access-checked at the WebSocket handshake against the creation's owner/editor/viewer roles (a stranger is rejected with HTTP 403 before a socket is accepted).
- New `studio` presence message carrying cursor, selection and live object transforms, sanitized server-side (bounded vectors, ids and lists) and relayed locally and across gateway instances through the outbox.
- `EditorViewport` now reports the mouse pointer projected onto the ground plane and emits in-progress gizmo transforms (throttled); `useStudioCollab` sends them over the socket with coalescing, heartbeat and reconnect; peer transforms are applied to objects the local editor is not touching.
- `lib/studioCollab.ts` holds the pure rules: peer upsert/prune, cursor list and protected-object transform merge.
- Verified live against a running gateway: owner/editor exchange cursor and transforms; a stranger is refused. Tests: gateway presence sanitizer/scope tests and 7 frontend collaboration tests.

### 13. Session resumption after a reconnect (P1 #3)

- Presence stores expose `recent_session`: a session stays readable for a 120 s reconnect grace, open or closed.
- `PresenceHub.join` resumes a returning player's position, room, avatar and companion when they reconnect to the same scope, and sends the `reconnect` message the client already handles. A different scope never inherits another place's state.
- Tests: a two-hub scenario that disconnects, reconnects and asserts the resumed payload, the grace expiry and the scope guard.

### 14. Multi-instance collaboration and real downstream end-to-end runs (P1 #3, Stage 4)

- **Multi-host, locally**: a second multiprocess test starts two real gateway processes on separate ports sharing one database. A live Studio transform sent from the editor's process reaches the owner's socket on the other process, and a stranger's studio handshake is refused. This is the multi-host scenario run as multi-instance, since the project is only hosted locally.
- **TryOn contract**: the local TryOn backend exposed no `POST /api/tryon` or `GET /api/tryon/status` even though the gateway calls them. A new `routers/tryon.py` adapts them onto the existing `FittingService`, saves the preview under the served static directory and reports honestly that the result is a parametric fitting warp, not photoreal. TryOn's own suite still passes (126 passed).
- **Everything brought up locally**: WYA (9002), TryOn (9003), VELARIS (9004) and BATISSE (9001) were started and the gateway's live smoke suite ran for real: **7 passed, 1 skipped** (only the VELARIS LLM design generation, which needs `OPENROUTER_API_KEY`).
- Verified through the gateway with real services: TryOn preview generation (returns a served image URL), VELARIS 3D mesh (watertight GLB data URI, 1748 vertices), WYA login and wardrobe merge.

### 15. Live avatar motion into the cloth solver (P1 #4)

- `inertiaFromMotion` turns the change in a joint's velocity into acceleration.
- `avatar.animate` differentiates the arm/leg swing each frame, caches each garment's rest pose and re-relaxes it with that inertia, torso ellipse collision and bounded low-quality steps.
- Tests: new `inertiaFromMotion` cases in `clothSimulation.test.ts`.

### 9. Cruiser autopilot and long-session trend measurement

- `cruiserAutopilot.ts` turns the active `CityRouteGuide` into the same `InputState` the manual controls use: `yawToward`/`normaliseAngle`, steering with a deadzone, braking into sharp turns, coasting at the arrival radius, and optional boost. `ThreeViewer` feeds it to `stepVehicle` while riding with a destination selected, so the street route now drives the cruiser end to end; walking and un-guided driving are unchanged.
- `BatissePage` shows the route selector while riding too, labelled "City route guide · auto-drive".
- `worldPerformance.ts` gained `analyseWorldSessionTrend`: first-half/second-half FPS and draw-call drift plus a least-squares heap slope, yielding `stable`/`degrading`/`insufficient` and a leak-suspected flag, so gradual regressions are not averaged away by a session-wide budget pass.
- Tests: `cruiserAutopilot.test.ts` (9) and six new `analyseWorldSessionTrend` cases.
- `tests/e2e/world-long-session.spec.ts`: a 24 s guided city walk (47 samples) measured **STABLE**, fps drift +12.4%, draw-call drift −6%, heap slope 25.9 MB/min, no leak suspected.

### 10. Whole-world multiplayer load, measured

- `world-multiplayer-performance.spec.ts` now loads the full city for three authenticated clients (starter/plan home, walk mode), drives them concurrently, and scores each client against the world budget. Background-render throttling flags keep all three windows rendering.
- Measured (headless software GL floor): **11.0 / 10.7 / 5.3 fps**, p95 **139 / 139 / 218 ms**, **1688 / 1131 / 1318** draw calls, heap **168 / 129 / 165 MB**. All three **PASS** the catastrophic-regression budget.
- The revised original-vision scorecard is recorded in `ORVYNE_FINAL_VISION_GAP_REPORT.md` (74.51 → 78.4), moving only categories with new verified evidence.

### 11. Context-grounded offline Luna replies

- `luna_local_replies.py` composes deterministic replies from the same authenticated context snapshot the live provider receives: weather, simulated time/season, room/location, equipped outfit, inventory categories, active crafting jobs, recent activity and saved memories.
- `luna_service.mock_chat` uses it when no checked-in fixture is configured, still prefixed `Mock fixture:` with the unchanged warnings, so the honesty contract and existing fixtures are preserved.
- Intent-aware: `outfit-help` describes the current outfit and suggests layering, `gap-analysis` names missing basics, and free-form questions route to weather/time/place/outfit/inventory/crafting/memory/suggestion answers.
- Tests: `test_luna_local_replies.py` (10, including an endpoint test proving the reply reflects stored world weather).

### 12. Narrated story progression

- Every chapter now carries a narration line (`CHAPTER_NARRATION`) and every objective a hint (`OBJECTIVE_HINTS`) in `story_service.py`, merged into the progress payload as `current_chapter` and `current_objective.hint` (and into `get_story` chapters).
- The Studio Stories tab shows the active chapter's narration, the next objective and its hint, plus the objective count, so a story reads as a guided quest rather than a bare progress bar.
- Tests: two new `test_stories.py` cases assert narration/hint presence across the catalogue and detail views and unique objective targets.

### 15. Continuous city-to-interior world session

- `world/worldSession.ts` owns the continuity that must survive a transition: a versioned snapshot of the city player/cruiser, home, avatar and companion identity, the active destination, and the mode (`city`/`destination`), persisted to storage and validated on restore (unknown destinations fall back to the streets, unsupported versions are ignored).
- Walking to a city destination entrance now opens its real interior inside the world page instead of navigating to the Studio: `BatissePage` keeps the city scene mounted (paused through `ThreeViewer`'s existing `paused` prop) and hosts `WorldDestinationLayer`, which loads the saved venue layout and renders `VenueExplorer`.
- The interior shares the city's WebGL renderer and canvas (`ThreeViewer.onRendererReady` → `VenueExplorer.renderer`): the browser keeps one canvas and one GPU context for the world. The venue keeps its own scene graph and swaps it into that renderer, and its chrome is click-through so pointer input reaches the shared canvas.
- Activities are no longer station-only: `contextualActivityOpportunities` lets social activities start beside people, relax activities at seats and explore/collect activities at the interactive they are about, while skill/timed challenges stay on their stations.
- Exiting restores the exact street position, yaw, cruiser state and riding flag; travelling between destinations keeps the saved city snapshot; a reload resumes the interior the player was inside, while returning to the streets clears it.
- The world runtime (`StudioVisits` → `WorldRuntime` → `DestinationSession`) records the enter/exit sessions on the gateway, so the lifecycle is the same one the Studio uses.
- Tests: `worldSession.test.ts` (18) covers the 24-destination registry, the physical-interior blueprint coverage, snapshot capture/restore without aliasing, enter/travel/exit lifecycle, reload resumption, persistence round-trips, corrupt/unknown payload handling and listener isolation.

## Verification

| Check | Result |
|---|---|
| Gateway pytest | **592 passed, 9 skipped** |
| Live downstream smoke (WYA/TryOn/VELARIS/BATISSE running locally) | **7 passed, 1 skipped** |
| TryOn backend suite | **126 passed** |
| Frontend Vitest | **641 passed in 84 files** |
| TypeScript `tsc --noEmit` | passed |
| Production build | passed |
| Whole-world Playwright (`world-city-performance`) | passed (29 samples / 12 s) |
| Long-session Playwright (`world-long-session`) | passed (47 samples / 24 s, STABLE) |
| Multi-client Playwright (`world-multiplayer-performance`) | passed (3 clients, whole world) |

The 9 backend skips are the 8 optional live-downstream smoke tests and the optional Redis contract test, unchanged.

## Still open (honest)

- **Stage 1**: city destinations now run through one continuous world session - arriving at a street entrance opens the interior in-page (no route change to the Studio), the city scene stays mounted and paused, and the player position, cruiser (parked/riding), avatar and Luna companion snapshots are preserved and restored on exit (`worldSession.ts` + `StudioVisits`). A reload resumes the interior the player was inside; returning to the streets clears it. The venue renders into the city's single WebGL renderer/canvas rather than opening a second GPU context (it keeps a separate scene graph swapped into that renderer), and activities can now begin from people, seats and interactives as well as their stations (skill/timed challenges stay station-bound).
- **Stage 2**: a three-client whole-world load baseline is now measured; horizontal scaling (multiple gateway processes / Redis transport) remains future work.
- **Stage 3**: photoreal avatar reconstruction (trained checkpoints/GPU are external blockers), live Luna conversation depth (needs `OPENROUTER_API_KEY`), and navmesh.
- **Stage 4**: WYA/TryOn/VELARIS end-to-end depth with real weights; long-session and persistence measurement now covered by the harness above.
