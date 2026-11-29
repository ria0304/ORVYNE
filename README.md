<div align="center">

# ORVYNE — Your Personal Virtual World

**Upload your floor plan. Walk through your home. Open your wardrobe. Try it on. Design the jewellery.**

[![GitHub](https://img.shields.io/badge/GitHub-ORVYNE-black?style=flat-square&logo=github)](https://github.com/ria0304/ORVYNE)
<img src="https://img.shields.io/badge/React-TypeScript-blue?style=flat-square&logo=react" />
<img src="https://img.shields.io/badge/FastAPI-Python-green?style=flat-square&logo=fastapi" />
<img src="https://img.shields.io/badge/3D-Three.js%20%2B%20GLB-orange?style=flat-square&logo=three.js" />
<img src="https://img.shields.io/badge/Integration-ar--vr%20Gateway-purple?style=flat-square" />
<img src="https://img.shields.io/badge/Storage-SQLite-blue?style=flat-square&logo=sqlite" />

</div>

ORVYNE is a personalised virtual-world platform: a digital version of your own home that holds a wardrobe, a fitting room, a jewellery boutique and an AI stylist. Five independent projects do the work; `ar-vr/` is the gateway and frontend that connect them.

> **Current state.** N.4 walkable doors, N.5 complete-look workflows, N.6.1–N.6.4 station workspaces, N7 integration/readiness, N8 product hardening, N9 reliability/testing, N10 final regression, N11 reproducible multi-service development and N12 downstream integration validation are complete. Wardrobe, fitting-room and jewellery-display furniture expose contextual `E` stations with dedicated WYA, TryOn and VELARIS workspaces; complete looks can be saved, listed, restored and deleted per signed-in user. Furniture can be removed back to inventory, failed placements roll back, Luna reports the current home zone and battery with honest busy/error feedback, modal panels trap keyboard focus, and health checks distinguish gateway health from downstream readiness. N11 adds a managed local workflow with environment validation, service status, port-conflict detection and shutdown that only stops processes it started. N12 adds deterministic downstream contract tests, honest malformed-response rejection and optional credential-gated live probes. Verification results are recorded in [Tests](#tests) and the [Execution checkpoint](#execution-checkpoint). WYA, TryOn, VELARIS and Luna are integrated through authenticated gateway routes, but live generation still depends on those downstream services being reachable.

---

## Contents

- [The vision](#the-vision)
- [Architecture](#architecture)
- [What works now](#what-works-now)
- [Project structure](#project-structure)
- [Quick start](#quick-start)
- [Gateway API overview](#gateway-api-overview)
- [Persistence model](#persistence-model)
- [Tests](#tests)
- [Execution checkpoint](#execution-checkpoint)
- [Repository hygiene](#repository-hygiene)
- [Known limitations](#known-limitations)
- [Roadmap](#roadmap)
- [License](#license)

---

## The vision

1. Create a virtual home by uploading a real floor plan.
2. Walk through rooms with keyboard and mouse.
3. Open a 3D wardrobe backed by the user's WYA account.
4. Try on garments using image-based TryOn previews.
5. Design or display jewellery through VELARIS-backed routes and gateway-generated GLB meshes.
6. Get styling help from Luna, backed by WYA's Luna chat.

The original projects keep their own databases, APIs and business logic. ORVYNE does not merge them; the `ar-vr` gateway coordinates them behind one ORVYNE account.

---

## Architecture

```mermaid
flowchart LR
    A["Browser<br/>ar-vr/frontend"] --> B["Gateway<br/>ar-vr/backend :8001"]
    B --> C["BATISSE<br/>floor plan to geometry"]
    B --> D["WYA<br/>wardrobe and outfits"]
    B --> E["TryOn<br/>image-based previews"]
    B --> F["VELARIS<br/>jewellery design"]
    B --> G["WYA Luna router<br/>chat and styling"]
    B --> H["Coordination DB<br/>arvr_integration.db"]
```

- **Frontend:** React 19, React Router, Three.js, Vite.
- **Gateway:** FastAPI, httpx adapters, JWT auth, SQLAlchemy coordination database.
- **3D home:** BATISSE validated geometry is converted into walls, colliders, room polygons, walkable openings and an in-world furniture layer.
- **Downstream projects:** independent FastAPI/React applications with their own storage.

---

## What works now

### Unified authentication
- `POST /api/auth/register` creates the only ORVYNE account and links WYA/TryOn where possible.
- `POST /api/auth/login` signs in and refreshes missing downstream links.
- `GET /api/auth/me` reports user identity and link status.
- `POST /api/auth/logout` drops stored downstream sessions.
- The frontend stores the ORVYNE token and restores the session on reload.
- `401` responses sign the user out.

### BATISSE 3D home and walkable navigation
- Floor plan upload, scale confirmation and validated geometry generation.
- Room polygons and walls come from BATISSE; `needs_review` geometry is not silently trusted.
- Wall collision blocks movement; walkable openings connect rooms with a short cooldown.
- Room is derived from restored XYZ coordinates, not blindly copied from stale saved metadata.
- A corrected room is saved immediately when the persisted room disagrees with the coordinates.
- Minimap, F3 coordinates, first/third-person camera and walk mode are available.

### Persistent state
- Player position, rotation and current room: `/api/navigation/state`.
- Furniture placements: `/api/furniture/save`, `/api/furniture/restore` and `/api/furniture/delete`.
- Room functions: `/api/integrate/room-assignments`, assign and delete routes.
- Complete look lifecycle: `POST /api/integrate/save-look`, `GET /api/integrate/looks` and `DELETE /api/integrate/looks/{look_id}`.
- Luna state: get/set/follow/expression routes plus reported home zone and battery.
- All state is scoped to the signed-in ORVYNE user.

### WYA 3D wardrobe
- The user's WYA garments are loaded through the gateway.
- Garments hang on hangers or sit on shelves in a generated wardrobe unit.
- The wardrobe room can be chosen explicitly with “Use the selected room as my wardrobe room”.
- Selecting a garment shows garment details, WYA fabric classification and TryOn results.
- The wardrobe survives reload and follows the saved room assignment.

### TryOn
- Wardrobe garment images can be sent to the gateway's TryOn route.
- Results are image-based previews, shown in the wardrobe panel.
- The gateway maps downstream failures to honest HTTP errors instead of fake success.

### VELARIS jewellery
- Design generation and trends are proxied through `/api/jewellery/*`.
- `/api/velaris/mesh` generates a parametric GLB for ring, necklace, pendant, earrings or bracelet.
- Generated jewellery can be displayed in the 3D home.

### Integrated stations
- `wardrobe`, `fitting-room` and `display case` furniture expose a contextual `E` prompt within a 3 m interaction range.
- The prompt is hidden while an inventory, dialog or pause panel blocks movement and when walk mode is exited.
- Wardrobe stations open a dedicated workspace that browses WYA garments, shows loading/empty/error states, retries failed requests and preserves the selected garment after close/reopen.
- Fitting-room stations open a dedicated workspace that requires an explicit garment with a photo, generates image-based TryOn previews, reports expired URLs honestly and preserves the selection after close/reopen.
- Display-case stations open a dedicated VELARIS workspace with trends, design generation, mesh generation and 3D viewer display; malformed or missing mesh responses are reported honestly.
- While a station workspace is open, world movement and interaction prompts stay blocked; non-station furniture keeps its existing selection/rotation behaviour.

### Complete look save and restore
- The signed-in user can save a garment alone or combine it with a WYA fabric classification, a TryOn preview and VELARIS design parameters.
- Looks are stored as versioned envelopes through the authenticated gateway; user identity comes from the ORVYNE JWT, not from a query string or request body.
- Saved looks are listed per user with `look_id`, `name`, `garment_type`, `items`, `rating`, `created_at` and `version`.
- Restoring a look reselects the garment, reapplies scan/preview metadata and regenerates the jewellery mesh from saved design parameters.
- A user can delete one of their saved looks without affecting another user's look.
- Raw `data:model/…` GLB payloads are rejected; restored meshes are regenerated through `/api/velaris/mesh` and failures are reported honestly.

### Luna companion
- Luna appears as an in-world companion with expression, following, battery and command state.
- Chat is proxied through `/api/luna/chat` to WYA's Luna router.
- The frontend includes HUD controls and command handling.
- Luna reports the current home zone and battery through persisted state; no pathfinding is claimed.

---

## Project structure

```text
ORVYNE/
├── ar-vr/                  # gateway + unified frontend
│   ├── backend/app/        # FastAPI app, auth, adapters, coordination DB
│   ├── frontend/
│   │   ├── src/            # React app, Three.js scene, portal/spatial logic, unit tests
│   │   └── tests/e2e/      # Playwright browser tests and fixtures
│   └── tests/              # gateway pytest suite
├── batisse/                # floor plan to validated 3D geometry
├── WYA-Whats-Your-Aesthetic-main/   # wardrobe intelligence
├── TryOn-main/             # image-based virtual fitting room
├── Velaris-From-Inspiration-to-Jewellery-Design-main/   # jewellery studio
└── luna-stylist-main/      # standalone Luna Stylist project
```

Key implementation files:
- `ar-vr/frontend/src/lib/portal.ts` — room polygons, portals, crossing detection.
- `ar-vr/frontend/src/lib/scene.ts` — converts BATISSE geometry into scene data.
- `ar-vr/frontend/src/pages/BatissePage.tsx` — home, walk mode, persistence, station routing and generation calls.
- `ar-vr/frontend/src/components/ThreeViewer.tsx` — renderer, runtime crossing detection and GLB mesh display.
- `ar-vr/frontend/src/components/StationWorkspace.tsx` — shared station shell.
- `ar-vr/frontend/src/components/WardrobeWorkspace.tsx` — WYA wardrobe station workspace.
- `ar-vr/frontend/src/components/TryOnWorkspace.tsx` — TryOn fitting-room station workspace.
- `ar-vr/frontend/src/components/VelarisWorkspace.tsx` — VELARIS display-case station workspace.
- `ar-vr/backend/app/main.py` — gateway routes.
- `ar-vr/backend/app/auth.py` — unified account and downstream linking.

---

## Quick start

Each project remains its own service. The managed workflow starts the gateway, BATISSE and frontend by default; WYA, TryOn and VELARIS are optional and can be added explicitly.

From a clean terminal in `ar-vr/`:

```bash
python3 scripts/dev_services.py validate
python3 scripts/dev_services.py start
python3 scripts/dev_services.py status
python3 scripts/dev_services.py stop
```

`start --all` also starts the optional downstream services. `start --services gateway,batisse` starts an explicit subset, and `status --services wya,tryon,velaris` filters the readiness report. Every command prints JSON. Port conflicts are reported without killing or replacing existing processes. Shutdown uses the PID records in `ar-vr/.dev-runtime/pids.json`, verifies a process token and creation time, and stops only processes this script started. Existing gateway/BATISSE/Vite processes are left untouched.

Manual startup commands remain available below for troubleshooting.

### Port map

| Service | Backend | Frontend |
|---|---:|---:|
| `ar-vr` gateway | 8001 | 5173 |
| BATISSE | 9001 | optional |
| WYA | 9002 | optional |
| TryOn | 9003 | optional |
| VELARIS | 9004 | optional |
| Luna standalone | 8002 | optional |

These backend ports match both `ar-vr/backend/app/config.py` defaults and the current `env.example`. Copy that file to `.env` and adjust only for non-local deployments.

### Gateway configuration

```bash
cd ar-vr/backend
cp env.example .env
```

Set these values for the port map above:

```env
BATISSE_BASE_URL=http://127.0.0.1:9001
WYA_BASE_URL=http://127.0.0.1:9002
TRYON_BASE_URL=http://127.0.0.1:9003
VELARIS_BASE_URL=http://127.0.0.1:9004
INTEGRATION_JWT_SECRET=replace-with-a-real-secret
DATABASE_URL=sqlite:///./arvr_integration.db
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

Start the gateway from `ar-vr/backend`:

```bash
uvicorn app.main:app --reload --port 8001
```

API docs: <http://127.0.0.1:8001/docs>

Start the unified frontend from `ar-vr/frontend`:

```bash
npm install
npm run dev -- --host 127.0.0.1
```

Open <http://127.0.0.1:5173>. The Vite dev server uses port 5173 with `strictPort`.

### Local readiness checklist

1. Start BATISSE on `9001` and any of WYA `9002`, TryOn `9003` and VELARIS `9004` that are needed for the journey being tested.
2. Start the gateway from `ar-vr/backend` and the frontend from `ar-vr/frontend`.
3. Probe `GET http://127.0.0.1:8001/api/health`. The HTTP status is `200`; `integration.gateway` should be `ok`. `degraded` means one or more downstream services are unavailable, not that the gateway failed.
4. Run `PYTHONPATH=backend python3 -m pytest -q` from `ar-vr/`.
5. Run `npm run typecheck && npm test && npm run build` from `ar-vr/frontend/`.
6. Run targeted Playwright suites while developing; run the full suite with `PLAYWRIGHT_CHANNEL=chrome npx playwright test --workers=2` before calling the tree ready.
7. Keep the local SQLite databases. Automated contract tests use temporary databases; no test should reset `ar-vr/backend/arvr_integration.db`.

### Downstream services

Follow each project's own README for dependencies and data setup. Typical local backend ports:

```bash
# from batisse/backend
uvicorn app.main:app --reload --port 9001

# from WYA-Whats-Your-Aesthetic-main
uvicorn main:app --reload --port 9002

# from TryOn-main/backend
uvicorn main:app --reload --port 9003

# from Velaris-From-Inspiration-to-Jewellery-Design-main
uvicorn main:app --reload --port 9004

# optional standalone Luna
cd luna-stylist-main/server
uvicorn main:app --reload --port 8002
```

The gateway's Luna chat route uses WYA's Luna router; the separate Luna server is not required for that route.

---

## Gateway API overview

| Area | Endpoints |
|---|---|
| Meta | `GET /api/health` with gateway and downstream readiness |
| Auth | `/api/auth/register`, `/login`, `/me`, `/logout` |
| BATISSE | upload, geometry, scale, GLB export |
| Navigation | `GET`/`PUT /api/navigation/state`; legacy user-id routes remain for compatibility |
| Furniture | `POST /api/furniture/save`, `GET /api/furniture/restore`, `POST /api/furniture/delete` |
| Integration | assign/get/delete room function, `POST /api/integrate/save-look`, `GET /api/integrate/looks`, `DELETE /api/integrate/looks/{look_id}` |
| WYA | `GET /api/wardrobe`, `POST /api/wardrobe/browse`, recommendations, score, fabric scan |
| TryOn | `POST /api/tryon/generate`, `GET /api/tryon/status` |
| VELARIS | `POST /api/jewellery/generate-design`, `GET /api/jewellery/designs`, `POST /api/velaris/mesh` |
| Luna | `POST /api/luna/chat`, state get/set/follow/expression routes |

Some older room/door/window routes intentionally return `501 Not Implemented`. The working N.4 path uses geometry-derived portals and gateway persistence instead of those legacy endpoints.

---

## Persistence model

- **BATISSE** keeps project geometry, plans and uploaded images in its own database and data folders.
- **WYA, TryOn, VELARIS and Luna** keep their own data and business rules.
- **`arvr_integration.db`** is a coordination database only. It holds ORVYNE users, downstream link references, room assignments, navigation state, furniture, looks and Luna state.
- Complete looks are stored as versioned `items_json` envelopes scoped to the ORVYNE user id; legacy string arrays remain readable with a derived `look_id` and version.
- No project database is merged into another.
- Ignored SQLite files such as `batisse/backend/data/plan2reality.db` and `ar-vr/backend/arvr_integration.db` are local runtime/test data and must be preserved unless a deliberate data-reset procedure is approved.

---

## Tests

### Commands

From `ar-vr/frontend`:

```bash
npm run typecheck
npm test
npm run build
PLAYWRIGHT_CHANNEL=chrome npx playwright test tests/e2e/interaction-systems.spec.ts
PLAYWRIGHT_CHANNEL=chrome npx playwright test tests/e2e/wardrobe-hangers.spec.ts
PLAYWRIGHT_CHANNEL=chrome npx playwright test tests/e2e/doors.spec.ts
PLAYWRIGHT_CHANNEL=chrome npx playwright test --workers=2
```

`npm test` runs Vitest unit tests only from `src/**/*.test.ts`. Playwright tests live in `tests/e2e/`. Use `--workers=2` for the full suite; the default worker count is too high for this environment.

From `ar-vr`:

```bash
PYTHONPATH=backend python3 -m pytest -q
```

The complete-look backend tests use a temporary SQLite database per test and do not touch `arvr_integration.db`.

Playwright expects the gateway on `8001` and BATISSE on `9001`; the Vite server is started by `playwright.config.ts`. Use `PLAYWRIGHT_CHANNEL=chrome` where Playwright's bundled browser is unavailable.

### Verified results

N12 boundary regression was verified on the current tree with Chrome Playwright, two workers for the full suite, and read-only service/persistence checks.

| Check | Result |
|---|---|
| Gateway pytest suite | 166 passed, 8 skipped, 3 warnings |
| Frontend TypeScript check | passed |
| Frontend unit tests (`npm test`) | 23 passed |
| Frontend production build | passed; existing large-chunk warning remains |
| Full Playwright suite | 89 passed, 5 skipped because WYA was unavailable |
| Gateway docs probe | HTTP `200` |
| Gateway `/api/health` probe | HTTP `200`; `status: degraded`, `gateway: ok`, BATISSE `ok`, WYA/TryOn/VELARIS `unreachable` |
| BATISSE `/api/health` probe | HTTP `200`, `status: ok`, `tesseract_available: false` |
| `outfit_saves` row count before and after verification | `4` and `4` |

WYA-dependent checks skip or report an honest failure when WYA is not linked or reachable. Gateway-stubbed station tests prove frontend routing, state and error handling; they do not prove live WYA, TryOn or VELARIS generation.

Optional live probes run only with `ORVYNE_LIVE_SMOKE=1`. Credential-dependent tests skip unless the relevant `ORVYNE_LIVE_WYA_EMAIL`, `ORVYNE_LIVE_WYA_PASSWORD`, `ORVYNE_LIVE_TRYON_USER_ID`, `ORVYNE_LIVE_TRYON_GARMENT_URL`, `ORVYNE_LIVE_VELARIS_PROMPT`, `ORVYNE_LIVE_GATEWAY_EMAIL` and `ORVYNE_LIVE_GATEWAY_PASSWORD` values are provided. A skipped live test is never counted as live verification. With `ORVYNE_LIVE_SMOKE=1` and no credentials in this environment, the optional suite reported `1 passed, 7 skipped`; the passing check was BATISSE health reachability, not live generation.

---

## Repository hygiene

- Generated test reports are ignored: `test-results/`, `playwright-report/`, `blob-report/`.
- Build output is ignored via `dist/`.
- Caches and Python bytecode are ignored.
- SQLite databases are ignored and treated as local data, not disposable build output.
- Root and `ar-vr/` empty `package-lock.json` files are stale artifacts from directory-level npm commands; they are preserved pending explicit cleanup approval.
- `ar-vr/frontend/src/App.final` is a stale historical copy and is not part of the running app.

---

## Known limitations

- WYA, TryOn and VELARIS routes require those downstream services to be reachable. Failures are mapped to `424`, `502` or `503`; the UI reports them honestly.
- WYA rate limits can affect automated runs. Use a local WYA instance or disable rate limiting only for test environments.
- TryOn is image-based. It does not simulate 3D cloth or rig a garment onto the player avatar.
- VELARIS itself produces 2D design artefacts; the 3D jewellery mesh is generated by the gateway from explicit parameters.
- BATISSE is classical-CV based. Floor-plan quality varies, and real-world scale must be confirmed by the user.
- The VR button is gated by WebXR support; no headset test is included in the automated suite.
- There is no unified Docker Compose setup or PostgreSQL deployment configuration yet.
- The frontend build currently emits a large-chunk performance warning.
- Only three furniture types are stations; Luna remains available through its own `L` interaction rather than a furniture station.
- A saved TryOn preview can expire; restore reports that honestly instead of pretending the preview is still valid.
- Complete-look saves store metadata and design parameters, not raw GLB bytes or downstream account data.

---

## Execution checkpoint

### N11 — Reproducible multi-service development: COMPLETE

- Implementation: `ar-vr/scripts/dev_services.py` provides `validate`, `start`, `status` and `stop` commands for gateway, BATISSE, frontend and optional WYA/TryOn/VELARIS services. It validates ports, CORS, entrypoints, commands and JWT-secret deployment safety, detects port conflicts, reports HTTP reachability separately from health status, and stops only processes with matching PID records, creation times and process tokens.
- Files changed: `ar-vr/scripts/dev_services.py`, `ar-vr/tests/test_dev_services.py`, `.gitignore`, root `README.md`, `ar-vr/README.md`.
- Tests executed: `PYTHONPATH=backend python3 -m pytest -q tests/test_dev_services.py`; `python3 scripts/dev_services.py validate`; `python3 scripts/dev_services.py status`; full backend pytest, frontend typecheck/unit/build and full Chrome Playwright suite.
- Exact results: targeted pytest `8 passed`; CLI validate `ok: true` with no errors and one expected local-secret warning; CLI status reported gateway/BATISSE/frontend reachable and `degraded: true` because WYA/TryOn/VELARIS were unreachable; full backend `156 passed, 4 skipped, 3 warnings`; frontend typecheck passed, unit tests `23 passed`, build passed with the existing large-chunk warning; full Playwright `89 passed, 5 skipped`; gateway docs/health and BATISSE health HTTP `200`; `outfit_saves` count `4` before and after regression.
- Known limitations: no Docker Compose or PostgreSQL setup; status probes prove HTTP reachability, not live functional integration; process-token verification uses Linux `/proc`; live downstream services remain unavailable.
- Remaining tasks in N11: none.
- Next milestone: N12 live downstream integration validation.

### N12 — Live downstream integration validation: COMPLETE

- Implementation: deterministic tests now cover WYA register/login paths, wardrobe item fields and stored-token propagation, TryOn request/response contracts and blank-URL rejection, VELARIS design generation/retrieval shapes, timeout/status mapping and unavailable-service handling. The gateway now rejects non-list WYA wardrobes, malformed TryOn preview responses, blank TryOn image URLs and invalid VELARIS design payloads instead of returning them as success. The optional live suite verifies only services and credentials that are actually present and skips everything else.
- Files changed: `ar-vr/backend/app/services/wya_service.py`, `ar-vr/backend/app/services/tryon_service.py`, `ar-vr/backend/app/main.py`, `ar-vr/tests/test_downstream_contracts.py`, `ar-vr/tests/test_downstream_integration.py`, `ar-vr/tests/test_live_integration_smoke.py`, root `README.md`, `ar-vr/README.md`.
- Tests executed: targeted downstream suite; full backend pytest; frontend typecheck/unit/build; full Chrome Playwright suite; `ORVYNE_LIVE_SMOKE=1 PYTHONPATH=backend python3 -m pytest -q tests/test_live_integration_smoke.py`.
- Exact results: targeted downstream suite `92 passed, 8 skipped`; full backend `166 passed, 8 skipped, 3 warnings`; frontend typecheck passed, unit tests `23 passed`, build passed with the existing large-chunk warning; full Playwright `89 passed, 5 skipped`; optional live smoke with no credentials `1 passed, 7 skipped`; gateway/BATISSE/docs HTTP `200`; gateway health `degraded` with WYA/TryOn/VELARIS unreachable; `outfit_saves` count `4` before and after verification.
- Known limitations: live WYA, TryOn and VELARIS functionality remains unverified because those services were unreachable and no credentials were provided; mocked contract tests prove gateway behaviour, not downstream correctness.
- Remaining tasks in N12: none; rerun optional live probes when credentials and services are available.
- Next milestone: N13 immersive world and visual experience.

---

## Roadmap

1. N.4 through N12 are complete; final verification is recorded above.
2. Continue with N13 immersive world work, then N14 Luna, N15 WebXR readiness, N16 performance and N17 end-to-end journeys.
3. Do not claim live WYA, TryOn or VELARIS generation until those services are actually available and exercised.

---

## License

Each component keeps its own licence. WYA is source-available under **PolyForm Strict 1.0.0** (non-commercial, no redistribution, no derivatives); see `WYA-Whats-Your-Aesthetic-main/LICENSE.md`. Check each project's folder before reusing code.
