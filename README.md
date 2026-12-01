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

> **Current state.** ORVYNE is being advanced as one integrated product, not as milestone-gated stages. The home is persistent and walkable, furniture and room functions survive reloads, room openings, simulated hour, season and wind are stored per signed-in user, and the world overview exposes exploration/creativity progress. WYA garments have cached in-world GLB representations with honest fidelity labels; a persistent low-poly avatar appears in third person; scheduled inhabitants follow hourly routines and remember conversations; saved galleries, complete looks and personal spaces remain scoped to the ORVYNE account. Wardrobe, fitting-room and jewellery-display furniture expose contextual `E` stations with dedicated WYA, TryOn and VELARIS workspaces. Luna reports the current home zone and battery with honest busy/error feedback, modal panels trap keyboard focus, and health checks distinguish gateway health from downstream readiness. WYA, TryOn, VELARIS and Luna are integrated through authenticated gateway routes, but live generation still depends on those downstream services being reachable.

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
7. Keep a persistent avatar, simulated weather/time and scheduled world inhabitants.
8. Build an ongoing personal record of rooms, furniture, looks, spaces and gallery captures.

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
    B --> G["Configured Luna chat<br/>WYA router or fixtures"]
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

### NPC navigation to district venues
- Home room and portal links connect to a collision-checked outdoor district graph; a visible exterior doorway is added only when BATISSE provides a suitable ground-floor exterior wall.
- WYA Flagship Boutique, VELARIS Atelier, TryOn Fitting Studio and Artisan Plaza each have split-wall entrances with approach, threshold and interior waypoints.
- NPCs move through the waypoints using home, district, venue and furniture collision data. Routes that are missing, blocked or invalid remain blocked/unreachable rather than snapping to a destination.
- The World overview can select a venue for the current session; hourly room schedules remain the default. Venue overrides and transient positions are not stored in the database.
- N36.2 verification: frontend typecheck passed; unit tests `117 passed` (24 files); production build passed with the existing large-chunk warning; dedicated Chrome NPC navigation journey passed (1 test, 2.8 minutes). Backend pytest timed out after 40 seconds without test output; the stalled Starlette/httpx2 TestClient bridge was identified in an earlier trace. The complete Playwright suite was not run in this continuation.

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

### Context-aware Luna companion
- Luna appears as an in-world companion with expression, following, battery and command state.
- Chat is proxied through `/api/luna/chat` to WYA's Luna router and is now grounded in an authenticated,
  versioned context snapshot (home, wardrobe, world, activity, inventory, crafting, NPC, jewellery, TryOn,
  personal memory) rather than client-supplied descriptions.
- `GET /api/luna/capabilities` reports the configured mode, provider, supported intents and lack of
  conversation history; every chat reply carries `mode`, `source`, `intent`, `intent_detail` (detected intent
  and confidence), `context` and `memory`, with fixture/live mode clearly labelled.
- Personal memory: `GET`/`POST`/`GET`/`PUT`/`DELETE /api/luna/memory{/{id}}` and `GET`/`PUT
  /api/luna/memory/opt-out` let the user inspect, correct, delete and opt out of categorized short-term,
  long-term and episodic memories, scoped to the authenticated account.
- Proactive suggestions: `GET /api/luna/proactive` and `POST /api/luna/proactive/dismiss/{category}` deliver
  event-driven, cooldown-bounded, dismissible suggestions; `GET`/`PUT /api/luna/proactive/config` controls
  them.
- Controlled tools: `GET /api/luna/tools` lists read-only and confirmation-required actions (wardrobe, home,
  world, inventory, NPC, jewellery, TryOn, memory, looks); `POST /api/luna/tools/{name}/execute` runs them
  with ownership checks, and state-changing actions require an explicit confirmation token.
- Luna reports the current home zone and battery through persisted state; no pathfinding is claimed.

### Persistent identity and progression
- `GET`/`PUT /api/identity/avatar` store avatar type and primary/secondary colours for the signed-in user.
- `GET /api/identity/progress` reports private counts, achievements and a recent activity history.
- The avatar is drawn as a low-poly human/elf/cat/dog figure in third-person walk mode and can wear the currently selected WYA garment representation.

### World simulation and openings
- `GET`/`PUT /api/world/state` persist discovered rooms, weather, simulated time of day, season, wind, door states and window states.
- The `O` world overview controls weather, season and wind and shows exploration progress.
- `POST /api/room/interact/{room_id}/{action}`, `POST /api/room/door/open/{from_room}/{to_room}` and `POST /api/room/window/toggle/{room_id}` persist room opening changes.
- Hour, weather, openings and NPCs are restored from the authenticated user's world state.

### 3D garment representations and inhabitants
- `GET /api/wardrobe/3d` reports persistent in-world representation metadata for genuine WYA garments.
- `POST /api/wardrobe/3d/sync` regenerates procedural GLBs from WYA items and marks stale items honestly; `GET /api/wardrobe/3d/{item_id}/model` streams cached GLBs.
- Fidelity is explicit: procedural geometry is never presented as a physically accurate source garment.
- `GET`/`PUT /api/npcs` and `POST /api/npcs/{npc_id}/interact` provide scheduled inhabitants, presence preferences and remembered conversations.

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

In development (`ORVYNE_ENV` unset or `development`), `start` also injects stable 0600 secrets from `ar-vr/.dev-runtime` and a local WYA `DB_PATH` when the example/`.env` values are placeholders or missing. Explicit environment values take precedence; production must still provide real secret sources.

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
| WYA | `GET /api/wardrobe`, `POST /api/wardrobe/browse`, recommendations, score, fabric scan, `GET /api/wardrobe/3d`, `POST /api/wardrobe/3d/sync`, `GET /api/wardrobe/3d/{item_id}/model` |
| TryOn | `POST /api/tryon/generate`, `GET /api/tryon/status` |
| VELARIS | `POST /api/jewellery/generate-design`, `GET /api/jewellery/designs`, `POST /api/velaris/mesh` |
| Luna | `POST /api/luna/chat`, state get/set/follow/expression routes, `GET`/`POST`/`PUT`/`DELETE /api/luna/memory{/{id}}`, `GET`/`PUT /api/luna/memory/opt-out`, `GET`/`POST` `/api/luna/proactive`, `POST /api/luna/proactive/dismiss/{category}`, `GET`/`PUT /api/luna/proactive/config`, `GET` `/api/luna/tools`, `POST /api/luna/tools/{name}/execute` |
| World | `GET`/`PUT /api/world/state`, `POST /api/room/interact/{room_id}/{action}`, `POST /api/room/door/open/{from_room}/{to_room}`, `POST /api/room/window/toggle/{room_id}` |
| Identity | `GET`/`PUT /api/identity/avatar`, `GET /api/identity/progress` |
| Inhabitants | `GET /api/npcs`, `PUT /api/npcs/{npc_id}`, `POST /api/npcs/{npc_id}/interact` |

Room door and window changes persist in `world_states`; geometry-derived portals still control walkable crossings. Older user-id compatibility routes remain where present.

---

## Persistence model

- **BATISSE** keeps project geometry, plans and uploaded images in its own database and data folders.
- **WYA, TryOn, VELARIS and Luna** keep their own data and business rules.
- **`arvr_integration.db`** is a coordination database only. It holds ORVYNE users, downstream link references, room assignments, navigation state, furniture, inventory, looks, Luna state, world state, avatar identity, NPC preferences, activity events and garment representation metadata.
- `world_states` now includes simulated hour, season, wind, door states and window states; additive columns are migrated in place without deleting local data.
- `garment_representations`, `avatar_profiles`, `npc_states` and `activity_events` are scoped to the ORVYNE user id.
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

`npm test` runs Vitest unit tests only from `src/**/*.test.ts`. Playwright tests live in `tests/e2e/`. Use `--workers=2` for the full suite; the default worker count is too high for this environment. If `npx` resolves a different global installation, run `PLAYWRIGHT_CHANNEL=chrome ./node_modules/.bin/playwright test --workers=2` from `ar-vr/frontend`.

From `ar-vr`:

```bash
PYTHONPATH=backend python3 -m pytest -q
```

The complete-look backend tests use a temporary SQLite database per test and do not touch `arvr_integration.db`.

Playwright expects the gateway on `8001` and BATISSE on `9001`; the Vite server is started by `playwright.config.ts`. Use `PLAYWRIGHT_CHANNEL=chrome` where Playwright's bundled browser is unavailable.

### Current integrated-world results

The final clean regression was run after the latest integration-hardening pass. Earlier milestone tables below remain historical and are not results for the current tree.

The current tree also includes gateway request correlation IDs, a strict database health probe, private asset cache headers, bounded WYA token expiry fallback, strict TryOn upload/static-path validation with a gateway retry path for rejected URLs, WebGL and context-loss fallbacks, season/wind/time-driven lighting and rain, a stable animated avatar, room-safe hourly NPCs with private conversation history, in-world inhabitant picking and disabled-NPC refusal, occlusion-aware picking with single-kind selection, floor-scoped portal holes, UI/pause-aware movement, shadow-map disposal, an initial bundle that no longer preloads `three`, the N23 resource collection/crafting/progression loop with hardened server-authoritative validation, per-user persistent avatar clothing and jewellery, explicit mock/live Luna chat with source-labelled transcript and bounded structured context, lazy VELARIS ML readiness reporting, and honest BATISSE OCR availability fields.

| Check | Result |
|---|---|
| Gateway pytest suite | 225 passed, 8 skipped, 5 warnings |
| WYA pytest suite | 68 passed |
| Standalone Luna pytest suite | 12 passed |
| TryOn backend pytest suite | 129 passed |
| BATISSE backend pytest suite | 48 passed, 1 skipped |
| BATISSE frontend typecheck/unit/build | passed; 8 unit tests |
| Frontend TypeScript check | passed |
| Frontend unit tests (`npm test`) | 101 passed (20 files) |
| Frontend production build | passed; large `three` chunk warning remains, but the initial HTML no longer preloads it |
| Full Playwright suite | 118 tests, 113 passed, 5 skipped because WYA was unavailable; clean final run used `--workers=2 --retries=1` in `12.0m` |
| Targeted Playwright suites | world overview/NPC journey `1 passed`; doors `9 passed`; saved spaces `1 passed`; multi-user isolation `1 passed`; VELARIS malformed-response case `1 passed` in isolation |
| Targeted gateway regressions | world personalisation `5 passed`; full gateway suite `225 passed` |
| Gateway `/api/health` during verification | HTTP `200`; `status: degraded`, `gateway: ok`, `database: ok`, BATISSE `ok`, TryOn/WYA/VELARIS `unreachable` |
| VELARIS smoke/health | `4 passed`; managed start became healthy with all four `ml_status` values `deferred` |
| CI workflow | *disabled locally* |

A serial no-retry full Playwright run recorded one 90-second VELARIS navigation timeout; that case passed in isolation and in the clean final full run with one retry. No assertion or test case was weakened. WYA-dependent checks skip or report an honest failure when WYA is not linked or reachable. Gateway-stubbed station tests prove frontend routing, state and error handling; they do not prove live WYA, TryOn or VELARIS generation.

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
- Stations include the existing WYA/TryOn/VELARIS furniture workflows and the N23 workbench/loom/cauldron crafting stations; Luna remains available through its own `L` interaction rather than a furniture station.
- A saved TryOn preview can expire; restore reports that honestly instead of pretending the preview is still valid.
- Complete-look saves store metadata and design parameters, not raw GLB bytes or downstream account data.
- Garment GLBs are procedural approximations unless a genuine source model URL is available; even genuine representations do not provide physically accurate fitting.
- Persistent worn outfits store authenticated asset references and metadata, not raw GLB bytes; the avatar renders approved garment slots and jewellery with procedural fallback geometry.
- Luna chat defaults to the authenticated live WYA provider and supports an explicit deterministic fixture mode. It does not impersonate an LLM, keep conversation history or claim live generation while WYA is unreachable; the standalone OpenRouter-backed Luna server remains outside this gateway path.
- World inhabitants have hourly room schedules and scripted dialogue, not autonomous pathfinding or multiplayer presence.
- No headset test, measured frame-time benchmark or live WYA source-model download has been included; the frontend build still emits a large-chunk warning.
- Resource nodes and crafting stations are procedurally visualised metadata, not physics-driven objects; collection and crafting are validated server-side against distance and rate limits.
- Crafting recipes are a fixed catalog with timed jobs; there is no recipe discovery, player trading, market or multiplayer/shared-world crafting.
- Gathered and crafted entries are typed inventory stacks, but storage remains a flat 24-slot list without containers, sorting or weight rules.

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

### N13 — Immersive world and visual experience: COMPLETE

- Implementation: walk mode now shows an in-viewer pointer-lock hint and a first-person reticle while locked, and hides both while paused or in a station/inventory dialog. Entering walk mode or changing perspective uses a short frame-rate-independent camera transition instead of an immediate snap, then returns to exact camera tracking. Station prompts keep priority, while nearby ordinary furniture now shows the same `E` prompt with labels matching the existing interaction behaviour. VELARIS mesh loading and load failure are visible in the viewer, and the test suite covers invalid mesh data even when the API returns a success payload.
- Files changed: `ar-vr/frontend/src/components/ThreeViewer.tsx`, `ar-vr/frontend/src/hooks/WorldHud.tsx`, `ar-vr/frontend/src/pages/BatissePage.tsx`, `ar-vr/frontend/src/lib/furniture.ts`, `ar-vr/frontend/src/lib/player.ts`, `ar-vr/frontend/src/lib/furniture.test.ts`, `ar-vr/frontend/src/lib/player.test.ts`, `ar-vr/frontend/tests/e2e/world-controls.spec.ts`, `ar-vr/frontend/tests/e2e/interaction-systems.spec.ts`, root `README.md`, `ar-vr/README.md`.
- Tests executed: focused Vitest suites; frontend typecheck, full Vitest suite and production build; targeted Chrome Playwright cases for hints, perspective, furniture prompts and mesh feedback; full backend pytest; full Chrome Playwright suite; read-only service and persistence probes.
- Exact results: focused Vitest `10 passed`; frontend typecheck passed; full frontend unit suite `28 passed`; build passed with the existing large-chunk warning; targeted Playwright `6 passed`; full backend `166 passed, 8 skipped, 3 warnings`; full Playwright `91 passed, 5 skipped`; gateway health/docs and BATISSE health HTTP `200`; frontend HTTP `200`; gateway health `degraded` with WYA/TryOn/VELARIS unreachable; `outfit_saves` count `4` before and after verification.
- Known limitations: pointer-lock feedback depends on browser pointer-lock support; no headset test is included; camera smoothing is limited to transitions and does not replace exact first-person tracking; mesh status reports loading/load failure but does not validate downstream geometry semantics; BATISSE geometry and door navigation were not redesigned.
- Remaining tasks in N13: none.
- Next milestone: N14 Luna companion expansion.

### N14 — Luna companion expansion: COMPLETE

- Implementation: Luna now understands polite and punctuated phrasings such as "Please follow me?", "stay here please", "where are you?" and "What can you do!" through a pure command parser; unsupported movement remains explicitly refused. Commands are guarded against re-entry, speech visual state is symmetric and time-bounded, stale speech/interaction flags are cleared on hydration, and the free-text dialog input is disabled while a command is busy. The world robot seeds and resyncs its battery from the authenticated persisted state instead of resetting to 100, and an empty zone is reported honestly as `unknown`. Follow no longer overwrites walking pose or facing, reactions run while Luna is staying or in VR, and the HUD exposes accessible region/status/progressbar semantics without duplicate feedback.
- Files changed: `ar-vr/frontend/src/lib/lunaCommands.ts`, `ar-vr/frontend/src/lib/lunaCommands.test.ts`, `ar-vr/frontend/src/lib/luna.test.ts`, `ar-vr/frontend/src/lib/luna.ts`, `ar-vr/frontend/src/hooks/useLunaController.ts`, `ar-vr/frontend/src/hooks/WorldHud.tsx`, `ar-vr/frontend/src/components/LunaHUD.tsx`, `ar-vr/frontend/src/components/ThreeViewer.tsx`, `ar-vr/frontend/src/pages/BatissePage.tsx`, `ar-vr/frontend/tests/e2e/interaction-systems.spec.ts`, `ar-vr/frontend/tests/e2e/world-controls.spec.ts`, root `README.md`, `ar-vr/README.md`.
- Tests executed: frontend typecheck, Vitest suite and production build; Luna-focused Chrome Playwright cases for phrasing, persisted battery/zone, busy state and HUD accessibility; full backend pytest; full Chrome Playwright suite; read-only service and persistence probes.
- Exact results: frontend typecheck passed; Vitest `35 passed`; build passed with the existing large-chunk warning; targeted Playwright `6 passed`; full backend `166 passed, 8 skipped, 3 warnings`; full Playwright `93 passed, 5 skipped`; gateway health/docs and BATISSE health HTTP `200`; frontend HTTP `200`; gateway health `degraded` with WYA/TryOn/VELARIS unreachable; `outfit_saves` count `4` before and after verification.
- Known limitations: no LLM-generated or invented answers were added; unsupported requests still receive explicit refusals; speech synthesis remains browser-dependent and is bounded by a timer when `onend` never fires; no headset test is included; wardrobes still require WYA to be reachable for live data.
- Remaining tasks in N14: none.
- Next milestone: N15 WebXR and spatial interaction readiness.

### N15 — WebXR and spatial interaction readiness: COMPLETE

- Implementation: XR thumbstick locomotion is now pure, unit-tested math with radial dead-zone handling, diagonal normalization, frame-time clamping and world-limit clamping; snap turn uses hysteresis and cannot repeat while the stick stays deflected. The rig/headset offset is folded back into the persisted player position and yaw, and leaving VR restores the correct first- or third-person camera pose. Starting a WebXR session now reports its status, shows an honest error with retry when `requestSession` fails, prevents duplicate starts and exposes an `Exit VR` control. Spatial picking was generalized to the nearest tagged wardrobe item, furniture item or jewellery mesh; furniture picks reuse the existing station/non-station interaction behaviour and respect blocked HUD state.
- Files changed: `ar-vr/frontend/src/lib/player.ts`, `ar-vr/frontend/src/lib/player.test.ts`, `ar-vr/frontend/src/lib/picking.ts`, `ar-vr/frontend/src/lib/picking.test.ts`, `ar-vr/frontend/src/lib/furniture.ts`, `ar-vr/frontend/src/lib/furniture.test.ts`, `ar-vr/frontend/src/components/ThreeViewer.tsx`, `ar-vr/frontend/src/pages/BatissePage.tsx`, `ar-vr/frontend/tests/e2e/vr-button.spec.ts`, root `README.md`, `ar-vr/README.md`.
- Tests executed: frontend typecheck, full Vitest suite and production build; targeted Chrome Playwright coverage for VR support, absence and failed-session feedback; full backend pytest; full Chrome Playwright suite; read-only service and persistence probes.
- Exact results: frontend typecheck passed; Vitest `44 passed`; build passed with the existing large-chunk warning (`BatissePage-CLpCMhMN.js` `780.42 kB │ gzip: 203.53 kB`); targeted Playwright `3 passed`; full backend `166 passed, 8 skipped, 3 warnings`; full Playwright `94 passed, 5 skipped`; frontend, gateway docs, gateway health and BATISSE health HTTP `200`; gateway health `degraded` with WYA/TryOn/VELARIS unreachable; BATISSE health `status: ok`, `tesseract_available: false`; `outfit_saves` count `4` before and after verification.
- Known limitations: no headset was available, so immersive rendering, real controller input and hand tracking are not verified; browser stubs only prove support gating, lifecycle feedback and retry wiring. No live WYA, TryOn or VELARIS generation is claimed; the five wardrobe-hanger cases remain skipped while WYA is unavailable.
- Remaining tasks in N15: none.
- Next milestone: N16 performance and responsiveness.

### N16 — Performance and responsiveness: COMPLETE

- Implementation: per-frame player, camera, XR and Luna math now reuses scratch vectors through optional output parameters, preserving the original returned values while reducing steady-state allocations. The 3D viewer height follows the mount element with a `clamp(320px, 60vh, 480px)` fallback and updates both renderer size and camera aspect on resize; the small-viewport regression now asserts the canvas height. XR controller `selectstart` listeners and ray geometry/materials are disposed when the scene effect tears down. VELARIS mesh loading was split into its own effect: changing or clearing `meshUrl` no longer rebuilds the renderer, XR rig, controls, environment or Luna, and pending loads are cancelled with mesh status preserved.
- Files changed: `ar-vr/frontend/src/lib/player.ts`, `ar-vr/frontend/src/lib/player.test.ts`, `ar-vr/frontend/src/lib/luna.ts`, `ar-vr/frontend/src/components/ThreeViewer.tsx`, `ar-vr/frontend/tests/e2e/world-controls.spec.ts`, root `README.md`, `ar-vr/README.md`.
- Tests executed: frontend typecheck, full Vitest suite and production build; targeted Chrome Playwright coverage for responsive viewer/world controls, VR lifecycle and VELARIS mesh loading/failure; full backend pytest; full Chrome Playwright suite; read-only service and persistence probes.
- Exact results: frontend typecheck passed; Vitest `47 passed`; build passed with the existing large-chunk warning (`BatissePage-BVhGwYU6.js` `781.20 kB │ gzip: 203.74 kB`); targeted Playwright `17 passed` and `13 passed`; full backend `166 passed, 8 skipped, 3 warnings`; full Playwright `94 passed, 5 skipped`; frontend, gateway docs, gateway health and BATISSE health HTTP `200`; gateway health `degraded` with WYA/TryOn/VELARIS unreachable; BATISSE health `status: ok`, `tesseract_available: false`; `outfit_saves` count `4` before and after verification.
- Known limitations: no automated Chrome Performance trace or headset benchmark was captured, so improvements are structural rather than quantified frame-time claims; the large-chunk warning remains and lazy route boundaries were intentionally left unchanged; no live WYA, TryOn or VELARIS generation is claimed.
- Remaining tasks in N16: none.
- Next milestone: N17 end-to-end journeys.

### N17 — End-to-end journeys: COMPLETE

- Implementation: session restore now retries `/api/auth/me` once for transient failures, clears the stored token only for a real 401, and exposes a visible session-restore error with Retry and Use another account controls when the gateway remains unavailable. New browser journeys verify that a transient restore failure keeps the token until retry, an expired session returns to the single login, a natural Luna command and HUD toggle survive real reloads with backend agreement, and a WYA station failure preserves HUD blocking, Escape behaviour, retry and selection across close/reopen.
- Files changed: `ar-vr/frontend/src/lib/auth.tsx`, `ar-vr/frontend/src/App.tsx`, `ar-vr/frontend/tests/e2e/sso-home.spec.ts`, `ar-vr/frontend/tests/e2e/interaction-systems.spec.ts`, root `README.md`, `ar-vr/README.md`.
- Tests executed: frontend typecheck, full Vitest suite and production build; targeted Chrome Playwright coverage for session restore, Luna persistence and WYA failure/retry; full backend pytest; full Chrome Playwright suite; read-only service and persistence probes.
- Exact results: frontend typecheck passed; Vitest `47 passed`; build passed with the existing large-chunk warning (`index-pcYDNO4Y.js` `277.89 kB │ gzip: 88.24 kB`, `BatissePage-f11tyqVA.js` `781.20 kB │ gzip: 203.74 kB`); targeted Playwright `9 passed`, `1 passed` and `1 passed`; full backend `166 passed, 8 skipped, 3 warnings`; full Playwright `98 passed, 5 skipped`; frontend, gateway docs, gateway health and BATISSE health HTTP `200`; gateway health `degraded` with WYA/TryOn/VELARIS unreachable; BATISSE health `status: ok`, `tesseract_available: false`; `outfit_saves` count `4` before and after verification.
- Known limitations: live WYA garment/hanger journeys remain skipped while WYA is unreachable; TryOn and VELARIS journeys use gateway stubs and do not claim live generation; no headset is available for immersive WebXR verification; the large-chunk warning remains.
- Remaining tasks in N17: none.
- Next milestone: N18 advanced sandbox building.

### N18 — Advanced sandbox building: COMPLETE

- Implementation: BATISSE now has a real build-preview flow. `B` opens placement or edit mode for a hotbar item or the selected user-placed object; a translucent green/red ghost mesh follows player yaw, snaps to a 0.5 m grid and reports valid/invalid placement live. `R` rotates the preview, `F` confirms and `Esc` cancels; `F` without a preview remains a quick-place shortcut. Placement validation rejects room-boundary violations, wall overlaps, walkable-door obstruction, furniture overlap, invalid coordinates and world-limit crossings. Existing objects can be moved with identity/metadata preserved, duplicated into a nearby clear spot, removed with one-level undo, and all mutations use save-first rollback on failure. The inventory gained an explicit Build preview action and selected objects gained move/duplicate/remove controls.
- Files changed: `ar-vr/frontend/src/lib/building.ts`, `ar-vr/frontend/src/lib/building.test.ts`, `ar-vr/frontend/src/components/ThreeViewer.tsx`, `ar-vr/frontend/src/pages/BatissePage.tsx`, `ar-vr/frontend/src/hooks/useHUD.ts`, `ar-vr/frontend/src/hooks/usePlayerControls.ts`, `ar-vr/frontend/src/hooks/WorldHud.tsx`, `ar-vr/frontend/tests/e2e/sandbox-building.spec.ts`, root `README.md`, `ar-vr/README.md`.
- Tests executed: focused Vitest building suite; frontend typecheck, full Vitest suite and production build; targeted Chrome Playwright sandbox-building and world-controls suites; full backend pytest; full Chrome Playwright suite with `--workers=2`.
- Exact results: frontend typecheck passed; Vitest `52 passed` (8 files); build passed with the existing large-chunk warning (`index-PAQKDNiK.js` `277.89 kB │ gzip: 88.24 kB`, `BatissePage-DpU3fvai.js` `789.75 kB │ gzip: 206.22 kB`); targeted Playwright `5 passed` and `14 passed`; full backend `166 passed, 8 skipped, 3 warnings`; full Playwright `103 passed, 5 skipped` with the same five WYA-dependent cases skipped while WYA is unavailable.
- Known limitations: placement previews use player yaw rather than arbitrary camera pitch raycasts; room-boundary validation checks the snapped object centre, not every footprint corner; undo is one-level and only covers removals in the current session; material/colour/dimension variants and saved room layouts are not implemented because the current procedural furniture specs do not expose them; no measured performance benchmark was captured for the extra preview mesh.
- Remaining tasks in N18: none.
- Next milestone: N19 inventory and item ecosystem.

### N19 — Inventory and item ecosystem: COMPLETE

- Implementation: the hotbar now holds typed item stacks with ids, labels, icons, categories, quantities, source systems, metadata and a persisted 24-slot storage area. `GET`/`PUT /api/inventory/state` store each signed-in user's hotbar and storage in a dedicated `inventory_states` table with per-user isolation, payload size limits and quantity validation. The gateway is the source of truth: new users start with the existing six furniture items, saves are debounced, failures are shown in the panel, and a failed restore falls back to the local starter hotbar. The inventory dialog adds catalogue search, category filtering, empty states, quantity badges, drag-and-drop hotbar/storage transfers, context-menu clearing, Remove one, Move to storage and Take from storage while preserving the original keyboard and placement behaviour.
- Files changed: `ar-vr/backend/app/database.py`, `ar-vr/backend/app/schemas.py`, `ar-vr/backend/app/main.py`, `ar-vr/frontend/src/lib/inventory.ts`, `ar-vr/frontend/src/lib/inventory.test.ts`, `ar-vr/frontend/src/hooks/useHUD.ts`, `ar-vr/frontend/src/hooks/WorldHud.tsx`, `ar-vr/frontend/src/components/Hud.tsx`, `ar-vr/frontend/src/pages/BatissePage.tsx`, `ar-vr/frontend/tests/e2e/inventory-ecosystem.spec.ts`, `ar-vr/frontend/tests/e2e/world-controls.spec.ts`, `ar-vr/tests/test_sso_and_gateway.py`, root `README.md`, `ar-vr/README.md`.
- Tests executed: frontend typecheck, full Vitest suite and production build; full backend pytest; targeted Playwright inventory and world-controls suites; two full Chrome Playwright suite runs with `--workers=2`; read-only service probes.
- Exact results: frontend typecheck passed; Vitest `58 passed` (9 files); build passed with the existing large-chunk warning (`index-C9-tWDs6.js` `277.89 kB │ gzip: 88.24 kB`, `BatissePage-DF59FUQS.js` `798.64 kB │ gzip: 208.89 kB`); full backend `167 passed, 8 skipped, 3 warnings`; targeted Playwright `2 passed` and `14 passed`; final full Playwright `110 tests`, `105 passed, 5 skipped`. The first full run had one VELARIS loading-toast timing flake, which passed in isolation and in the final clean run.
- Known limitations: garment, TryOn and VELARIS catalogue entries are typed inventory items only; they do not import live downstream assets while WYA, TryOn and VELARIS are unavailable. Storage is a flat 24-slot list without containers, sorting or weight rules. Saves are debounced rather than transactional across reloads, and no headset inventory UI was benchmarked.
- Remaining tasks in N19: none.
- Next milestone: N20 exploration, room functions and world simulation.

### N20 — Exploration, room functions and world simulation: COMPLETE

- Implementation: users can now assign validated functions to rooms from an `O` world overview, see exploration progress and a next-room suggestion derived from the portal graph, and switch the existing sky/lighting/rain environment from the same panel. Visited rooms and weather are stored per signed-in user in a new `world_states` table behind authenticated `GET`/`PUT /api/world/state`, with string-only, de-duplicated and bounded room ids. The minimap fogs undiscovered rooms while always revealing the current room. Room assignments are loaded from the existing integration metadata, survive reloads and replace display labels as well as geometry-derived room-function heuristics; geometry itself is unchanged. Room-function validation was tightened to accepted ORVYNE functions and bounded room ids without breaking legacy aliases such as `living_room`.
- Files changed: `ar-vr/backend/app/database.py`, `ar-vr/backend/app/schemas.py`, `ar-vr/backend/app/main.py`, `ar-vr/tests/test_sso_and_gateway.py`, `ar-vr/frontend/src/lib/roomFunctions.ts`, `ar-vr/frontend/src/lib/roomFunctions.test.ts`, `ar-vr/frontend/src/lib/exploration.ts`, `ar-vr/frontend/src/lib/exploration.test.ts`, `ar-vr/frontend/src/lib/worldSimulation.ts`, `ar-vr/frontend/src/lib/worldSimulation.test.ts`, `ar-vr/frontend/src/hooks/useHUD.ts`, `ar-vr/frontend/src/hooks/usePlayerControls.ts`, `ar-vr/frontend/src/hooks/WorldHud.tsx`, `ar-vr/frontend/src/pages/BatissePage.tsx`, `ar-vr/frontend/tests/e2e/world-exploration.spec.ts`, root `README.md`, `ar-vr/README.md`.
- Tests executed: frontend typecheck, full Vitest suite and production build; full backend pytest; targeted N20 Playwright journey; read-only service probes; full Chrome Playwright suite with `--workers=2` after restarting the gateway on its original port.
- Exact results: frontend typecheck passed; Vitest `69 passed` (12 files); build passed with the existing large-chunk warning (`index-J5BTqBfy.js` `277.89 kB │ gzip: 88.24 kB`, `BatissePage-CmSKvkR3.js` `809.59 kB │ gzip: 212.11 kB`); full backend `168 passed, 8 skipped, 3 warnings`; targeted Playwright `1 passed`; gateway OpenAPI confirmed both `/api/world/state` and `/api/inventory/state`; final full Playwright `111 tests`, `106 passed, 5 skipped`. The five skips remain WYA-dependent hanger cases while WYA is unavailable.
- Known limitations: world state persists visited room ids and weather, not the simulated hour, wind, seasons or furniture/light states; the hour resets to 08:24 on reload. Weather drives the existing lighting and rain particles but has no audio, wetness or exterior-local effects. Room functions are metadata: changing one does not regenerate existing furniture. The next-room suggestion is informational and does not pathfind or teleport. N20 adds no outdoor neighbourhood, NPC routines or shared-world features, and no headset or measured frame-time benchmark was captured.
- Remaining tasks in N20: none.
- Next milestone: N21 creation, collections and personal identity.

### N21 — Personal creation collections: COMPLETE

- Implementation: users can save named snapshots of their personal space from a `P` creations panel. Each snapshot contains user-placed furniture, the nine-slot hotbar, 24-slot storage, room function assignments, discovered rooms and weather. `GET`/`POST`/`DELETE /api/collections` and `POST /api/collections/{collection_id}/restore` are authenticated and scoped to the ORVYNE JWT user. Restore is an atomic server-side transaction that replaces the user's furniture rows, inventory, world state and room assignments together, so a failed step cannot leave a partially restored space. The UI requires explicit two-step confirmation before restore or delete, and generated furniture that was not placed by the user is preserved. Collection payloads are validated for known furniture types, coordinate bounds and size limits.
- Files changed: `ar-vr/backend/app/database.py`, `ar-vr/backend/app/schemas.py`, `ar-vr/backend/app/main.py`, `ar-vr/tests/test_sso_and_gateway.py`, `ar-vr/frontend/src/lib/collections.ts`, `ar-vr/frontend/src/lib/collections.test.ts`, `ar-vr/frontend/src/components/CreationsPanel.tsx`, `ar-vr/frontend/src/hooks/useHUD.ts`, `ar-vr/frontend/src/hooks/usePlayerControls.ts`, `ar-vr/frontend/src/hooks/WorldHud.tsx`, `ar-vr/frontend/src/pages/BatissePage.tsx`, `ar-vr/frontend/tests/e2e/creation-collections.spec.ts`, root `README.md`, `ar-vr/README.md`.
- Tests executed: frontend typecheck, full Vitest suite and production build; full backend pytest; targeted N21 Playwright journey; OpenAPI route probe after gateway restart; full Chrome Playwright suite with `--workers=2`.
- Exact results: frontend typecheck passed; Vitest `72 passed` (13 files); build passed with the existing large-chunk warning (`index-CoSx_s0X.js` `277.89 kB │ gzip: 88.24 kB`, `BatissePage-CXOk3pAE.js` `817.60 kB │ gzip: 214.73 kB`); full backend `169 passed, 8 skipped, 3 warnings`; targeted Playwright `1 passed`; gateway OpenAPI confirmed `/api/collections`; final full Playwright `112 tests`, `107 passed, 5 skipped`. The five skips remain WYA-dependent hanger cases while WYA is unavailable.
- Known limitations: collections are snapshot metadata, not floor-plan geometry, thumbnails, version history, import/export or shared spaces. They do not copy WYA, TryOn or VELARIS records; complete looks remain in their own gateway workflow. Restore replaces personal space state and is protected by confirmation, but it has no undo beyond saving another snapshot. N21 does not yet add avatar identity, photography, galleries, outdoor locations, NPC routines or multiplayer, and no headset or measured frame-time benchmark was captured.
- Remaining tasks in N21: none.
- Ongoing work: personal identity, photography, galleries, 3D garment representation and world inhabitants are integrated and verified in the same unbroken product tree; there is no separate N22 stopping point.

### N23 — Resource collection, crafting and progression: COMPLETE

- Implementation: users can now find procedural resource nodes and crafting stations in BATISSE, collect wood/fabric/herb/ore/hide/gem resources, open a dedicated crafting workspace, start bounded timed jobs, cancel or complete them, and receive gathered or crafted typed inventory stacks. New per-user `resource_node_states`, `resource_collection_logs`, `crafting_station_states`, `crafting_progress` and `crafting_jobs` tables persist node availability, cooldowns, station state, job state and progression. Authenticated `GET /api/crafting/state`, `POST /api/crafting/nodes/sync`, `POST /api/crafting/stations/sync`, `POST /api/crafting/collect`, `POST /api/crafting/craft`, `POST /api/crafting/craft/cancel` and `POST /api/crafting/craft/complete` endpoints are user-scoped and server-authoritative for distance, rate limits, idempotency, job limits and progression. The gateway preserves unknown inventory items such as `wya-garment` when publishing crafting state, so downstream catalogue entries are no longer dropped.
- Files changed: `ar-vr/backend/app/crafting.py`, `ar-vr/backend/app/crafting_service.py`, `ar-vr/backend/app/database.py`, `ar-vr/backend/app/main.py`, `ar-vr/backend/app/schemas.py`, `ar-vr/tests/test_crafting.py`, `ar-vr/frontend/src/components/CraftingWorkspace.tsx`, `ar-vr/frontend/src/components/StationWorkspace.tsx`, `ar-vr/frontend/src/components/ThreeViewer.tsx`, `ar-vr/frontend/src/hooks/WorldHud.tsx`, `ar-vr/frontend/src/lib/crafting.ts`, `ar-vr/frontend/src/lib/crafting.test.ts`, `ar-vr/frontend/src/lib/furniture.ts`, `ar-vr/frontend/src/lib/inventory.ts`, `ar-vr/frontend/src/lib/picking.ts`, `ar-vr/frontend/src/pages/BatissePage.tsx`, `ar-vr/frontend/tests/e2e/crafting.spec.ts`, `ar-vr/frontend/tests/e2e/interaction-systems.spec.ts`, root `README.md`, `ar-vr/README.md`.
- Tests executed: frontend typecheck, full Vitest suite and production build; full backend pytest; targeted crafting, inventory, sandbox-building, focus-trap and Luna Playwright suites; full Chrome Playwright suite with `--workers=2`.
- Exact results: frontend typecheck passed; Vitest `89 passed` (18 files); build passed with the existing large-chunk warning (`BatissePage-Bhw3O8ua.js` `186.40 kB │ gzip: 57.75 kB`, `three-CCgiAPbj.js` `674.87 kB │ gzip: 169.25 kB`); full backend `187 passed, 8 skipped, 3 warnings`; targeted Playwright crafting `2 passed`, inventory `2 passed`, sandbox-building `5 passed`, focus-trap `1 passed` and Luna persistence `1 passed`; final full Playwright `115 tests`, `110 passed, 5 skipped`. The five skips remain WYA-dependent hanger cases while WYA is unavailable. The first full Playwright run exposed three defects—starter inventory clobbering, unknown-item loss and a spawn-position mismatch in the crafting fixture—which were fixed before the final clean run.
- Known limitations: resource nodes and stations are procedurally visualised metadata, not physics-driven objects. Recipes are fixed and jobs are timed; there is no recipe discovery, player trading, market or multiplayer crafting. Gathered and crafted entries are typed inventory stacks, but storage remains flat with no containers, sorting or weight rules. No headset or measured performance benchmark was captured, and live WYA/TryOn/VELARIS asset generation remains unavailable.
- Remaining tasks in N23: none.
- Next milestone: N24 post-core expansion and polish.

### N24 — Persistent avatar clothing and jewellery: COMPLETE

- Implementation: users can now wear WYA garments and VELARIS jewellery in BATISSE, see them on the persistent avatar, remove individual slots, and keep the outfit across reloads. A new per-user `avatar_equipped_items` table stores one bounded entry per clothing or jewellery slot with source, item id, display metadata and safe asset references. Authenticated `GET`/`PUT /api/identity/outfit` and `DELETE /api/identity/outfit/{slot}` validate slot names, duplicate slots, payload size and inline GLB/script references. The wardrobe workspace adds Wear/Remove garment actions, the VELARIS workspace adds Wear/Remove jewellery actions, and the avatar renderer uses durable slot-to-shape mappings with procedural fallback geometry. Saved complete looks now include the worn outfit metadata, and restoring a look re-equips those slots.
- Files changed: `ar-vr/backend/app/database.py`, `ar-vr/backend/app/schemas.py`, `ar-vr/backend/app/main.py`, `ar-vr/tests/test_avatar_outfit.py`, `ar-vr/frontend/src/App.tsx`, `ar-vr/frontend/src/lib/avatarOutfit.ts`, `ar-vr/frontend/src/lib/avatarOutfit.test.ts`, `ar-vr/frontend/src/components/WardrobeWorkspace.tsx`, `ar-vr/frontend/src/components/VelarisWorkspace.tsx`, `ar-vr/frontend/src/pages/BatissePage.tsx`, `ar-vr/frontend/tests/e2e/avatar-outfit.spec.ts`, root `README.md`, `ar-vr/README.md`.
- Tests executed: frontend typecheck, full Vitest suite and production build; full backend pytest; targeted avatar outfit backend tests; targeted avatar outfit Playwright reload journey; full Chrome Playwright suite with `--workers=2`.
- Exact results: frontend typecheck passed; Vitest `92 passed` (19 files); build passed with the existing large-chunk warning (`BatissePage-CfCULMxI.js` `180.44 kB │ gzip: 55.19 kB`, `three-CCgiAPbj.js` `674.87 kB │ gzip: 169.25 kB`); full backend `191 passed, 8 skipped, 3 warnings`; targeted backend `4 passed`; targeted Playwright `1 passed`; final full Playwright `116 tests`, `111 passed, 5 skipped`. The five skips remain WYA-dependent hanger cases while WYA is unavailable.
- Known limitations: worn garments and jewellery are persisted as authenticated metadata and approved asset references rather than raw mesh bytes. The avatar uses procedural fallback shapes for equipped items; there is no physically accurate cloth fitting or anatomy-attached VELARIS GLB. Live WYA/TryOn/VELARIS asset generation remains unverified while those services are unreachable, and no headset or frame-time benchmark was captured.
- Remaining tasks in N24: none.
- Next milestone: N25 configurable conversational Luna integration.

### N25 — Configurable Luna chat: COMPLETE

- Implementation: Luna chat now has an explicit authenticated capability contract and two honest runtime modes. `LUNA_CHAT_MODE=live` keeps the signed-in user's WYA Luna router request with real `424`/`502`/`503` downstream errors; `LUNA_CHAT_MODE=mock` returns deterministic checked-in fixtures or an optional JSON fixture file and never claims a live provider was contacted. Requests may omit `intent` for simple message-based classification between `outfit-help` and `gap-analysis`, or set it explicitly. Every reply carries `mode`, `source`, `intent`, `fixture_id` and `warnings` alongside backward-compatible `reply`, `outfits` and `gap_analysis`. `GET /api/luna/capabilities` reports the configured mode, provider, supported intents and lack of conversation history. The `/luna` page now keeps a transcript, shows the source label, exposes the intent selector and renders structured outfit/gap data without clearing previous turns on failure. In-world free text now routes to the configured chat provider while deterministic commands such as follow, stay, status and help remain local. Automatic hour-driven expression changes no longer write stale Luna command feedback, which removed a race that could overwrite busy-state feedback.
- Files changed: `ar-vr/backend/app/config.py`, `ar-vr/backend/env.example`, `ar-vr/backend/app/luna_service.py`, `ar-vr/backend/app/main.py`, `ar-vr/tests/test_luna_chat.py`, `ar-vr/frontend/src/lib/lunaChat.ts`, `ar-vr/frontend/src/lib/lunaChat.test.ts`, `ar-vr/frontend/src/pages/SimplePages.tsx`, `ar-vr/frontend/src/hooks/useLunaController.ts`, `ar-vr/frontend/tests/e2e/luna-chat.spec.ts`, `ar-vr/frontend/tests/e2e/crafting.spec.ts`, root `README.md`, `ar-vr/README.md`.
- Tests executed: frontend typecheck, full Vitest suite and production build; full backend pytest; targeted Luna chat backend tests; targeted Luna page and in-world chat Playwright tests; targeted Luna controller race regressions; full Chrome Playwright suite with `--workers=2`.
- Exact results: frontend typecheck passed; Vitest `95 passed` (20 files); build passed with the existing large-chunk warning (`BatissePage-qfejzHin.js` `180.75 kB │ gzip: 55.31 kB`, `three-CCgiAPbj.js` `674.87 kB │ gzip: 169.25 kB`); full backend `199 passed, 8 skipped, 3 warnings`; targeted Luna chat backend `8 passed`; targeted Luna chat Playwright `2 passed`; targeted Luna controller regressions `4 passed`; final full Playwright `118 tests`, `113 passed, 5 skipped` in `11.4m`. The five skips remain WYA-dependent hanger cases while WYA is unavailable.
- Known limitations: live chat still depends on WYA being reachable; with WYA down the gateway returns an honest error rather than falling back to fixtures. Mock mode is deterministic and labelled; it is not an LLM and does not generate free-form answers. There is no conversation history, streaming, voice input, standalone OpenRouter/Luna-stylist provider wiring or live Luna smoke credential gate. The frontend transcript and in-world feedback identify the source but do not replace a full chat history model. No headset or frame-time benchmark was captured.
- Remaining tasks in N25: none.
- Next milestone: N26 inventory/crafting hardening.

### N26 — Inventory/crafting defect hardening: COMPLETE

- Implementation: gathering and crafting now flush the player's current position before server-authoritative distance validation, so moving to a node or station and interacting immediately no longer depends on the two-second persistence tick. Each open station now carries the exact synced `station_id`; starting a job must use that station, and the crafting workspace only shows that station's jobs instead of mixing jobs from every station of the same kind. Completed and cancelled jobs remain visible in a `Crafting history` section of the active station workspace. Collection replays now return the single affected node in the same shape as a fresh collection instead of an array of all nodes. Cancellation and completion simulate the full inventory mutation on a copy and commit only when every refund input or crafted output fits, preventing partial refunds and partial output writes across multiple item types or a single shared free slot.
- Files changed: `ar-vr/backend/app/crafting_service.py`, `ar-vr/tests/test_crafting.py`, `ar-vr/frontend/src/hooks/useHUD.ts`, `ar-vr/frontend/src/pages/BatissePage.tsx`, `ar-vr/frontend/src/components/CraftingWorkspace.tsx`, `ar-vr/frontend/tests/e2e/crafting.spec.ts`, root `README.md`, `ar-vr/README.md`.
- Tests executed: targeted and full backend pytest; frontend typecheck, Vitest and production build; targeted crafting Playwright; full Chrome Playwright suite with `--workers=2`.
- Exact results: frontend typecheck passed; Vitest `95 passed` (20 files); build passed with the existing large-chunk warning (`BatissePage-DGiaK3PJ.js` `181.16 kB │ gzip: 55.39 kB`, `three-CCgiAPbj.js` `674.87 kB │ gzip: 169.25 kB`); targeted crafting backend `10 passed`; full backend `202 passed, 8 skipped, 3 warnings`; targeted crafting Playwright `2 passed`; final full Playwright `118 tests`, `113 passed, 5 skipped` in `14.6m`. The five skips remain WYA-dependent hanger cases while WYA is unavailable.
- Known limitations: the sandbox inventory still exposes starter furniture and material entries in the manual catalog, so catalog spawning of gathered or crafted-looking items remains a sandbox affordance rather than a provenance-gated store. Station sync is additive and stale station rows are not pruned after furniture removal. There is no headset test, no measured frame-time benchmark, and live WYA/TryOn/VELARIS generation remains unverified while those services are unreachable.
- Remaining tasks in N26: none.
- Next milestone: broader production-readiness checks; the GitHub Actions CI workflow was added after this regression run.

### N27 — Security hardening and regression stability: COMPLETE locally

- Implementation: removed the gateway's public JWT secret default, made missing/placeholder secrets ephemeral only in development and fatal outside it, stripped request bodies/context from validation errors, and added gateway auth rate limiting with trusted-proxy-aware client keys and generic `429` responses. WYA now returns only public user fields from auth/profile, enforces style-DNA ownership, ignores client-supplied Luna history, sanitizes Luna context, hides raw LLM provider errors, omits secrets from validation errors, and no longer inlines `GEMINI_API_KEY` into the Vite bundle. The standalone Luna server requires a token, fetches wardrobe items server-side for general chat, ignores client-supplied wardrobe items, encodes search queries as request parameters and avoids CORS wildcard credentials. The Creations panel no longer has its dialog clicks intercepted by the Luna HUD, the Luna HUD remains available during Luna chat, and crafting now reports whole-second countdowns so `Collect` cannot appear before the server job is ready.
- Files changed: `ar-vr/backend/app/auth.py`, `ar-vr/backend/app/config.py`, `ar-vr/backend/app/crafting_service.py`, `ar-vr/backend/app/main.py`, `ar-vr/backend/app/rate_limiter.py`, `ar-vr/frontend/src/pages/BatissePage.tsx`, `ar-vr/frontend/tests/e2e/creation-collections.spec.ts`, `ar-vr/tests/conftest.py`, `ar-vr/tests/test_integration.py`, `ar-vr/tests/test_invalid_inputs.py`, `ar-vr/tests/test_luna_integration.py`, `ar-vr/tests/test_sso_and_gateway.py`, `WYA-Whats-Your-Aesthetic-main/auth_utils.py`, `WYA-Whats-Your-Aesthetic-main/main.py`, `WYA-Whats-Your-Aesthetic-main/routers/auth_router.py`, `WYA-Whats-Your-Aesthetic-main/routers/luna_router.py`, `WYA-Whats-Your-Aesthetic-main/routers/style_router.py`, `WYA-Whats-Your-Aesthetic-main/routers/user_router.py`, `WYA-Whats-Your-Aesthetic-main/tests/test_auth.py`, `WYA-Whats-Your-Aesthetic-main/tests/test_luna_chat.py`, `WYA-Whats-Your-Aesthetic-main/tests/test_configuration_security.py`, `WYA-Whats-Your-Aesthetic-main/vite.config.ts`, `luna-stylist-main/server/main.py`, `luna-stylist-main/server/test_main.py`, `luna-stylist-main/src/services/api.ts`, `luna-stylist-main/src/services/smartReply.ts`, `luna-stylist-main/src/views/Chat.tsx`, root `README.md` and `ar-vr/README.md`.
- Tests executed: full backend pytest after each hardening step; targeted backend rate-limit, validation, Luna and crafting regressions; WYA pytest; standalone Luna server pytest; frontend typecheck, Vitest and production build; targeted Chrome Playwright regressions for Creations, Luna, world controls, VR, multi-user isolation and crafting; full Chrome Playwright suite with `--workers=2`; read-only service probes.
- Exact results: full backend `210 passed, 8 skipped, 5 warnings`; WYA `58 passed`; standalone Luna server `3 passed, 1 warning`; frontend typecheck passed; Vitest `96 passed` (20 files); build passed with the existing large-chunk warning (`three-CCgiAPbj.js` `674.87 kB │ gzip: 169.25 kB`); final full Playwright `118 tests`, `113 passed, 5 skipped`; targeted crafting, Creations and Luna regressions passed; gateway/batisse/frontend reachable with WYA/TryOn/VELARIS unreachable.
- Known limitations: gateway auth limits are IP-based (`100/minute` register, `20/minute` login) and not account-based or distributed; WYA frontend build could not be verified locally because `vite` is not installed; live WYA/TryOn/VELARIS and OpenRouter remain unverified; no headset or measured frame-time benchmark was captured; CORS, reverse-proxy trust and production secret sources still need deployment-level review.
- Remaining tasks in N27: none.
- Next milestone: continue implementation and verification; do not declare core complete until every live integration and production-readiness gate is explicitly verified.

### N28 — Security hardening completion and integration stability: COMPLETE locally

- Implementation: standalone Luna now authenticates every reply path, fetches wardrobe data server-side, narrows CORS, redacts validation errors and sends security headers. The gateway validates real active accounts, enforces token issuer/audience/token-version claims, revokes sessions on logout, applies security headers/CSP, trusted-proxy-aware rate limiting and a request-size guard, and preserves additive DB indexes with idempotent crafting replay. WYA normalizes emails, rejects invalid tokens/password lengths, returns generic auth failures and revokes tokens on logout. TryOn validates file magic/dimensions, writes no file for invalid uploads, serves only explicit static directories, parses local garment URLs strictly, guards old MediaPipe APIs and sends security headers. Dependency lockfiles were refreshed, Velaris CAD now labels the phoenix motif and derives cut-aware stone geometry from the canonical model, and `scripts/dev_services.py` checks WYA's real `/health` path.
- Files changed: `luna-stylist-main/server/main.py`, `luna-stylist-main/server/test_main.py`, `ar-vr/backend/app/auth.py`, `ar-vr/backend/app/config.py`, `ar-vr/backend/app/database.py`, `ar-vr/backend/app/main.py`, `ar-vr/backend/app/rate_limiter.py`, `ar-vr/backend/app/crafting_service.py`, `ar-vr/tests/test_account_validation.py`, `ar-vr/tests/test_release_hardening.py`, `ar-vr/tests/test_dev_services.py`, `WYA-Whats-Your-Aesthetic-main/auth_utils.py`, `WYA-Whats-Your-Aesthetic-main/routers/auth_router.py`, `WYA-Whats-Your-Aesthetic-main/schemas.py`, `WYA-Whats-Your-Aesthetic-main/database.py`, `TryOn-main/backend/routers/uploads.py`, `TryOn-main/backend/routers/tryon.py`, `TryOn-main/backend/main.py`, `TryOn-main/backend/services/landmark_detector.py`, `TryOn-main/backend/services/garment_segmentation.py`, `Velaris-From-Inspiration-to-Jewellery-Design-main/backend/cad/__init__.py`, the three refreshed `package-lock.json` files and their related tests.
- Tests executed: full gateway pytest, WYA pytest, standalone Luna pytest, TryOn backend pytest, BATISSE backend pytest, Velaris pytest with and without live-ML cases, ORVYNE frontend typecheck/Vitest/build, full Chrome Playwright, npm audits for Luna/TryOn/VELARIS, `dev_services.py validate/status`, a temporary isolated WYA uvicorn smoke test and `git diff --check`.
- Exact results: gateway `221 passed, 8 skipped, 5 warnings in 31.00s`; WYA `67 passed, 80 warnings in 49.50s`; standalone Luna `12 passed, 1 warning in 1.54s`; TryOn `129 passed, 103 warnings in 38.50s`; BATISSE backend `48 passed, 1 skipped in 8.90s`; frontend typecheck passed, Vitest `96 passed (20 files)`, build passed with the existing large-`three` chunk warning; full Playwright `118 tests`, `113 passed, 5 skipped` in `13.4m`; all three npm audits `found 0 vulnerabilities` for both production and full trees; Velaris local subset `21 passed, 6 deselected, 2 warnings in 69.03s`; Velaris full offline run `21 passed, 6 failed` only where the six live ML tests require missing checkpoints/index/photo fixtures; `dev_services.py validate` returned `ok: true` and `status` returned `ok: true`/`degraded: true`; temporary WYA smoke returned `{"status":"ok"}` with security headers; `git diff --check` passed.
- Known limitations: WYA/TryOn/VELARIS were unreachable in the local status probe, BATISSE `tesseract_available` is false, BATISSE frontend typecheck could not run because local `node_modules/.bin/tsc` is absent, WYA frontend audit remains blocked by `ENOLOCK`, `pip-audit` is unavailable, live OpenRouter/headset/production checks were not performed, and no Docker/CI workflow was reintroduced. Refresh-token rotation/reuse detection and session listing remain deferred; logout revocation is implemented.
- Remaining tasks in N28: none.
- Next milestone: continue product/vision implementation and explicit live verification; do not declare core complete until every live integration and production-readiness gate is explicitly verified.

### N29 — Integration correctness and local startup stability: COMPLETE locally

- Implementation: WYA now loads `.env` before importing database/rate-limiter/router modules and its Luna router preserves bounded structured inventory context while dropping nested sensitive keys. The gateway refuses disabled NPCs without incrementing conversation progress, accepts bounded image data URLs and legacy local static garment paths, and retries TryOn `400` responses by importing same-origin/data/allowed remote images through TryOn's own upload endpoint before retrying. Dev service startup injects stable 0600 development secrets and a local WYA `DB_PATH` when placeholders are present. The 3D viewer clears all other selections on a new pick, blocks movement/XR locomotion/portal crossing during pause or UI, uses floor-scoped wall holes and disposes directional-light shadow maps.
- Files changed: `WYA-Whats-Your-Aesthetic-main/main.py`, `WYA-Whats-Your-Aesthetic-main/routers/luna_router.py`, `WYA-Whats-Your-Aesthetic-main/tests/test_configuration_security.py`, `WYA-Whats-Your-Aesthetic-main/tests/test_luna_chat.py`, `ar-vr/backend/app/main.py`, `ar-vr/backend/app/services/tryon_service.py`, `ar-vr/frontend/src/components/ThreeViewer.tsx`, `ar-vr/frontend/src/lib/environment.ts`, `ar-vr/frontend/src/lib/environment.test.ts`, `ar-vr/frontend/src/lib/portal.ts`, `ar-vr/scripts/dev_services.py`, `ar-vr/tests/test_dev_services.py`, `ar-vr/tests/test_downstream_contracts.py`, `ar-vr/tests/test_release_hardening.py`, `ar-vr/tests/test_world_personalisation.py` and the affected READMEs.
- Tests executed: full gateway, WYA, standalone Luna and TryOn pytest suites; focused gateway downstream/release/world regressions; frontend typecheck, Vitest and production build; focused doors, saved-space, isolation and VELARIS Playwright regressions; serial full Chrome Playwright; final full Chrome Playwright with `--workers=2 --retries=1`; `dev_services.py start/status/stop`; `git diff --check`.
- Exact results: gateway `224 passed, 8 skipped, 5 warnings`; WYA `68 passed`; standalone Luna `12 passed`; TryOn `129 passed`; focused gateway regressions `28 passed`; frontend typecheck passed; Vitest `97 passed (20 files)`; build passed with the existing large-`three` chunk warning; focused Playwright regressions passed; final full Playwright `118 tests`, `113 passed, 5 skipped`; managed WYA and TryOn services became ready with stable dev secrets, while Velaris did not become ready within 45 seconds; `git diff --check` passed.
- Known limitations: the five live WYA hanger cases remain skipped in the final browser run because WYA was stopped before that run; live WYA/TryOn generation, OpenRouter, WebXR headset testing, production secret sources and reverse-proxy trust remain unverified. The serial no-retry Playwright run had one VELARIS navigation timeout that passed in isolation and in the clean retry run; no test was weakened.
- Remaining tasks in N29: none.
- Next milestone: continue explicit live verification and production-readiness review; do not declare core complete until every live integration and production gate is explicitly verified.

### N30 — Context-aware Luna companion: IMPLEMENTED

- Implementation: Luna chat is grounded in a versioned, typed context snapshot aggregated from the
  authenticated user's gateway state (home, world, activity, inventory, crafting, NPC, equipped items) plus
  WYA wardrobe, style preferences and (when linked) jewellery/TryOn data. Unavailable, empty and stale data
  are distinguished and never fabricated. A personal memory engine (short_term / long_term / episodic) is
  user-scoped, inspectable, correctable and deletable, with opt-out and secret redaction. Intent detection
  combines message, context, memories and capabilities into a structured result with confidence, with
  clarification on low confidence. A controlled tool registry exposes read-only and confirmation-required
  actions through existing APIs. An event-driven proactive suggestion engine uses cooldowns, de-duplication,
  quiet mode and per-category controls.
- Files changed: `ar-vr/backend/app/luna_context.py`, `ar-vr/backend/app/luna_memory.py`,
  `ar-vr/backend/app/luna_intent.py`, `ar-vr/backend/app/luna_tools.py`, `ar-vr/backend/app/luna_proactive.py`,
  `ar-vr/backend/app/database.py`, `ar-vr/backend/app/schemas.py`, `ar-vr/backend/app/main.py`,
  `ar-vr/frontend/src/lib/lunaChat.ts`, `ar-vr/frontend/src/pages/SimplePages.tsx`,
  `ar-vr/tests/conftest.py`, `ar-vr/tests/test_luna_context.py`, `ar-vr/tests/test_luna_memory.py`,
  `ar-vr/tests/test_luna_intent.py`, `ar-vr/tests/test_luna_tools.py`, `ar-vr/tests/test_luna_proactive.py`,
  root `README.md`, `ar-vr/README.md`.
- Tests executed: full backend pytest `296 passed, 8 skipped`; frontend typecheck passed; frontend unit tests
  `160 passed`; frontend production build passed; targeted Playwright Luna chat `2 passed`.
- Known limitations: live WYA/TryOn/VELARIS generation and OpenRouter remain unverified while those services
  are unavailable; standalone OpenRouter Luna provider wiring remains outside the gateway path; proactive
  configuration is not yet persisted across restarts beyond the memory opt-out flag; no headset or measured
  frame-time benchmark was captured.


---
## Roadmap

1. Development continues as one integrated product; recorded N.4–N26 sections are history, not permission to pause at a milestone boundary.
2. Keep CI, the complete backend suite, unit tests, typecheck, production build and browser suites green as implementation continues.
3. Do not claim live WYA, TryOn or VELARIS generation until those services are actually available and exercised.

---

## License

Each component keeps its own licence. WYA is source-available under **PolyForm Strict 1.0.0** (non-commercial, no redistribution, no derivatives); see `WYA-Whats-Your-Aesthetic-main/LICENSE.md`. Check each project's folder before reusing code.
