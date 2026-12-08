# ar-vr — ORVYNE Gateway & Frontend

`ar-vr/` is the integration layer for ORVYNE. It provides a FastAPI gateway, a coordination database, and the unified React/Three.js frontend that connect BATISSE, WYA, TryOn, VELARIS, and Luna into one authenticated product.

The original projects remain independent. This layer coordinates them; it does not merge their databases or business logic.

## What lives here

```text
ar-vr/
├── backend/
│   ├── app/                   # FastAPI app, config, auth, DB models, routes/adapters
│   ├── requirements.txt
│   └── env.example
├── frontend/
│   ├── src/                   # React app, Three.js scene, workspaces, hooks, lib
│   ├── tests/e2e/             # Playwright specs and fixtures
│   └── playwright.config.ts
├── tests/                     # gateway pytest suite
├── scripts/dev_services.py    # managed local startup/status/stop
├── docker-compose.yml         # gateway + frontend + Postgres
└── .dev-runtime/              # local PID/log/runtime files (generated)
```

## Responsibilities

- **Gateway API:** one authenticated surface for downstream services.
- **Coordination DB:** stores ORVYNE users/links and product state (navigation, furniture, inventory, looks, world, avatar, NPC, captures, collections, etc.).
- **Frontend:** BATISSE home, world/street/mall views, station workspaces, Luna HUD, and account flows.
- **Honest adapters:** downstream errors/timeouts/unavailable services are reported explicitly.

## Quick start

### 1) Configure backend

```bash
cd backend
cp env.example .env
```

Minimum local values are already aligned with the default port map. Set a real `INTEGRATION_JWT_SECRET` outside development.

### 2) Start with the managed script

From `ar-vr/`:

```bash
python3 scripts/dev_services.py validate
python3 scripts/dev_services.py start
python3 scripts/dev_services.py status
```

Defaults start `gateway`, `batisse`, and `frontend`. Useful variants:

```bash
python3 scripts/dev_services.py start --all
python3 scripts/dev_services.py start --services gateway,batisse
python3 scripts/dev_services.py stop
```

Behavior notes:
- JSON output for automation.
- Refuses to kill/reuse processes it did not start.
- Port conflicts are reported with details.
- PID records live in `.dev-runtime/pids.json`.
- In development, missing/placeholder secrets and local WYA DB defaults may be injected into `.dev-runtime/`.

### 3) Or start manually

```bash
# gateway
cd backend
python -m pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8001

# frontend
cd ../frontend
npm install
npm run dev -- --host 127.0.0.1
```

Frontend: http://127.0.0.1:5173  
Gateway: http://127.0.0.1:8001 (`/docs`, `/api/health`)

## Port map

| Service | Port |
|---|---:|
| ar-vr gateway | 8001 |
| ar-vr frontend (Vite) | 5173 |
| BATISSE | 9001 |
| WYA | 9002 |
| TryOn | 9003 |
| VELARIS | 9004 |
| Luna standalone (optional) | 8002 |

The gateway defaults in `backend/app/config.py` and `backend/env.example` match this map.

## Main API areas

The gateway exposes FastAPI docs at `/docs`. High-level route groups:

| Area | Examples |
|---|---|
| Meta/Auth | `/api/health`, `/api/auth/register`, `/api/auth/login`, `/api/auth/me`, `/api/auth/logout` |
| BATISSE | `/api/batisse/*` (upload, geometry, scale, export) |
| Home state | `/api/navigation/state`, `/api/furniture/*`, `/api/world/state`, `/api/room/*` |
| WYA wardrobe | `/api/wardrobe*`, `/api/wardrobe/3d/*` |
| TryOn | `/api/tryon/generate`, `/api/tryon/status` |
| VELARIS | `/api/jewellery/*`, `/api/velaris/mesh` |
| Luna | `/api/luna/chat`, `/api/luna/state*`, memory/proactive/tool routes |
| Identity/NPCs | `/api/identity/avatar`, `/api/identity/progress`, `/api/npcs*` |
| Integration | room assignments, looks, collections/captures, inventory/crafting routes |

For the exact current contract, use `/docs` or the route tests in `tests/`.

## Persistence model

The coordination DB is SQLite by default (`DATABASE_URL=sqlite:///./arvr_integration.db`).

It stores integration/product state such as:
- users and downstream link references
- navigation/furniture/inventory/world state
- room assignments, looks, design/collection/capture records
- Luna state, avatar profile/outfit, NPC state, activity events
- garment representation metadata

It does **not** replace downstream project databases. Treat local SQLite files as runtime data.

## Frontend notes

- Vite dev server runs on `5173` with `strictPort`.
- Set `VITE_API_URL` when the gateway is not on `http://127.0.0.1:8001`.
- The 3D scene uses Three.js; the initial app shell is lazy-loaded.
- Playwright tests are under `frontend/tests/e2e/` and are configured by `frontend/playwright.config.ts`.

## Tests

From `ar-vr/`:

```bash
PYTHONPATH=backend python3 -m pytest -q
```

From `ar-vr/frontend/`:

```bash
npm run typecheck
npm test
npm run build
PLAYWRIGHT_CHANNEL=chrome npx playwright test --workers=2
```

Notes:
- Vitest covers `src/**/*.test.ts`.
- Playwright expects gateway/BATISSE availability depending on the spec; use `--workers=2` for stability in constrained environments.
- Many E2E tests use gateway stubs/fixtures; they validate integration behavior, not live model quality.

## Docker

`docker-compose.yml` starts:
- Postgres
- gateway (FastAPI/uvicorn)
- frontend (Nginx serving the built app)

It does not start BATISSE/WYA/TryOn/VELARIS. Provide:

```bash
POSTGRES_PASSWORD=...
INTEGRATION_JWT_SECRET=...
```

Then run `docker compose up --build`.

## Known limitations

- Live wardrobe/try-on/jewellery generation requires reachable downstream services.
- `/api/health` can return `degraded` when optional downstream services are unavailable; this is expected.
- Some historical verification/boundary sections previously lived in this README; for current behavior rely on code, tests, and `/docs`.
- Real-time multiplayer is not implemented.

## Related docs

- Root overview: [`../README.md`](../README.md)
- Backend env template: [`backend/env.example`](backend/env.example)
- CI workflow: [`../.github/workflows/ci.yml`](../.github/workflows/ci.yml)
