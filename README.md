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

> **Current state.** IN PROGRESS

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

Verified by the automated suites below (gateway-stubbed where noted):

- **Account and gateway:** one ORVYNE login, JWT auth, request correlation IDs, health probe with per-service readiness.
- **Home:** floor plan upload, BATISSE geometry, walkable 3D rooms, doors and windows with persisted state, furniture placement and restore.
- **Fashion street and city:** procedural city blocks with boutique frontages, neon signs, awnings, lit windows with mannequins and campaign billboards (`city.ts`, `district.ts`, `fashionStreet.ts`, `streetShops.ts`).
- **Galleria mall:** three-storey walkable mall with atrium, walkable escalators and shops on every floor. Wired station shops include TryOn Fitting Rooms and VELARIS/Gem & Stone display cases; WYA has no public storefront and stays in each user's home.
- **Avatar:** per-user persistent avatar built from a photo-derived parametric spec, with clothing and jewellery persistence.
- **Luna:** companion that follows and responds, with memory, proactive prompts and tools. Chat is explicitly labelled mock or live.
- **World:** simulated time, season, wind and weather, scheduled NPC inhabitants, vehicles, resource collection, crafting and progression.
- **Stations:** wardrobe, TryOn, VELARIS and gallery captures, each routed through the gateway.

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

## Execution checkpoint

- **Status:** IN PROGRESS. The integrated home, wardrobe, fitting room, jewellery and Luna journeys work. The open items are listed under [Known limitations](#known-limitations).
- **Last full regression:** gateway 225 passed, 8 skipped; frontend 101 unit tests passed; Playwright 113 of 118 passed, 5 skipped (WYA unavailable).
- **Next gate:** all five skipped tests running with WYA live, and CI re-enabled, before the tree is called ready.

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

| Area | Current state |
|---|---|
| Fashion street | Procedural and decorative. It does not yet feel like a fully explorable GTA-style city: shop content is mostly facades. |
| Mall | Only three shops have working interiors. The other 15 now have a tested stock, price, cart and checkout model (`mallCatalog.ts`, in-world credits), but it is not yet wired into the 3D shop UI. Escalators are walkable ramps, not conveyors. |
| Avatar realism | The avatar is derived from silhouette and colour analysis of a photo and rendered as parametric geometry. It is not photogrammetry or a learned single-image reconstruction, and unseen sides are procedural. |
| Live services | Gateway-stubbed tests prove routing, state and error handling only. They do not prove live WYA, TryOn or VELARIS generation. Live probes need `ORVYNE_LIVE_SMOKE=1` plus credentials. |
| Luna | Follows, chats and remembers, but behaviour is reactive. Autonomous routines are limited. Mock mode returns fixtures. |
| Multiplayer | There is no real-time shared world. NPC inhabitants are scheduled simulations, not other users. |
| Verification | Last full Playwright run: 113 of 118 passed, 5 skipped because WYA was unavailable. Downstream health was degraded and CI is disabled locally. |

---

## Roadmap

1. **Verification first:** re-enable CI, run the full Playwright suite with WYA, TryOn and VELARIS live, and record live-generation results separately from stubbed ones.
2. **Fashion street:** enterable shops, street-level crowds and traffic, landmarks and districts so the neighbourhood works as a city rather than a corridor to the home.
3. **Mall:** wire `mallCatalog.ts` into the shop UI and the fitting-room to checkout journey.
4. **Avatar:** improve photo-to-avatar fidelity and keep one consistent avatar across home, street, mall and TryOn.
5. **Luna:** autonomous routines, richer proactive behaviour and navigation help in the world.
6. **Shared world:** presence sync and live interaction between users over WebSockets, with per-user privacy controls.

---

## License

Each component keeps its own licence. WYA is source-available under **PolyForm Strict 1.0.0** (non-commercial, no redistribution, no derivatives); see `WYA-Whats-Your-Aesthetic-main/LICENSE.md`. Check each project's folder before reusing code.
