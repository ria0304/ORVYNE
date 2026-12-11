# ORVYNE Phase 7 Implementation

**Date**: 2026-12-11
**Workspace**: local monorepo (`/home/user/Downloads/ORVYNE-main`), gateway `:8001`, frontend `:5173`,
BATISSE `:9001`. No GitHub, deployment or remote-service operation was performed.

## 1. Existing functionality preserved

The gateway identity, home/BATISSE pipeline, wardrobe, TryOn, VELARIS, Luna, pets, NPCs, social,
marketplace, stories, albums and creator APIs were left intact. All changes extend existing modules:
no second identity system, inventory or persistence layer was introduced. The presence hub keeps
owning sockets while the existing shared store carries cross-process events.

## 2. New features implemented

### 2.1 Three.js viewport for the world editor (P1)

`ar-vr/frontend/src/components/EditorViewport.tsx` renders the editor document the Studio edits:

- real WebGL scene with ground, grid, hemisphere/sun lighting and shadows;
- one mesh per `SceneObject` from the shared `venues3d` asset factory (identical assets to the venues);
- click picking with additive (Shift) selection writing through `selectObject`;
- `TransformControls` gizmos for translate/rotate/scale; a finished drag is committed once via
  `applyObjectTransforms`, so the editor core still owns undo/redo and the saved document;
- multi-selection: the gizmo attaches to the primary object and the measured delta is applied to every
  selected object as one undo step;
- selection outlines, preview mode (grid/gizmo hidden), resize handling and full GPU resource disposal.

`StudioPage.tsx` adds Move/Rotate/Scale mode buttons and mounts the viewport inside the existing
editor tab. Saving, versioning, ownership and collaboration permissions continue to use the existing
creation APIs unchanged.

### 2.2 Real 3D destination venues (P0)

`ar-vr/frontend/src/components/VenueExplorer.tsx` connects destination discovery to actual 3D
environments:

- every catalogue destination now resolves through the existing `venues3d` blueprint index and is
  built by `buildVenueScene` (shell, props, colliders, interactive handles);
- first-person walking with WASD/arrows, sprint, the shared `resolveCollisions` solver and room bounds;
- pointer/touch look (drag) plus on-screen touch controls for movement and interaction;
- interactive objects (doors, benches, lights, info displays, environment controls) are persisted
  per user through the existing authenticated `/api/world/objects` gateway endpoints; state is
  reloaded when the venue is reopened;
- the Phase 6 streaming policy is applied to the real render loop: frustum culling, distance-based
  LOD (full mesh vs. simplified proxy), a bounded LRU proxy-geometry cache and max draw distance;
- real instrumentation (FPS, average/p95 frame time, draw calls, geometries, textures, heap) from
  `performance.ts`, displayed in the venue HUD;
- the Studio Explore tab now labels each destination as "3D venue available" or "Discovery catalogue
  only" and offers "Enter 3D venue" only for real environments. Entrance and exit are explicit.

No empty scenes were created: all venues come from the existing blueprints with their own palettes,
props, interactives and colliders.

### 2.3 Streaming wired into the main world renderer (P0)

`ThreeViewer.tsx` now consumes `worldStreaming`:

- furniture and remote avatars are registered as streamable items each frame with world bounds;
- frustum culling and distance culling set visibility on the real objects;
- LOD tiers drop shadow casting at distance and stop skeletal animation for distant remote avatars;
- stale registry entries are pruned when objects leave the scene; per-object state is only touched
  when the LOD actually changes.

### 2.4 WYA wardrobe browser journey (P0 reliability)

The failure moved between steps because there were two real races:

1. **Initial inventory GET vs. hotbar edit.** The first `/api/inventory/state` response could arrive
   after the user assigned a wardrobe to the hotbar and overwrite it with the older server snapshot
   (a placed wardrobe became a lamp again). The fix adds a monotonic inventory revision advanced
   during render (`nextInventoryRevision`), applies a server snapshot only if the revision captured
   at request time is unchanged (`shouldApplyServerInventory`), disables catalogue edits and quick
   placement until the inventory has loaded, and restores the consumed slot if a furniture save
   fails. A failed-load retry keeps local edits instead of clobbering them.
2. **Ambiguous nearest-station prompt.** After placement the prompt could stay on a closer starter
   object, while the test walked forward blindly. A just-placed station is now selected and the
   station prompt and the E-key interaction rank the selected furniture's station first, with normal
   nearest-first ordering otherwise. Ordinary (non-station) furniture keeps its previous
   select-on-interact behaviour.

The browser test now reproduces a slow first inventory load deterministically (2.5 s delayed route)
and captures the "before" hotbar title *before* pressing F instead of after.

### 2.5 Performance statistics correctness

`percentile` now uses nearest-rank, so p95 of a small sample is the largest sample rather than an
interpolated value that understates tail latency. Expectations were updated to real values
(5 samples of 160 ms total = 31.3 fps; median of `[1,2,3,4]` = 2).

## 3. Files

### Created
- `ar-vr/frontend/src/components/EditorViewport.tsx`
- `ar-vr/frontend/src/components/VenueExplorer.tsx`
- `ar-vr/reports/ORVYNE_PHASE7_FEATURE_ROADMAP.md`
- `ar-vr/reports/ORVYNE_PHASE7_IMPLEMENTATION.md`
- `ar-vr/reports/ORVYNE_PHASE7_TEST_RESULTS.md`
- `ar-vr/reports/ORVYNE_DEPENDENCY_READINESS.md`

### Modified
- `ar-vr/frontend/src/pages/StudioPage.tsx` - editor viewport, gizmo modes, venue entry/overlay.
- `ar-vr/frontend/src/styles/global.css` - viewport and venue HUD styles.
- `ar-vr/frontend/src/components/ThreeViewer.tsx` - streaming integration, animation LOD.
- `ar-vr/frontend/src/lib/performance.ts` / `performance.test.ts` - nearest-rank percentile.
- `ar-vr/frontend/src/lib/inventory.ts` / `inventory.test.ts` - inventory revision guard.
- `ar-vr/frontend/src/pages/BatissePage.tsx` - inventory load guard, placement readiness,
  station selection.
- `ar-vr/frontend/src/hooks/WorldHud.tsx` - inventory readiness and selected-station ranking.
- `ar-vr/frontend/tests/e2e/studio.spec.ts` - editor-viewport and 3D-venue browser tests.
- `ar-vr/frontend/tests/e2e/interaction-systems.spec.ts` - deterministic slow-inventory setup and
  hotbar assertion ordering.
- `ar-vr/reports/ORVYNE_IMPLEMENTATION_STATUS.md` - refreshed status index.

## 4. Database and API changes

None. No migration, model or endpoint was added. Venue interactive state reuses
`interactive_object_states` through the existing world-objects API, scoped to the authenticated user.

## 5. Architecture changes

- The renderer now depends on the streaming policy module (previously test-only).
- The Studio owns a live Three.js viewport alongside its document core, with one-way state flow:
  viewport emits selection/transform events, the editor core remains the single source of truth.
- Venue exploration is a reusable component driven by blueprints, not a new application.

## 6. Security

No authentication was bypassed or relaxed. Venue interactions require the ORVYNE JWT and persist only
the caller's own object state. Asset URLs and scene objects are the repository's local procedural
geometry. Avatar/pet presence payloads remain server-sanitised. No secret value is logged or written.

## 7. AI integrations

No new model was added and no inference is claimed. The existing honest readiness boundary is
preserved; see `ORVYNE_DEPENDENCY_READINESS.md`.

## 8. Known limitations

- Venues have real architecture, collision, interactives, ambient NPC inhabitants with
  collision-aware patrol routes and opt-in location-specific procedural ambience. Scripted NPC
  dialogue and positional audio sources remain future enhancements.
- The editor gizmo commits one object's manipulation as a delta over the multi-selection; there is no
  box-select marquee in the viewport yet.
- Collaborative editing sessions in the viewport (live object-change events) are not implemented;
  saved-version collaboration continues to work through the existing creation APIs.
- The Redis presence adapter remains unverified without a broker; the database outbox path is the
  verified transport.
- Remote Luna/pet companion state is sanitised by the gateway and synchronised into remote avatar
  entries in the main world. A dedicated two-user browser test for companion visibility has not
  been executed.
- Story landmarks fire inside 3D venues for `explore` objectives (on entering a matching
  destination) and `interact` objectives (on using a matching object); the gateway remains the
  authority on the current objective. Scripted chapter events beyond these triggers are unchanged.
- Touch joystick and gamepad input exist in the main world; controller navigation of the editor UI
  is still partial.
- VELARIS classifiers, CatVTON and photorealistic avatar reconstruction remain blocked on external
  model assets.
