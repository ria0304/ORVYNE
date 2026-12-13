# ORVYNE — Seamless Continuous World Mission (2026-12-13)

Implementation pass on top of the entrance-anchored venue cells. A parallel session was active in the same shared tree (Book of Fate/journey files); this pass avoided its in-flight files except for shared-host wiring in `BatissePage`/`ThreeViewer`. No new dependencies; no API breaks (additive snapshot fields only).

## A. What changed

- **`ar-vr/frontend/src/components/WorldDestinationLayer.tsx`** — Destination layout loading is now a shared, cached streamer: `prefetchDestinationLayout()` loads the saved Studio layout ahead of arrival (bounded cache: 8 entries, 30 s TTL so edits are picked up), and the layer consumes the same promise on entry instead of starting the network fetch at the doorway. Carries `entryPitch` through to the venue.
- **`ar-vr/frontend/src/components/ThreeViewer.tsx`** — New `onCityDestinationNear` callback fired on change within `CITY_PREFETCH_RADIUS` (30 m) of an entrance, so layouts stream in during approach. Street NPC meshes are now registered in the existing frustum/LOD streamer alongside furniture and remote avatars (shadow budget by LOD, culled beyond 90 m).
- **`ar-vr/frontend/src/lib/cityNetwork.ts`** — `CITY_PREFETCH_RADIUS = 30` next to the existing entrance radius.
- **`ar-vr/frontend/src/pages/BatissePage.tsx`** — Wires proximity prefetch, captures entry pitch at the doorway, passes it to the venue layer, restores pitch on street exit, and persists venue pitch in position reports.
- **`ar-vr/frontend/src/world/worldSession.ts`** (+ tests) — Optional clamped `pitch` on city and venue-local player snapshots: captured on save, validated on restore (legacy pitch-less snapshots remain valid), so yaw **and** view tilt survive doorway transitions in both directions.
- **`ar-vr/frontend/src/components/VenueExplorer.tsx`** — Fresh entries start at the doorway camera pitch (resumed entries at their saved pitch); position reports include pitch; the frozen street inhabitant layer (`world-inhabitants`) is hidden with the other bulk city groups while a placed venue cell is active and restored on exit — no stale street copies render in/around the interior, and the indoor inhabitants are the same persistent identities.
- **`ar-vr/frontend/src/lib/npcs.ts`** — `NpcLayer.meshes()` accessor so the host renderer can stream/LOD NPC meshes.

Internal plan followed: trace first (arrival → session capture → layer mount → cell placement → local simulation → exit restore), then fix the measurable seams (network wait at the door, frozen duplicate layer, lost pitch, unstreamed NPCs) without rewriting the working cell/session architecture.

## B. Functional status (mission criteria)

| # | Criterion | Status | Evidence / limit |
|---|---|---|---|
| 1 | Home-to-street traversal | PARTIAL | Existing portal/room system unchanged; unit suites pass; no browser traverse run this pass |
| 2 | Street-to-destination traversal | PARTIAL | Walk-to-pad arrival intact; layout now prefetched within 30 m; hand-off still occurs at the threshold |
| 3 | Physical entry and exit | PARTIAL | Cell anchored at the real doorframe, exit through the same entrance, exact pose restore; still a mounted cell + short dolly, not walk-through geometry |
| 4 | Position and camera continuity | PARTIAL | Position/yaw/pitch carried city→venue→city and persisted for reload (unit-verified); browser camera feel unverified this pass |
| 5 | Avatar continuity | PARTIAL | Same shared avatar/outfit/presence identity everywhere (prior pass); unchanged here, no browser check this pass |
| 6 | NPC continuity | PARTIAL | Same persistent identities street↔venue; street layer hidden indoors (no duplicates/frozen copies); street NPCs still do not physically walk through venue doors — indoor posts are their venue presence |
| 7 | Luna follow and destination navigation | PARTIAL | Follow/stay state persists across the door and Luna follows locally indoors; she reappears beside the player on entry rather than walking through the doorway |
| 8 | Vehicle continuity | PARTIAL | Cruiser/riding snapshot restore unchanged and unit-covered; parked state near entrances preserved |
| 9 | Object interaction across locations | PARTIAL | Venue objects via gateway + presence sync; named-hint targeting fixed last pass; stationary service doors unchanged |
| 10 | World-state restoration | PARTIAL | Session enter/exit/reload/pitch covered by unit tests (56 world/city/streaming/venue tests pass); full browser traverse not re-run |
| 11 | Streaming and unloading | PARTIAL | Layout prefetch cache (bounded/TTL), venue proxy LOD, NPC/furniture/remote frustum+LOD streaming; city bulk groups are hidden, not unloaded, and no exterior shell is pre-mounted |
| 12 | Multiplayer visit compatibility | PARTIAL | Presence identity + home-scope fixes intact; venue presence scopes unchanged; no two-client browser run this pass |

No criterion is claimed COMPLETE end-to-end for this pass because browser traversal was not re-run; the integration is unit/build-verified.

## C. Original vision impact

- The doorway no longer waits on the network: saved layouts stream in during the approach, directly reducing the “separate application” feel at all 24 entrances.
- Camera continuity is now three-axis (position, yaw, pitch) across both threshold directions and reloads, not just position/yaw.
- Indoors, only the venue’s own inhabitants render — the frozen street crowd no longer leaks into the shared scene, closing a visible duplication seam.
- Populated streets are cheaper: NPC meshes join furniture/remote avatars in frustum culling and LOD shadow budgets.
- Remaining spatial gap is unchanged in kind: interiors are entrance-anchored cells with a short dolly, not pre-visible attached geometry with one controller walking through.

## D. Remaining work

1. **Pre-mount the venue shell on approach** — build the cell (or at least its exterior) inside the streaming radius so the real building is visible from the street; today only pad + doorframe show.
2. **Single-controller doorway** — collapse fade/dolly hand-off: carry velocity/grounding across the threshold and let the player walk out through the door gap without an interaction prompt swap.
3. **Door-crossing agents** — street NPCs posted to a shop and Luna should physically traverse entrances (path through door gap between street and venue-local sims) instead of being represented by indoor counterparts/reappearance.
4. **Real chunk unloading** — hide-only bulk groups should become unloadable city chunks with disposal, once street furniture/NPC/vehicle state is externalised per chunk.
5. **Browser traversal verification** — scripted walk home→street→entrance→inside→exit with camera/avatar/NPC/Luna/vehicle assertions, plus repeated enter/leave memory profiling.

## E. Regression and integration

- BATISSE home/editing, WYA wear, TryOn, VELARIS, Galleria/wallet/inventory, NPC conversations, Book of Fate, Studio/creator, multiplayer presence/visits, shared activities/objects, and gamepad paths were not restructured; shared-host edits are additive (new optional callback/props, optional snapshot field).
- Full frontend suite and production build pass (below); backend untouched this pass.
- World-session change is backward compatible: old stored snapshots without `pitch` still restore.

## Verification actually performed

- `npx tsc --noEmit` clean.
- Targeted: `worldSession` + `cityNetwork` + `worldStreaming` + `venues3d` — **56 passed**.
- Full frontend Vitest — **681 passed in 87 files**; production build passed.
- Not performed: browser home→street→venue walkthrough, hardware gamepad, long-session/memory profiling, live downstream services.

## F. Honest completion estimate

Continuous-world area: **85% → 86%** (+1 for approach streaming, pitch continuity, de-duplicated inhabitants, NPC LOD; the walk-through/pre-mounted-shell step remains the large remainder). Overall original-vision completion: **≈80%** (+1). Not derived from test or commit counts.

---

## Addendum — shell streaming + walk-out pass (same day)

### Implemented

- **Venue shell streams in on approach.** `buildVenueShellPreview()` (shell-only build: floor/ceiling/walls with the entrance gap) is mounted into the city scene at the real entrance placement while the player is within the 30 m prefetch radius (`VenueShellPreview` in `WorldDestinationLayer.tsx`, driven by the `nearCityDestination` state in `BatissePage`). The full interior still builds on entry; the preview is disposed (geometry/materials) on entry or when the player leaves the radius, so no duplicate shell/interior overlap persists. Unit-tested for all 24 blueprints (build, placement, dispose).
- **Walk out through the doorway.** Reaching the front threshold inside the entrance gap (past entry grace + intro dolly) now exits through the same door the player entered by, in addition to the existing prompt/Escape/gamepad exits. Exit still restores the exact saved street pose (position/yaw/pitch/vehicle).

### Evidence update

- Browser: `world-hosted-resume.spec.ts` **passed** against a locally started gateway — seeded destination session resumes the hosted interior embedded in the city and leaving restores/clears to `city` (legacy pitch-less snapshot exercised end-to-end).
- Frontend: full Vitest and production build pass; `tsc` clean; shell-preview unit test added (24 destinations).
- Criteria 2/3/11 remain **PARTIAL**: the shell is visible on approach and exit is physical, but control still hands off at the threshold (entry dolly/fade, prompt-assisted entry), the preview shell has no street-side collision, and street NPCs/Luna still reappear rather than walk through doors.

### Revised estimate

Continuous-world area **86% → 87%**, overall **≈81%**.


---

## Addendum 2 — solid shell + browser proof

- Preview shell is now **solid from the street**: `venueShellWorldColliders` (entrance gap open) join player collision within the approach radius and drop out on entry. Unit-tested.
- Graphics quality applies **live** in the city viewer; standalone venues honour saved quality and shared venues no longer override the city renderer.
- Venue Luna gained wardrobe/help/status parity.
- Browser: `world-hosted-resume`, `venue-presence` (two visitors, avatars/Luna/pets), `world-services` — **3 passed**. Criteria 11/12 evidence upgraded accordingly; doorway hand-off and agent door-traversal remain PARTIAL.
- Continuous-world estimate: **87% → 88%**; overall **≈81% → 82%** on the mission-report scale (audit-scale ≈73% weighted — see checklist audit).

---

## Addendum 3 — Luna door traversal + endurance proof

- Luna now enters through the doorway behind the player on fresh entries and, when following, walk-out exits wait (bounded) until she reaches the threshold — she traverses, rather than teleporting/yanking.
- Street NPCs posted to a destination already route there over the district graph (`planDoorwayPath`); verified by trace, no change required.
- Browser endurance: long-session city walk **STABLE** (heap slope 0.00 MB/min, 46 samples); 8× venue enter/leave heap flat (36 MB, growth 0). Criteria 11 (streaming/unloading) and 10 (restoration) evidence strengthened; single-controller threshold and cross-sim agent crossing remain PARTIAL.
- Continuous-world estimate: **88% → 89%**.


---

## Addendum 4 — live context + assessed items

- Live Luna payload now carries saved looks and equipped colours end-to-end (gateway legacy context + WYA allowlist), closing the mock/live context gap.
- Wear forwarding, BATISSE resize/materials, and sandbox-inventory gating were assessed and deliberately left unchanged with rationale recorded in the checklist audit (addendum 4) — no behaviour was silently altered.


---

## Addendum 5 — dwell + touch + editor quality

- Entrance hand-off requires a 0.75 s dwell in the entrance radius (no walk/drive-by captures); touch walk mode gains Interact/Jump buttons on the same input paths as keyboard; the Studio editor viewport honours saved graphics quality.
- Hosted-resume browser spec still passes. Continuous-world estimate: **89% → 90%** (mission scale).
