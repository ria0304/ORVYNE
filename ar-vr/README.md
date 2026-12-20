# ar-vr — ORVYNE Gateway & Frontend

`ar-vr/` is the integration layer for ORVYNE. It provides a FastAPI gateway, a coordination database, and the unified React/Three.js frontend that connect BATISSE, WYA, TryOn, VELARIS, and Luna into one authenticated product.

The original projects remain independent. This layer coordinates them; it does not merge their databases or business logic. The product overview — what ORVYNE is and how the world is meant to feel — lives in the [root README](../README.md); this file is the integration-layer reference.

> **Status: Active development.** Implementation status and test results live in [`../report/ORVYNE_IMPLEMENTATION_STATUS.md`](../report/ORVYNE_IMPLEMENTATION_STATUS.md).

## What lives here

```text
ar-vr/
├── backend/
│   ├── app/                   # FastAPI gateway: auth, models, routes, services, adapters
│   ├── requirements.txt
│   └── env.example
├── frontend/
│   ├── src/                   # React app, Three.js game client (src/game/), workspaces, hooks, lib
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
- **Frontend:** the playable game client (home, street, city venues), station workspaces, Luna HUD, and account flows.
- **Honest adapters:** downstream errors/timeouts/unavailable services are reported explicitly.
- **One ownership record:** a unified inventory decides who owns what across mall, wardrobe scans, thrift, marketplace, gifts/trades, rewards and crafting, with a read-only reconciliation audit against the legacy records it replaced.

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

The canonical port table lives in the [root README](../README.md#port-map). Gateway defaults in `backend/app/config.py` and `backend/env.example` match it.

## Main API areas

The gateway exposes FastAPI docs at `/docs`. High-level route groups:

| Area | Examples |
|---|---|
| Meta/Auth | `/api/health`, `/api/auth/register`, `/api/auth/login`, `/api/auth/me`, `/api/auth/logout` |
| BATISSE | `/api/batisse/*` (upload, geometry, room add/remove/resize/connect, export) |
| Home state | `/api/navigation/state`, `/api/furniture/*`, `/api/world/state`, `/api/room/*` |
| WYA wardrobe | `/api/wardrobe*`, `/api/wardrobe/3d/*` |
| TryOn | `/api/tryon/generate`, `/api/tryon/status` |
| VELARIS | `/api/jewellery/*`, `/api/velaris/mesh` |
| Luna | `/api/luna/chat`, `/api/luna/state*`, memory/proactive/tool routes |
| Identity/NPCs | `/api/identity/avatar`, `/api/identity/outfit`, `/api/identity/appearance`, `/api/identity/progress`, `/api/npcs*` |
| Social/presence | friends, home visits/invites, communities, presence socket, shared activities |
| Integration | room assignments, looks, collections/captures, inventory/crafting routes, `/api/inventory/reconciliation` |

For the exact current contract, use `/docs` or the route tests in `tests/`.

## Persistence model

The coordination DB is SQLite by default (`DATABASE_URL=sqlite:///./arvr_integration.db`).

It stores integration/product state such as:
- users and downstream link references
- navigation/furniture/inventory/world state
- room assignments, looks, design/collection/capture records
- Luna state, avatar profile/outfit, NPC state, activity events
- garment representation metadata
- cross-process presence sessions, activities and the event outbox

It does **not** replace downstream project databases. Treat local SQLite files as runtime data.

### Distributed presence

When more than one gateway process serves the world, give each process a stable
`ORVYNE_INSTANCE_ID` and, on multi-worker hosts, a unique `ORVYNE_DELIVERY_ID`
per consumer. The delivery journal is keyed by that identity, so a restart
resumes its cursor instead of skipping the backlog produced while it was down.
The event outbox and its acknowledgements always live in the coordination
database; Redis, when configured, is only the optional lower-latency session
transport, so a broker outage cannot lose or renumber events.

## Frontend notes

- Vite dev server runs on `5173` with `strictPort`.
- Set `VITE_API_URL` when the gateway is not on `http://127.0.0.1:8001`.
- The 3D scene uses Three.js; the initial app shell is lazy-loaded.
- The playable game client lives in `frontend/src/game/` (`OrvyneGame.tsx` mounts `world/WorldCanvas.tsx` once for every screen); controls and settings are described in the root README's quick start.
- Playwright tests are under `frontend/tests/e2e/` and are configured by `frontend/playwright.config.ts` (full suite) and `frontend/playwright.smoke.config.ts` (pull-request subset).

## Progression (Lifestyle Mastery)

ORVYNE tracks mastery across five pillars, earning XP for real activity and unlocking titles and cosmetics along the way:

| Pillar | Focus |
|---|---|
| **Architect** | BATISSE home design — building, rooms, furniture, harmony |
| **Stylist** | TryOn & wardrobe — syncing, scanning, scoring, trying on, saving looks |
| **Jeweller** | VELARIS jewellery design — designing, meshing, displaying |
| **Artisan** | Crafting & resources — gathering, crafting, saving spaces |
| **Companion** | Luna & NPCs — conversations, chats, captures, memories |

Progress is private activity history plus creativity progression, served authenticated at `GET /api/identity/progress`. Reward-bearing actions award XP through `progression_service` with material-derived dedupe keys, so retries and no-op replays cannot farm XP while genuinely new actions still earn.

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
# pull-request smoke subset
PLAYWRIGHT_CHANNEL=chrome npx playwright test --config=playwright.smoke.config.ts
```

Notes:
- Vitest covers `src/**/*.test.ts(x)`.
- Playwright expects gateway/BATISSE availability depending on the spec; use `--workers=2` for stability in constrained environments.
- Many E2E tests use gateway stubs/fixtures; they validate integration behavior, not live model quality.

Test status and known failures are tracked in [`../report/ORVYNE_IMPLEMENTATION_STATUS.md`](../report/ORVYNE_IMPLEMENTATION_STATUS.md).

## Docker

`docker-compose.yml` starts Postgres, the gateway and the built frontend; BATISSE/WYA/TryOn/VELARIS stay external. See [Option C in the root README](../README.md#option-c--docker-compose-gateway--frontend--postgres) for the required environment variables and command.

## Known limitations

- Live wardrobe/try-on/jewellery generation requires reachable downstream services.
- `/api/health` can return `degraded` when optional downstream services are unavailable; this is expected.
- Multiplayer is partial: presence, friends, visits, chat/emotes, shared activities, shared-layout roles, venue-scoped chat/emotes/activities, remote avatars/Luna/pets/vehicles and conflict-safe real-time shared editing work; full movement sync between every scene remains incomplete. Presence runs on the database outbox locally (verified); the Redis transport is verified only via CI's broker service.
- Avatar generation is parametric/photo-derived, not photogrammetry; trained reconstruction is an optional upgrade.
- VELARIS trained classifiers, photoreal avatar reconstruction and live providers are optional upgrades; local/deterministic paths report honestly rather than faking results.

## Related docs

- Root overview: [`../README.md`](../README.md)
- Implementation status: [`../report/ORVYNE_IMPLEMENTATION_STATUS.md`](../report/ORVYNE_IMPLEMENTATION_STATUS.md)
- Backend env template: [`backend/env.example`](backend/env.example)
- CI workflow: [`../.github/workflows/ci.yml`](../.github/workflows/ci.yml)
