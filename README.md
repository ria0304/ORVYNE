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

### Orvyne Galleria (multi-floor mall) and the journey
- A three-storey walkable mall sits in the reserved city block directly south of the district (entrance faces the district). It has a glazed atrium with skylight, a fountain, animated escalators, railings and 18 shops across three floors.
- Floors are real walkable surfaces: `PlayerOptions.groundHeight` lets the player stand on slabs and walk ramps; colliders can carry `yMin`/`yMax` so railings and escalator skirts only apply on the right floor. Walk the east escalator up to Level 1 and the west escalator to Level 2; walk the same ramps back down.
- Three shops are wired to real stations on their own floor: **TryOn Fitting Rooms** (ground, `fitting-room`), **WYA Style Floor** (Level 1, `wardrobe`) and **VELARIS Boutique** (Level 2, `display case`). The `E` prompt only appears on the matching floor. The other 15 shops are scenery and their signs say "Display only"; there is no stock, pricing or checkout.
- The cruiser cannot drive into the mall. Entering the mall records a deduplicated server-side `venue_visited` event (`mall-galleria`).
- **Journey bar** (walk mode): Home → Style → Shop → Discover → Drive → Belong. Each stage completes only from a real action (walking at home, opening a wardrobe/fitting-room station, entering the mall, visiting VELARIS, riding the cruiser, talking to a neighbour). Completion is stored in this browser per ORVYNE user id (`localStorage`), not in the database, so it is not synced across devices.
- Key files: `src/lib/mall.ts`, `src/lib/journey.ts`, `src/components/JourneyBar.tsx`; tests in `mall.test.ts`, `journey.test.ts`, `player.test.ts`; browser journey in `tests/e2e/mall.spec.ts` (not run in this environment).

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

## License

Each component keeps its own licence. WYA is source-available under **PolyForm Strict 1.0.0** (non-commercial, no redistribution, no derivatives); see `WYA-Whats-Your-Aesthetic-main/LICENSE.md`. Check each project's folder before reusing code.
