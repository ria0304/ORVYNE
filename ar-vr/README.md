# ar-vr — Integration Layer

**ORVYNE** — Personal Virtual Home & Lifestyle Universe

This directory holds the gateway and unified frontend that connect BATISSE, WYA, TryOn, VELARIS and Luna Stylist into one virtual home. The original projects stay independent; this layer coordinates them behind one ORVYNE account without merging their databases or business logic.

> **Current status.** ORVYNE is implemented as one integrated product rather than milestone-gated stages. The gateway, authenticated coordination database, React/TypeScript frontend, BATISSE-backed 3D home, walkable doors, complete looks, station workspaces, inventory, personal-space collections and the personal gallery are all present. The world now persists simulated hour, season, wind, door and window state; avatar identity is restored into the third-person figure; WYA garments have cached GLB representations with honest fidelity labels; scheduled inhabitants follow hourly routines and remember conversations; `GET /api/identity/progress` exposes private counts, achievements and activity. Live WYA, TryOn and VELARIS generation still requires those services to be reachable; gateway-stubbed tests only prove ORVYNE routing, state and error handling.
 See the root [`README.md`](../README.md) for the full endpoint table, architecture overview and execution checkpoint.

## Purpose

- **API gateway:** one authenticated API in front of BATISSE, WYA, TryOn and VELARIS; Luna chat uses WYA's Luna router.
- **Shared frontend:** one React app for floor-plan upload, 3D home, wardrobe, fitting room, jewellery display and Luna HUD.
- **Coordination DB:** SQLite tables for users, downstream links, navigation, furniture, inventory, room assignments, complete looks, Luna state, world simulation, avatar identity, NPCs, activity and garment representations.
- **Honest integration:** downstream failures are surfaced as errors; generated previews and meshes are not faked.

## Directory Structure

```text
ar-vr/
├── README.md
├── pyproject.toml
├── package-lock.json              # stale empty root lockfile; preserved
├── arvr_integration.db             # local coordination database; preserve
├── backend/
│   ├── app/
│   │   ├── main.py                # FastAPI gateway routes
│   │   ├── config.py              # environment configuration
│   │   ├── database.py            # SQLAlchemy models and engine
│   │   ├── schemas.py             # shared Pydantic models
│   │   ├── auth.py                # ORVYNE account and downstream links
│   │   └── services/              # BATISSE, WYA, TryOn and VELARIS adapters
│   ├── config.py                  # duplicate legacy config; app imports app/config.py
│   ├── requirements.txt
│   └── env.example
├── frontend/
│   ├── package.json
│   ├── vite.config.ts             # strict port 5173
│   ├── src/
│   │   ├── components/            # 3D viewer, station workspaces, HUD
│   │   ├── hooks/                 # shared UI and station state
│   │   ├── lib/                   # API client, geometry/portal and furniture logic
│   │   └── pages/                 # BATISSE home and integration pages
│   └── tests/e2e/                 # Playwright journeys and fixtures
├── scripts/
│   └── dev_services.py            # managed local startup, status and shutdown
└── tests/                         # gateway pytest suite
```

The database file is created relative to the Uvicorn launch directory unless `DATABASE_URL` says otherwise. Treat existing SQLite files as local data, not disposable build output.

## Integration Philosophy

- **Independence first:** each project keeps its own database, API and business logic.
- **Integration via adapters:** the gateway calls downstream REST APIs through `httpx` adapters configured from `backend/app/config.py`.
- **One user boundary:** ORVYNE JWT identity scopes navigation, furniture, room assignments and complete looks; downstream credentials are coordinated through the gateway.
- **Honest readiness:** health reports downstream availability. A degraded health response is not silently converted into success.

## What Works Now

### Gateway and frontend

- Unified registration, login, session restore, logout and downstream link status.
- BATISSE upload, scale and geometry-driven 3D home generation.
- Room polygons, wall collision, walkable openings, portal cooldown and persisted room restoration.
- Furniture placement, removal back to inventory, minimap, F3 coordinates, first/third-person camera and walk mode.
- Per-user room functions, discovered-room tracking, weather, simulated hour, season, wind, door/window state and the `O` world overview.
- Named personal-space snapshots with atomic, confirmed restore from the `P` creations panel; gallery captures are listed and deleted from the `G` panel.
- Persistent avatar type/colours, scheduled in-world inhabitants, private progress and activity history.
- WYA garments can be synchronised into cached GLB representations with procedural/fidelity reporting; no physically accurate fit is claimed.
- Luna HUD state, chat proxy and persisted zone/battery reports.
- Modal inventory, station, pause and Luna panels trap keyboard focus and expose `aria-modal`.
- Adapter health contracts are tested offline; optional live smoke tests can be enabled explicitly.
- Gateway-stubbed Playwright coverage for WYA, TryOn and VELARIS station workflows.

### Wardrobe station

- `wardrobe` furniture exposes a contextual `E` prompt within interaction range.
- The dedicated workspace browses WYA garments through the authenticated gateway.
- Loading, empty, error and retry states are explicit.
- The selected garment is preserved when the workspace is closed and reopened.

### Fitting-room station

- `fitting-room` furniture opens a dedicated TryOn workspace.
- Generation requires an explicit garment with a photo.
- Preview results, loading state, duplicate-request prevention, failures and expired URLs are reported honestly.
- The selected garment is preserved when the workspace is closed and reopened.

### Jewellery-display station

- `display case` furniture opens a dedicated VELARIS workspace.
- Trends, design generation and `/api/velaris/mesh` generation run through authenticated gateway routes.
- Returned GLB meshes are displayed in the existing `ThreeViewer`.
- Malformed design responses, missing meshes and mesh failures do not claim success.

### Complete-look workflows

- Garments can be saved with optional WYA fabric classification, TryOn preview metadata and VELARIS design parameters.
- Looks are versioned envelopes scoped to the ORVYNE JWT user id.
- Restore regenerates meshes from design parameters and rejects raw `data:model/...` GLB payloads.
- Saved looks can be deleted through the authenticated gateway; deletion is scoped to the signed-in user.
- Expired previews and failed regeneration are reported honestly.

## Development

### Prerequisites

- Python 3.9+ for the gateway and tests.
- Node.js for the frontend.
- BATISSE on `9001` for floor-plan geometry; WYA on `9002`, TryOn on `9003` and VELARIS on `9004` for live generation.

### Quick Start

Managed workflow from `ar-vr/`:

```bash
python3 scripts/dev_services.py validate
python3 scripts/dev_services.py start
python3 scripts/dev_services.py status
python3 scripts/dev_services.py stop
```

`start` manages gateway, BATISSE and frontend. `start --all` also manages WYA, TryOn and VELARIS. The script never kills processes it did not start; use `status` to identify external services already occupying ports. In development, `start` also injects reusable 0600 secrets from `.dev-runtime` and a local WYA `DB_PATH` when configured values are placeholders or missing; explicit environment values take precedence.

Manual startup for troubleshooting:

```bash
# 1. Backend
cd backend
python -m pip install -r requirements.txt
cp env.example .env
# Edit .env only for non-local deployments; defaults use the port map below
uvicorn app.main:app --reload --host 127.0.0.1 --port 8001

# 2. Frontend, in another terminal
cd ../frontend
npm install
npm run dev
```

- Gateway: `http://127.0.0.1:8001` (docs at `/docs`).
- Frontend: `http://127.0.0.1:5173` (strict port).
- Set `VITE_API_URL` if the gateway is not at `http://127.0.0.1:8001`.

### Port Map

| Service | Backend |
|---|---:|
| `ar-vr` gateway | 8001 |
| BATISSE | 9001 |
| WYA | 9002 |
| TryOn | 9003 |
| VELARIS | 9004 |
| Standalone Luna server | 8002 |

These ports match the gateway defaults in `backend/app/config.py`. The separate Luna server is optional; `/api/luna/chat` uses WYA's Luna router.

### Environment Variables

Create `backend/.env` from `backend/env.example`:

```env
BATISSE_BASE_URL=http://127.0.0.1:9001
WYA_BASE_URL=http://127.0.0.1:9002
TRYON_BASE_URL=http://127.0.0.1:9003
VELARIS_BASE_URL=http://127.0.0.1:9004
INTEGRATION_JWT_SECRET=replace-with-a-real-secret
DATABASE_URL=sqlite:///./arvr_integration.db
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

`env.example` now matches the local port map and includes both frontend origins in `CORS_ORIGINS`. Adjust it only for non-local deployments.

## API Overview

The root [`README.md`](../README.md) is the canonical endpoint table. Main gateway areas are:

| Area | Purpose |
|---|---|
| Meta | `/api/health` with downstream readiness |
| Auth | register, login, `me`, logout |
| BATISSE | upload, geometry, scale, GLB export |
| Navigation | authenticated state get/set; legacy user-id routes remain for compatibility |
| Furniture | authenticated save/restore/delete |
| Integration | room assignments, complete-look save/list/delete |
| WYA | wardrobe, browse, recommendations, score, fabric scan, 3D representation report/sync/model |
| TryOn | preview generation and status |
| VELARIS | design generation, trends and GLB mesh generation |
| Luna | chat, state, follow and expression routes |
| World | authenticated world state, room interactions, door opening and window toggling |
| Identity | authenticated avatar profile and progress |
| NPCs | hour-aware inhabitant list, presence preference, private conversation history and in-world picking; disabled NPCs are refused with HTTP `409` |

### Unified NPC home and district navigation (N36.1)

- **Unified graph:** BATISSE room IDs and portal edges are joined to a district grid graph using an explicit exterior portal. District edges are generated between clear, bounded nodes on the walkable plaza, with cost-based A* routing and obstacle/elevation checks.
- **Home exit:** validated metre geometry gains a visible 1.5 m exterior doorway in a suitable ground-floor exterior wall. That opening is cut from the rendered wall and home collider segments; it connects to the outdoor graph at the doorway's exterior face. If no suitable wall exists, home-to-district routes remain unreachable.
- **Venue entrances:** all four generated pavilions use split front-wall geometry and matching collision gaps. The graph contains separate outdoor approach, doorway-threshold and interior nodes; an entrance is reachable only when its edges and district path validate.
- **Physical movement and collisions:** NPCs walk all room, exterior and district waypoints. Movement uses home walls, district obstacles, venue walls and furniture box/sphere collision approximations. Room ownership changes after crossing the portal exit waypoint. Blocked/unreachable routes do not snap to their destination.
- **N36.2 crowd/furniture handling:** NPC spawns are separated within their room; moving NPCs use deterministic local sidesteps and retry crowd-blocked steps. Furniture colliders carry stable source IDs, and obstructed waypoint segments use a small visibility graph around movable furniture. Equivalent collider updates do not invalidate paths. District A* includes its validated start snap node so routes do not skip across pavilion walls.
- **Destinations and state:** the World overview offers a session-local venue destination selector. Existing hourly room schedules remain the default; destination choices and per-frame positions are not persisted. Door/topology/collider changes trigger a new route plan. Dialogue and per-user conversation/presence persistence remain on the existing backend path.
- **Known limitations:** NPC avoidance is local sidestepping, not predictive crowd simulation; if a furniture detour cannot be validated, the NPC remains safely blocked until collider topology changes. The synthetic exterior doorway is always geometrically open (saved room door state controls whether NPCs may use it); district movement is ground-plane only; venue destinations and manual overrides are not persisted. This is deterministic scheduled navigation, not full autonomy.

N36.2 verification in this checkout: `npm run typecheck` passed; `npm test` passed (24 files, 117 tests); `npm run build` passed with the existing large-chunk warning; focused Chrome Playwright `tests/e2e/npc-navigation.spec.ts --workers=1 --retries=0` passed (1 test, 2.8 minutes), observing home exit, WYA entry, physical return and closed-door blocking. Deterministic unit tests also walked to and back from all four venues, routed around a furniture obstacle, and checked three-NPC spawn spacing and head-on passing. `timeout 40s env PYTHONPATH=backend python3 -m pytest -q` did not complete or produce test output before the timeout; a prior faulthandler trace located the stalled request in the installed Starlette/httpx2 `TestClient` bridge. This is not a backend pass. The full Playwright suite was not run.

### Procedural city, ambient life and cruiser HUD

- **City (`frontend/src/lib/city.ts`):** a deterministic city surrounds the district, built outside its bounds. `planCity(limit, seed)` is pure data (roads, blocks, building lots, park, landmark, lamps, trees, crossings, ambient loops); `createCity` renders it with one merged building mesh plus instanced roads, sidewalks, markings, lamps, trees and traffic signals. Buildings have capsule colliders. For a default home the city is about 229 buildings, about 240 draw calls and about 106k triangles (measured from the scene graph, not from a GPU).
- **Walking and driving range:** `PlayerOptions.worldLimit` replaces the fixed 45 m walk limit with the city extent. `stepVehicle` treats explicit `bounds` as the limit (default remains `WORLD_LIMIT`). VR locomotion and sandbox building keep the 45 m limit.
- **Ambient traffic:** 20 cars drive fixed two-way ring-road lanes with car-following headway and a yield to the player on foot. Each car has a capsule collider (mutated in place each frame), so the cruiser and the walking player collide with them. They are not simulated drivers; a car approaching from behind does not brake for a fast cruiser.
- **Ambient pedestrians (`ambientBehaviour.ts`):** 17 background walkers on sidewalk loops. A pure state machine makes them notice the player (head turn, slow down), greet (stop, face, wave, with a cooldown), hurry in rain and thin out after dark. They are not the persistent scheduled NPCs in `npcs.ts`, which still stay inside the district.
- **Traffic signals** cycle visually and do not control cars. **City buildings are not enterable.**
- **Cruiser HUD (`vehicleHud.ts`, `VehicleSpeedometer`):** km/h, gear (R/N/D), a gauge bar and a boost flag. `ThreeViewer` writes the signed speed to `vehicleSpeedRef`; the HUD reads it per animation frame and writes the DOM directly, so there are no per-frame React renders.
- **Verification in this checkout:** `tsc --noEmit` clean; `vitest run src` 27 files, 160 tests passing; `vite build` passed; backend `pytest` 240 passed, 8 skipped. **Not run:** the Playwright suite, any browser or GPU render, frame-rate measurement, WebXR, and the live WYA/TryOn/VELARIS services. Visual appearance, driving feel and the speedometer layout are untested.

Room door and window changes persist in `world_states`; geometry-derived portals still control walkable crossings.

## Persistence

SQLite (`arvr_integration.db`) is a coordination database only.

| Table | Purpose |
|---|---|
| `integration_metadata` | coordination metadata |
| `users` | ORVYNE user profiles and downstream references |
| `room_saves` | room assignments and saved room metadata |
| `outfit_saves` | complete looks and saved outfit metadata |
| `design_saves` | jewellery design metadata |
| `luna_state` | Luna companion state |
| `inventory_states` | per-user hotbar and storage |
| `world_states` | visited rooms, weather, hour, season, wind, doors and windows |
| `garment_representations` | cached WYA garment GLB metadata and fidelity |
| `avatar_profiles` | persistent avatar type and colours |
| `npc_states` | inhabitant presence and conversation counts |
| `activity_events` | private activity history |
| `design_collections`, `captures` | saved spaces and gallery captures |

Additive `world_states` columns are migrated in place without deleting local data. Tests that use temporary databases do not touch the local `arvr_integration.db`. Preserve ignored SQLite runtime data unless a deliberate reset is approved.

## Tests

### Commands

From `frontend`:

```bash
npm run typecheck
npm test
npm run build
PLAYWRIGHT_CHANNEL=chrome npx playwright test tests/e2e/interaction-systems.spec.ts
PLAYWRIGHT_CHANNEL=chrome npx playwright test tests/e2e/wardrobe-hangers.spec.ts
PLAYWRIGHT_CHANNEL=chrome npx playwright test tests/e2e/doors.spec.ts
PLAYWRIGHT_CHANNEL=chrome npx playwright test --workers=2
```

From `ar-vr`:

```bash
PYTHONPATH=backend python3 -m pytest -q
```

Playwright starts the Vite dev server from `frontend/playwright.config.ts`. Use `PLAYWRIGHT_CHANNEL=chrome` when bundled Chromium is unavailable, and `--workers=2` for the full suite. The repository CI workflow at `.github/workflows/ci.yml` runs backend tests, frontend typecheck/unit/build and full Playwright on push and pull requests, starting the gateway and BATISSE locally without claiming live WYA, TryOn or VELARIS services.

### Current integrated-world results

The final clean regression was run after the latest integration-hardening pass. The boundary sections below record earlier tree states and are not results for the current tree.

The current tree also includes gateway request correlation IDs, a strict database health probe, private asset cache headers, bounded WYA token expiry fallback, strict TryOn upload/static-path validation with a gateway retry path for rejected URLs, WebGL and context-loss fallbacks, season/wind/time-driven lighting and rain, a stable animated avatar, room-safe hourly NPCs with private conversation history, in-world inhabitant picking and disabled-NPC refusal, occlusion-aware picking with single-kind selection, floor-scoped portal holes, UI/pause-aware movement, shadow-map disposal, an initial bundle that no longer preloads `three`, the hardened N23 resource collection/crafting/progression loop, per-user persistent avatar clothing and jewellery, and explicit mock/live Luna chat with source-labelled transcript, bounded structured context and in-world free-text routing.

| Check | Result |
|---|---|
| Gateway pytest suite | 225 passed, 8 skipped, 5 warnings |
| WYA pytest suite | 68 passed |
| Standalone Luna pytest suite | 12 passed |
| TryOn backend pytest suite | 129 passed |
| BATISSE backend pytest suite | 48 passed, 1 skipped |
| BATISSE frontend typecheck/unit/build | passed; 8 unit tests |
| Frontend TypeScript check | passed |
| Frontend unit tests | 101 passed (20 files) |
| Frontend production build | passed; large `three` chunk warning remains, but the initial HTML no longer preloads it |
| Full Playwright suite | 118 tests, 113 passed, 5 skipped because WYA was unavailable; clean final run used `--workers=2 --retries=1` in `12.0m` |
| Targeted Playwright suites | world overview/NPC journey `1 passed`; doors `9 passed`; saved spaces `1 passed`; multi-user isolation `1 passed`; VELARIS malformed-response case `1 passed` in isolation |
| Targeted gateway regressions | world personalisation `5 passed`; full gateway suite `225 passed` |
| Gateway `/api/health` during verification | HTTP `200`; `status: degraded`, `gateway: ok`, `database: ok`, BATISSE `ok`, TryOn/WYA/VELARIS `unreachable` |
| CI workflow | `.github/workflows/ci.yml` added for backend, frontend and Playwright jobs |

### N14 Boundary Results

| Check | Result |
|---|---|
| Gateway pytest suite | 166 passed, 8 skipped, 3 warnings |
| Frontend TypeScript check | passed |
| Frontend unit tests | 35 passed |
| Frontend production build | passed; existing large-chunk warning remains |
| Full Playwright suite | 93 passed, 5 skipped because WYA was unavailable |
| Frontend probe | HTTP `200` |
| Gateway docs | HTTP `200` |
| Gateway `/api/health` | HTTP `200`; `degraded`, `gateway: ok`, BATISSE `ok`, WYA/TryOn/VELARIS `unreachable` |
| BATISSE `/api/health` | HTTP `200`, `status: ok`, `tesseract_available: false` |
| `outfit_saves` count before/after verification | `4` / `4` |

### N15 Boundary Results

| Check | Result |
|---|---|
| Gateway pytest suite | 166 passed, 8 skipped, 3 warnings |
| Frontend TypeScript check | passed |
| Frontend unit tests | 44 passed |
| Frontend production build | passed; existing large-chunk warning remains |
| Targeted VR Playwright suite | 3 passed |
| Full Playwright suite | 94 passed, 5 skipped because WYA was unavailable |
| Frontend probe | HTTP `200` |
| Gateway docs | HTTP `200` |
| Gateway `/api/health` | HTTP `200`; `degraded`, `gateway: ok`, WYA/TryOn/VELARIS `unreachable` |
| BATISSE `/api/health` | HTTP `200`, `status: ok`, `tesseract_available: false` |
| `outfit_saves` count before/after verification | `4` / `4` |

No headset was available: WebXR tests use browser stubs only and do not claim immersive rendering or real controller verification.

### N16 Boundary Results

| Check | Result |
|---|---|
| Gateway pytest suite | 166 passed, 8 skipped, 3 warnings |
| Frontend TypeScript check | passed |
| Frontend unit tests | 47 passed |
| Frontend production build | passed; existing large-chunk warning remains |
| Targeted responsive/VR Playwright suite | 17 passed |
| Targeted VELARIS mesh Playwright suite | 13 passed |
| Full Playwright suite | 94 passed, 5 skipped because WYA was unavailable |
| Frontend probe | HTTP `200` |
| Gateway docs | HTTP `200` |
| Gateway `/api/health` | HTTP `200`; `degraded`, `gateway: ok`, WYA/TryOn/VELARIS `unreachable` |
| BATISSE `/api/health` | HTTP `200`, `status: ok`, `tesseract_available: false` |
| `outfit_saves` count before/after verification | `4` / `4` |

No Chrome Performance trace or headset benchmark was captured: N16 improvements are structural, not quantified frame-time claims.

### N17 Boundary Results

| Check | Result |
|---|---|
| Gateway pytest suite | 166 passed, 8 skipped, 3 warnings |
| Frontend TypeScript check | passed |
| Frontend unit tests | 47 passed |
| Frontend production build | passed; existing large-chunk warning remains |
| Targeted session restore Playwright suite | 9 passed |
| Targeted Luna/WYA journey Playwright suites | 1 passed / 1 passed |
| Full Playwright suite | 98 passed, 5 skipped because WYA was unavailable |
| Frontend probe | HTTP `200` |
| Gateway docs | HTTP `200` |
| Gateway `/api/health` | HTTP `200`; `degraded`, `gateway: ok`, WYA/TryOn/VELARIS `unreachable` |
| BATISSE `/api/health` | HTTP `200`, `status: ok`, `tesseract_available: false` |
| `outfit_saves` count before/after verification | `4` / `4` |

Live WYA garment/hanger journeys remain skipped while WYA is unreachable; TryOn and VELARIS browser journeys use gateway stubs and do not claim live generation.

Optional live contract probes remain skipped unless `ORVYNE_LIVE_SMOKE=1` is set and the downstream services are reachable.
 Credential-dependent probes also require the `ORVYNE_LIVE_WYA_EMAIL`, `ORVYNE_LIVE_WYA_PASSWORD`, `ORVYNE_LIVE_TRYON_USER_ID`, `ORVYNE_LIVE_TRYON_GARMENT_URL`, `ORVYNE_LIVE_VELARIS_PROMPT`, `ORVYNE_LIVE_GATEWAY_EMAIL` and `ORVYNE_LIVE_GATEWAY_PASSWORD` values. Mocked adapter tests run by default and are never reported as live verification.

### N18 Boundary Results

| Check | Result |
|---|---|
| Gateway pytest suite | 166 passed, 8 skipped, 3 warnings |
| Frontend TypeScript check | passed |
| Frontend unit tests | 52 passed |
| Frontend production build | passed; existing large-chunk warning remains |
| Targeted sandbox-building Playwright suite | 5 passed |
| Targeted world-controls Playwright suite | 14 passed |
| Full Playwright suite | 103 passed, 5 skipped because WYA was unavailable |

N18 adds snapped translucent placement previews, room/wall/door/furniture validation, hotbar build mode, object move/duplicate/remove, one-level undo and save-first rollback. It does not claim material/colour/dimension variants, saved room layouts, arbitrary pitch-ray placement or a measured frame-time improvement.

### N19 Boundary Results

| Check | Result |
|---|---|
| Gateway pytest suite | 167 passed, 8 skipped, 3 warnings |
| Frontend TypeScript check | passed |
| Frontend unit tests | 58 passed |
| Frontend production build | passed; existing large-chunk warning remains |
| Targeted inventory Playwright suite | 2 passed |
| Targeted world-controls Playwright suite | 14 passed |
| Full Playwright suite | 105 passed, 5 skipped because WYA was unavailable |

N19 adds typed stack inventories, a per-user persisted 24-slot storage area, category/search filtering, quantity badges, drag-and-drop transfers and authenticated `GET`/`PUT /api/inventory/state`. It does not claim live WYA/TryOn/VELARIS asset imports, containers/sorting/weight rules, transactional saves across reloads or a headset inventory benchmark. The first full Playwright run had a VELARIS loading-toast timing flake; the case passed in isolation and in the final clean run.

### N20 Boundary Results

| Check | Result |
|---|---|
| Gateway pytest suite | 168 passed, 8 skipped, 3 warnings |
| Frontend TypeScript check | passed |
| Frontend unit tests | 69 passed (12 files) |
| Frontend production build | passed; existing large-chunk warning remains |
| Targeted world-exploration Playwright suite | 1 passed |
| Full Playwright suite | 106 passed, 5 skipped because WYA was unavailable |
| Gateway OpenAPI route probe | `/api/world/state` and `/api/inventory/state` present after restart on port 8001 |

N20 adds per-user visited-room and weather persistence, a validated room-function catalog and assignment workflow, an `O` world overview with exploration progress and next-room guidance, simulated room activities and minimap fog. It does not claim persistent simulated time, wind, seasons, outdoor locations, NPC routines, regeneration of existing furniture from metadata, multiplayer or a headset benchmark. The five live WYA hanger cases remain skipped because WYA is unreachable.

### N21 Boundary Results

| Check | Result |
|---|---|
| Gateway pytest suite | 169 passed, 8 skipped, 3 warnings |
| Frontend TypeScript check | passed |
| Frontend unit tests | 72 passed (13 files) |
| Frontend production build | passed; existing large-chunk warning remains |
| Targeted creation-collections Playwright suite | 1 passed |
| Full Playwright suite | 107 passed, 5 skipped because WYA was unavailable |
| Gateway OpenAPI route probe | `/api/collections` present after restart on port 8001 |

N21 adds authenticated per-user design collections with validated snapshots of furniture, inventory, room assignments, discovery and weather. Restore is atomic and confirmation-gated; generated furniture is preserved. It does not claim floor-plan snapshots, thumbnails, version history, sharing, import/export, avatar identity, photography, galleries, outdoor locations, NPC routines, multiplayer or a headset benchmark.

### N23 Boundary Results

| Check | Result |
|---|---|
| Gateway pytest suite | 187 passed, 8 skipped, 3 warnings |
| Frontend TypeScript check | passed |
| Frontend unit tests | 89 passed (18 files) |
| Frontend production build | passed; existing large-chunk warning remains |
| Targeted crafting Playwright suite | 2 passed |
| Targeted inventory Playwright suite | 2 passed |
| Targeted sandbox-building Playwright suite | 5 passed |
| Targeted focus-trap and Luna persistence cases | 1 passed / 1 passed |
| Full Playwright suite | 115 tests, 110 passed, 5 skipped because WYA was unavailable |
| Gateway OpenAPI route probe | `/api/crafting/state`, `/api/crafting/nodes/sync`, `/api/crafting/stations/sync`, `/api/crafting/collect`, `/api/crafting/craft`, `/api/crafting/craft/cancel` and `/api/crafting/craft/complete` present after restarting on port 8001 |

N23 adds persisted per-user resource nodes, crafting stations, timed jobs, recipes, progression, server-authoritative collection and crafting validation, HUD prompts, procedural node visuals and gathered/crafted typed inventory entries. The gateway preserves unknown inventory entries such as `wya-garment` when publishing crafting state. It does not claim live WYA/TryOn/VELARIS asset imports, recipe discovery, trading, multiplayer/shared-world crafting, a headset benchmark or a measured frame-time improvement. The five live WYA hanger cases remain skipped because WYA is unreachable.

### N24 Boundary Results

| Check | Result |
|---|---|
| Gateway pytest suite | 191 passed, 8 skipped, 3 warnings |
| Frontend TypeScript check | passed |
| Frontend unit tests | 92 passed (19 files) |
| Frontend production build | passed; existing large-chunk warning remains |
| Targeted avatar outfit backend suite | 4 passed |
| Targeted avatar outfit Playwright suite | 1 passed |
| Full Playwright suite | 116 tests, 111 passed, 5 skipped because WYA was unavailable |
| Gateway route probe | `/api/identity/outfit` and `/api/identity/outfit/{slot}` present after restarting on port 8001 |

N24 adds authenticated per-user equipped clothing and jewellery slots with safe asset references, Wardrobe and VELARIS wear/remove actions, persistent avatar rendering, complete-look outfit metadata and look-restore re-equipping. Raw GLB data URIs and script URLs are rejected. It does not claim physically accurate fitting, anatomy-attached VELARIS GLBs, live WYA/TryOn/VELARIS generation, a headset benchmark or a measured frame-time improvement.

### N25 Boundary Results

| Check | Result |
|---|---|
| Gateway pytest suite | 199 passed, 8 skipped, 3 warnings |
| Frontend TypeScript check | passed |
| Frontend unit tests | 95 passed (20 files) |
| Frontend production build | passed; existing large-chunk warning remains |
| Targeted Luna chat backend suite | 8 passed |
| Targeted Luna chat Playwright suite | 2 passed |
| Targeted Luna controller race regressions | 4 passed |
| Full Playwright suite | 118 tests, 113 passed, 5 skipped because WYA was unavailable |
| Gateway route probe | `/api/luna/capabilities` present and `/api/luna/chat` summary updated after restarting on port 8001 |

N25 adds `LUNA_CHAT_MODE=mock|live`, `LUNA_LIVE_PROVIDER=wya`, `LUNA_MOCK_FIXTURE_PATH` and `LUNA_CHAT_TIMEOUT_SECONDS`; an authenticated capability endpoint; explicit `mode`, `source`, `intent`, `fixture_id` and `warnings` on chat replies; deterministic fixtures; message-based intent classification; a labelled `/luna` transcript with structured data; and in-world free-text routing to the configured provider. Live mode preserves real WYA errors and never falls back to fixtures. It does not claim an LLM, conversation history, standalone OpenRouter/Luna-stylist wiring, live generation while WYA is unreachable, a headset benchmark or a measured frame-time improvement.

### N26 Boundary Results

| Check | Result |
|---|---|
| Gateway pytest suite | 202 passed, 8 skipped, 3 warnings |
| Frontend TypeScript check | passed |
| Frontend unit tests | 95 passed (20 files) |
| Frontend production build | passed; existing large-chunk warning remains |
| Targeted crafting backend suite | 10 passed |
| Targeted crafting Playwright suite | 2 passed |
| Full Playwright suite | 118 tests, 113 passed, 5 skipped because WYA was unavailable |

N26 makes gathering and crafting await a position flush before distance validation, carries the exact synced `station_id` into each job and workspace, scopes workspace jobs and history to the active station, preserves completed/cancelled jobs in `Crafting history`, returns a single node from collection replays, and refuses partial refunds or partial crafted-output writes by simulating the full inventory mutation before committing. It does not gate the sandbox catalog by provenance, prune stale additive station rows after furniture deletion, claim a headset benchmark or a measured frame-time improvement, or claim live WYA/TryOn/VELARIS generation while those services are unreachable.

## N27 — Security hardening and regression stability

| Check | Result |
|---|---|
| Gateway pytest suite | 210 passed, 8 skipped, 5 warnings |
| WYA pytest suite | 58 passed |
| Standalone Luna server pytest suite | 3 passed, 1 warning |
| Frontend TypeScript check | passed |
| Frontend unit tests | 96 passed (20 files) |
| Frontend production build | passed; existing large-chunk warning remains |
| Targeted Creations, Luna, crafting and isolation Playwright regressions | passed |
| Full Playwright suite | 118 tests, 113 passed, 5 skipped because WYA was unavailable |

N27 removes the public JWT secret default, enforces high-entropy secrets outside development, strips sensitive validation error bodies, adds IP-based auth rate limiting with trusted-proxy handling, keeps the Luna HUD available during Luna chat but not over the Creations dialog, and prevents `Collect` from appearing before the server job is ready by reporting whole-second countdowns. WYA response payloads are public-field only, style DNA is owner-scoped, Luna context is sanitized and client history is ignored, and the Vite config no longer bundles `GEMINI_API_KEY`. The standalone Luna server requires a WYA token and fetches wardrobe items server-side. Gateway limits are not account-based or distributed; live WYA/TryOn/VELARIS, OpenRouter, WYA frontend build, headset testing and frame-time benchmarks remain unverified.

## Architecture

```text
Browser (React + Vite :5173)
        ↓ authenticated fetch
Gateway (FastAPI :8001)
   ├── /api/batisse/*      → BATISSE :9001
   ├── /api/wardrobe/*     → WYA :9002
   ├── /api/tryon/*        → TryOn :9003
   ├── /api/jewellery/*    → VELARIS :9004
   ├── /api/velaris/mesh   → gateway parametric GLB builder
   ├── /api/luna/chat      → configured WYA Luna router or deterministic fixtures
   ├── /api/luna/capabilities → configured chat mode and provider
    ├── /api/navigation/*   → coordination DB
    ├── /api/furniture/*    → coordination DB
    ├── /api/crafting/*     → coordination DB
    ├── /api/identity/outfit* → authenticated outfit metadata
    ├── /api/integrate/*    → coordination DB
    └── /api/health         → downstream readiness
```

## Security and integration verification

- Gateway auth now checks real active accounts, issuer/audience/token-version claims and revokes tokens on `POST /api/auth/logout`. Standalone Luna requires authentication on every reply path and fetches wardrobe items from the server.
- Gateway responses carry conservative security headers/CSP and API requests are bounded by `MAX_REQUEST_BYTES`; forwarded client IPs are trusted only from configured proxy peers. WYA, TryOn and standalone Luna also send their own security headers.
- WYA loads `.env` before importing database/rate-limiter/router modules, and its Luna router preserves bounded structured context while dropping nested sensitive keys.
- TryOn upload validation checks content type, magic bytes, dimensions and pixel limits before writing files; static file serving is restricted to known directories and TryOn keeps a strict local static-path contract. The gateway accepts bounded image data URLs and legacy local static paths, and imports same-origin/data/allowed remote images through TryOn's own upload endpoint only after a downstream `400`, then retries once.
- The coordination DB preserves duplicate rows for manual review instead of deleting data, adds a unique crafting completion index and returns idempotent replay payloads on concurrent collect/start/complete.
- `scripts/dev_services.py` validates service commands and ports, checks WYA's actual `/health` endpoint, and injects stable 0600 development secrets and a local WYA `DB_PATH` when placeholder values are present. These are development conveniences, not production secret sources.

Fresh local checks: gateway `225 passed, 8 skipped, 5 warnings`; WYA `68 passed`; standalone Luna `12 passed`; TryOn `129 passed`; BATISSE backend `48 passed, 1 skipped` and frontend `8 passed`; frontend typecheck passed; Vitest `101 passed`; build passed with the existing large-`three` chunk warning while the initial HTML no longer preloads it; full Chrome Playwright `118 tests`, `113 passed, 5 skipped` in `12.0m` with `--workers=2 --retries=1`. VELARIS smoke tests passed `4 passed` and a managed VELARIS start became healthy with all four `ml_status` values `deferred` before the service was stopped again.

## Troubleshooting

### Backend tests fail with `No module named 'app'`

Run the suite from `ar-vr` with `PYTHONPATH=backend`, or from the repository root with `PYTHONPATH=ar-vr/backend`.

### `/api/health` reports `degraded`

This is expected when WYA, TryOn or VELARIS is not running. BATISSE availability is reported separately. The gateway route still answers `200` with an explicit body; do not interpret that as all downstream services being healthy.

### WARDROBE Playwright tests are skipped

`wardrobe-hangers.spec.ts` skips its live-WYA cases when WYA is not reachable. Station workflow coverage in `interaction-systems.spec.ts` uses gateway stubs and remains meaningful for frontend state and error handling.

### Full Playwright run is unstable or slow

Use `PLAYWRIGHT_CHANNEL=chrome npx playwright test --workers=2 --retries=1` from `ar-vr/frontend`. The default worker count is too high for this environment; a serial no-retry run can still hit a single VELARIS navigation timeout that passes in isolation. If `npx` resolves a different global installation, use `PLAYWRIGHT_CHANNEL=chrome ./node_modules/.bin/playwright test --workers=2 --retries=1` from the same directory.

### Build warns about large chunks

This is an existing Vite performance warning, not a type or build failure.

## Next Steps

1. Keep backend, WYA, standalone Luna, frontend typecheck/unit/build and the full Chrome Playwright suite green as implementation continues.
2. Run the optional live smoke tests with `ORVYNE_LIVE_SMOKE=1` when WYA, TryOn and VELARIS are available.
3. Review production secret sources, reverse-proxy trust and CORS before any deployment claim.
4. Reduce frontend bundle size and improve generated-station visualisation.
5. Evaluate WebXR headset testing, optional PostgreSQL deployment and additional Luna/boutique stations.
