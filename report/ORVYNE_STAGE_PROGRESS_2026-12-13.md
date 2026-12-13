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

### 4. Live avatar motion into the cloth solver (P1 #4)

- `inertiaFromMotion` turns the change in a joint's velocity into acceleration.
- `avatar.animate` differentiates the arm/leg swing each frame, caches each garment's rest pose and re-relaxes it with that inertia, torso ellipse collision and bounded low-quality steps.
- Tests: new `inertiaFromMotion` cases in `clothSimulation.test.ts`.

## Verification

| Check | Result |
|---|---|
| Gateway pytest | **574 passed, 9 skipped** |
| Frontend Vitest | **555 passed in 78 files** |
| TypeScript `tsc --noEmit` | passed |
| Production build | passed |

The 9 backend skips are the 8 optional live-downstream smoke tests and the optional Redis contract test, unchanged.

## Still open (honest)

- **Stage 1**: after entering a destination the session is still one place at a time and player position resets between venues; the cruiser is not yet routed by the new street graph; per-venue activities are still mostly station-driven.
- **Stage 2**: whole-world multiplayer load measurement, live cursor rendering in the 3D viewport (presence data and merge exist; the viewport draws no peer cursors yet), multi-host testing.
- **Stage 3**: photoreal avatar reconstruction (CatVTON/trained checkpoints/GPU are external blockers), Luna navigation between destinations and contextual world actions, navmesh.
- **Stage 4**: WYA/TryOn/VELARIS end-to-end depth, long-session performance and persistence measurement.
