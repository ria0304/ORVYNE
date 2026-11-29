# ar-vr — Integration Layer

**ORVYNE** — Personal Virtual Home & Lifestyle Universe

This directory holds the gateway and unified frontend that connect BATISSE, WYA, TryOn, VELARIS and Luna Stylist into one virtual home. The original projects stay independent; this layer coordinates them behind one ORVYNE account without merging their databases or business logic.

> **Current status.** The gateway, authenticated coordination database, React/TypeScript frontend, BATISSE-backed 3D home, walkable doors, complete save/restore/delete looks and all three N.6 station workspaces are implemented. N7 added adapter contract checks, furniture removal, Luna zone/battery reporting, dialog focus trapping and complete-look deletion. N8 hardened furniture failure rollback, keyboard isolation, Luna/downstream feedback and small-screen HUD behavior. N9 added auth/health and request validation hardening plus API error-path tests. N10 final verification results are recorded below. N11 added a managed local workflow with validation, status, port-conflict detection and safe shutdown. N12 added deterministic downstream contract coverage, honest malformed-response rejection and credential-gated live probes. N13 added in-viewer look controls/reticle, smooth perspective transitions, ordinary-furniture prompts and visible VELARIS mesh loading/failure feedback. N14 added natural Luna command phrasing, re-entry and speech lifecycle guards, honest persisted battery/zone handling, corrected follow/reaction animation and accessible companion HUD semantics. N15 added normalized XR locomotion, world-limit clamping, session status/error/retry feedback and general spatial picking for wardrobes, furniture and jewellery. N16 reduced per-frame allocations, made the viewer height responsive, completed XR controller teardown and stopped mesh URL changes from rebuilding the whole 3D scene. N17 added honest auth-restore retry/error handling and browser journeys for session restoration, Luna persistence and WYA failure/retry with HUD blocking. Live WYA, TryOn and VELARIS generation still requires those services to be reachable; gateway-stubbed tests only prove ORVYNE routing, state and error handling.
 See the root [`README.md`](../README.md) for the full endpoint table, architecture overview and execution checkpoint.

## Purpose

- **API gateway:** one authenticated API in front of BATISSE, WYA, TryOn and VELARIS; Luna chat uses WYA's Luna router.
- **Shared frontend:** one React app for floor-plan upload, 3D home, wardrobe, fitting room, jewellery display and Luna HUD.
- **Coordination DB:** SQLite tables for users, downstream links, navigation, furniture, room assignments, complete looks and Luna state.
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
- Per-user room functions, discovered-room tracking, weather persistence and the `O` world overview.
- Named personal-space snapshots with atomic, confirmed restore from the `P` creations panel.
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

`start` manages gateway, BATISSE and frontend. `start --all` also manages WYA, TryOn and VELARIS. The script never kills processes it did not start; use `status` to identify external services already occupying ports.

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
| WYA | wardrobe, browse, recommendations, score, fabric scan |
| TryOn | preview generation and status |
| VELARIS | design generation, trends and GLB mesh generation |
| Luna | chat, state, follow and expression routes |

Some legacy room/door/window routes return `501 Not Implemented`. The working N.4 path uses geometry-derived portals and gateway persistence instead.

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

Complete-look tests use temporary databases and do not touch the local `arvr_integration.db`. Preserve ignored SQLite runtime data unless a deliberate reset is approved.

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

Playwright starts the Vite dev server from `frontend/playwright.config.ts`. Use `PLAYWRIGHT_CHANNEL=chrome` when bundled Chromium is unavailable, and `--workers=2` for the full suite.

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
   ├── /api/luna/chat      → WYA Luna router
   ├── /api/navigation/*   → coordination DB
   ├── /api/furniture/*    → coordination DB
   ├── /api/integrate/*    → coordination DB
   └── /api/health         → downstream readiness
```

## Troubleshooting

### Backend tests fail with `No module named 'app'`

Run the suite from `ar-vr` with `PYTHONPATH=backend`, or from the repository root with `PYTHONPATH=ar-vr/backend`.

### `/api/health` reports `degraded`

This is expected when WYA, TryOn or VELARIS is not running. BATISSE availability is reported separately. The gateway route still answers `200` with an explicit body; do not interpret that as all downstream services being healthy.

### WARDROBE Playwright tests are skipped

`wardrobe-hangers.spec.ts` skips its live-WYA cases when WYA is not reachable. Station workflow coverage in `interaction-systems.spec.ts` uses gateway stubs and remains meaningful for frontend state and error handling.

### Full Playwright run is unstable or slow

Use `PLAYWRIGHT_CHANNEL=chrome npx playwright test --workers=2`. The default worker count is too high for this environment.

### Build warns about large chunks

This is an existing Vite performance warning, not a type or build failure.

## Next Steps

1. Run the optional live smoke tests with `ORVYNE_LIVE_SMOKE=1` when WYA, TryOn and VELARIS are available.
2. Add repeatable local orchestration for all services.
3. Reduce frontend bundle size and improve generated-station visualisation.
4. Evaluate WebXR headset testing, optional PostgreSQL deployment and additional Luna/boutique stations.
