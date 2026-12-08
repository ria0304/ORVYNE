<div align="center">

# ORVYNE

**A personal virtual world built around your own home.**

[![GitHub](https://img.shields.io/badge/GitHub-ORVYNE-black?style=flat-square&logo=github)](https://github.com/ria0304/ORVYNE)
<img src="https://img.shields.io/badge/Frontend-React%2019%20%2B%20TypeScript-blue?style=flat-square&logo=react" />
<img src="https://img.shields.io/badge/Backend-FastAPI-green?style=flat-square&logo=fastapi" />
<img src="https://img.shields.io/badge/3D-Three.js-orange?style=flat-square&logo=three.js" />
<img src="https://img.shields.io/badge/Coordination-SQLite-lightgrey?style=flat-square&logo=sqlite" />

</div>

ORVYNE turns a real floor plan into a walkable 3D home and connects that home to wardrobe, try-on, jewellery, and Luna assistant workflows. The repository is a monorepo of independent projects; **`ar-vr/`** is the integration gateway and unified frontend that coordinates them behind one ORVYNE account.

> **Status:** in active development. Core home/world flows, gateway auth, station workspaces, and gateway-stubbed browser coverage are in place. Live downstream generation depends on the corresponding services being available and configured.

## What ORVYNE includes

- **BATISSE** (`batisse/`) — floor plan to validated room geometry.
- **WYA** (`WYA-Whats-Your-Aesthetic-main/`) — wardrobe intelligence and Luna chat backend used by the gateway.
- **TryOn** (`TryOn-main/`) — image-based virtual fitting previews.
- **VELARIS** (`Velaris-From-Inspiration-to-Jewellery-Design-main/`) — jewellery design/trends and GLB mesh generation.
- **Luna Stylist** (`luna-stylist-main/`) — standalone Luna project (optional; gateway Luna chat uses WYA's Luna router).
- **ar-vr** (`ar-vr/`) — FastAPI gateway, coordination DB, React/Three.js frontend, tests, and local dev scripts.

## Architecture

```mermaid
flowchart LR
    UI["Browser<br/>ar-vr/frontend"] --> GW["Gateway<br/>ar-vr/backend :8001"]
    GW --> B["BATISSE :9001"]
    GW --> W["WYA :9002"]
    GW --> T["TryOn :9003"]
    GW --> V["VELARIS :9004"]
    GW --> DB["Coordination DB<br/>arvr_integration.db"]
```

Design principles:
- **Independent services.** Each project keeps its own API, storage, and business logic.
- **One user boundary.** ORVYNE JWT identity scopes gateway state; downstream credentials are linked/coordinated through the gateway.
- **Honest integration.** Downstream failures are surfaced as errors; missing previews/meshes are not faked.

## Current capabilities

- ORVYNE account register/login/session restore/logout and per-service health reporting.
- BATISSE floor-plan upload/scale/geometry and a walkable 3D home with room polygons, wall collision, openings, doors/windows, and furniture placement.
- Inventory, room assignments, complete looks, gallery captures, and personal-space snapshots persisted in the gateway coordination DB.
- Wardrobe (WYA), fitting room (TryOn), and jewellery display (VELARIS) workspaces routed through authenticated gateway endpoints.
- Luna HUD/chat state with explicit mock/live mode handling.
- Simulated world state (time/season/weather/wind), scheduled NPC inhabitants, crafting/resource loop, and avatar/outfit persistence.
- Automated coverage: gateway pytest suite, frontend unit tests, Playwright E2E specs, and a GitHub Actions workflow (`.github/workflows/ci.yml`).

Gateway-stubbed tests prove routing, state, and error handling. They do not prove live WYA/TryOn/VELARIS generation.

## Repository layout

```text
ORVYNE/
├── ar-vr/                                         # gateway + unified frontend (start here)
├── batisse/                                       # floor plan -> 3D geometry service
├── WYA-Whats-Your-Aesthetic-main/                 # wardrobe/Luna backend
├── TryOn-main/                                    # virtual try-on service
├── Velaris-From-Inspiration-to-Jewellery-Design-main/  # jewellery service
├── luna-stylist-main/                             # standalone Luna project
└── .github/workflows/ci.yml                       # CI
```

## Quick start (local)

### Prerequisites

- Python 3.12+ (3.9+ may work for individual services; CI uses 3.12)
- Node.js 22+
- BATISSE for home geometry; WYA/TryOn/VELARIS only for the flows you want to exercise live

### Option A — managed dev script (recommended)

From `ar-vr/`:

```bash
python3 scripts/dev_services.py validate
python3 scripts/dev_services.py start            # gateway + batisse + frontend
python3 scripts/dev_services.py status
python3 scripts/dev_services.py stop
```

Useful variants:

```bash
python3 scripts/dev_services.py start --all
python3 scripts/dev_services.py start --services gateway,batisse
python3 scripts/dev_services.py status --services wya,tryon,velaris
```

The script prints JSON, refuses to kill processes it did not start, and stores PID records in `ar-vr/.dev-runtime/`. In development it can inject local dev secrets/WYA DB defaults when values are missing or placeholders; explicit env values win.

### Option B — run services manually

Copy gateway env:

```bash
cd ar-vr/backend
cp env.example .env
```

Start services (separate terminals):

```bash
# BATISSE (required for floor-plan geometry)
cd batisse/backend && uvicorn app.main:app --reload --port 9001

# Gateway
cd ar-vr/backend && uvicorn app.main:app --reload --port 8001

# Frontend
cd ar-vr/frontend && npm install && npm run dev -- --host 127.0.0.1
```

Optional downstream services:

```bash
cd WYA-Whats-Your-Aesthetic-main && uvicorn main:app --reload --port 9002
cd TryOn-main/backend && uvicorn main:app --reload --port 9003
cd Velaris-From-Inspiration-to-Jewellery-Design-main && uvicorn main:app --reload --port 9004
```

Open:
- Frontend: http://127.0.0.1:5173
- Gateway API docs: http://127.0.0.1:8001/docs
- Health: http://127.0.0.1:8001/api/health

### Option C — Docker Compose (gateway + frontend + Postgres)

From `ar-vr/`:

```bash
export POSTGRES_PASSWORD='change-me'
export INTEGRATION_JWT_SECRET='replace-with-a-long-random-secret-at-least-32-chars'
docker compose up --build
```

This starts Postgres, the gateway, and the frontend container. BATISSE/WYA/TryOn/VELARIS are still external services by default (`host.docker.internal` URLs can be overridden via env).

## Port map

| Service | Default port | Notes |
|---|---:|---|
| ar-vr frontend (Vite) | 5173 | `strictPort: true` |
| ar-vr gateway | 8001 | FastAPI |
| BATISSE | 9001 | required for geometry |
| WYA | 9002 | wardrobe + Luna chat provider |
| TryOn | 9003 | try-on previews |
| VELARIS | 9004 | jewellery design/mesh |
| Luna standalone | 8002 | optional, not required by gateway |

## Configuration

The gateway reads `ar-vr/backend/.env` (see [`ar-vr/backend/env.example`](ar-vr/backend/env.example)).

Key settings:

```env
BATISSE_BASE_URL=http://127.0.0.1:9001
WYA_BASE_URL=http://127.0.0.1:9002
TRYON_BASE_URL=http://127.0.0.1:9003
VELARIS_BASE_URL=http://127.0.0.1:9004
INTEGRATION_JWT_SECRET=replace-with-a-long-random-local-development-secret
DATABASE_URL=sqlite:///./arvr_integration.db
CORS_ORIGINS=http://localhost:2000,http://127.0.0.1:2000,http://localhost:5173,http://127.0.0.1:5173
LUNA_CHAT_MODE=live   # or mock
```

Notes:
- Outside development, `INTEGRATION_JWT_SECRET` must be a real high-entropy secret.
- `DATABASE_URL` is relative to the gateway launch directory unless absolute.
- Frontend uses `VITE_API_URL` when the gateway is not at `http://127.0.0.1:8001`.

## Tests

Gateway (from `ar-vr/`):

```bash
PYTHONPATH=backend python3 -m pytest -q
```

Frontend (from `ar-vr/frontend/`):

```bash
npm run typecheck
npm test
npm run build
```

Playwright (from `ar-vr/frontend/`, with gateway/BATISSE reachable as required):

```bash
PLAYWRIGHT_CHANNEL=chrome npx playwright test --workers=2
```

CI runs gateway pytest, frontend typecheck/unit/build, and docker-compose validation on pushes/PRs to `main` (see `.github/workflows/ci.yml`).

## Persistence and local data

- `ar-vr` uses a coordination SQLite DB (`arvr_integration.db` by default) for users, links, navigation, furniture, inventory, looks, world/avatar/NPC state, and related metadata.
- Downstream projects keep their own databases/storage.
- SQLite files are local runtime data. Do not delete them as "build output" unless you intentionally want a reset.

## Known limitations

- **Live downstream dependencies.** WYA/TryOn/VELARIS features require those services to be running and configured; health may report `degraded` when optional services are down.
- **Stubbed vs live verification.** Browser/gateway tests cover integration behavior with stubs/mocks in many cases; live generation quality is not guaranteed by those tests.
- **Luna behavior.** Luna chat is explicitly mock or live depending on config/provider availability; autonomous behavior is limited.
- **World scope.** The city/mall/street are still evolving; not every visual location has a fully interactive interior workflow.
- **Avatar realism.** Avatar generation is parametric/photo-derived, not photogrammetry.
- **No real-time multiplayer.** NPCs are scheduled simulations.

## Roadmap

1. Re-run and record a clean full regression with live WYA/TryOn/VELARIS where available.
2. Deepen fashion-street/mall interactivity and connect shop UI to catalog/checkout flows.
3. Improve avatar fidelity and consistency across home/street/mall/TryOn.
4. Expand Luna proactive/navigation behavior with clear safety and source labeling.
5. Evaluate opt-in shared presence/multiplayer with privacy controls.

## License

This repository contains multiple components with their own licenses/terms. Check each project directory before reuse. In particular, WYA is source-available under PolyForm Strict 1.0.0 (see `WYA-Whats-Your-Aesthetic-main/LICENSE.md`).
