<div align="center">

# ORVYNE

**A personal virtual world built around your own home.**

[![GitHub](https://img.shields.io/badge/GitHub-ORVYNE-black?style=flat-square&logo=github)](https://github.com/ria0304/ORVYNE)
<img src="https://img.shields.io/badge/Frontend-React%2019%20%2B%20TypeScript-blue?style=flat-square&logo=react" />
<img src="https://img.shields.io/badge/Backend-FastAPI-green?style=flat-square&logo=fastapi" />
<img src="https://img.shields.io/badge/3D-Three.js-orange?style=flat-square&logo=three.js" />
<img src="https://img.shields.io/badge/Coordination-SQLite%20%7C%20Postgres-lightgrey?style=flat-square&logo=postgresql" />
<a href="https://github.com/ria0304/ORVYNE/actions/workflows/ci.yml"><img src="https://github.com/ria0304/ORVYNE/actions/workflows/ci.yml/badge.svg" alt="ORVYNE CI" /></a>
<img src="https://img.shields.io/badge/Status-Active%20Development-orange?style=flat-square" />

</div>

ORVYNE turns a real floor plan into a walkable 3D home and connects that home to your wardrobe, virtual try-on, jewellery design, and Luna — an AI companion who lives in the world with you. One ORVYNE account carries you from "my floor plan" to "my wardrobe on my avatar in my home, on my street, in my city".

> **Status: Active development.** Implementation status and test results live in [`report/ORVYNE_IMPLEMENTATION_STATUS.md`](report/ORVYNE_IMPLEMENTATION_STATUS.md).

## What is ORVYNE?

**ORVYNE is a personal virtual world that starts from your real home.** You upload a floor plan, and ORVYNE converts it into a walkable 3D version of your space. Around that home it builds a fashion-and-lifestyle universe: your wardrobe, a fitting room, a jewellery studio, a living street and city to explore, and **Luna**, an AI assistant who accompanies you everywhere in the world.

It is not one app. It is **six independent projects coordinated by one gateway** (`ar-vr/`), so a single account spans planning, dressing, designing, socialising and creating.

### The idea in one journey

| Step | You do | ORVYNE uses |
|---|---|---|
| 1 | Sign up and upload a floor plan | Gateway auth + **BATISSE** |
| 2 | Walk through your generated 3D home | React / Three.js frontend |
| 3 | Fill your wardrobe and get outfit suggestions | **WYA** |
| 4 | Preview garments on a mannequin or avatar | **TryOn** |
| 5 | Design and display jewellery | **VELARIS** |
| 6 | Ask for help, navigation or styling advice | **Luna** |
| 7 | Explore the city, craft, meet friends | World simulation, NPCs, social layer |
| 8 | Read — and live — your life story | **Book of Fate**: your journey narrated as an open book whose chapters turn only when you actually live them |

### The world you live in

- **Your home** — generated from your floor plan, furnished by you, with paint, floors and lighting you control. It persists, down to where you parked and what time of day it is.
- **Your street and city** — one continuous walkable world: the Lane outside your door connects to avenues of shops, studios and venues you step into through their doors without loading screens. Neighbours keep schedules, remember your outfits, and talk back.
- **Your avatar** — one saved body (shaped by you or derived from a photo) and outfit, drawn identically at home, on the street, in try-on, and to other players — who always see the real, server-resolved version.
- **Your wardrobe & looks** — garments hang in your 3D wardrobe, combine into saved looks, and follow you everywhere. One ownership record behind mall, thrift, marketplace, rewards and crafting keeps "what you own" truthful, wherever you bought it.
- **Fashion systems** — virtual fitting with cloth-aware previews, a jewellery workshop, outfit scoring, a style passport, colour-season palettes, thrift markets, magazine covers, dance floors and costume challenges.
- **Luna** — a companion who follows you through doors, remembers, speaks (text always, voice where supported), navigates you across the city, dresses with you in mind, and briefs you each morning.
- **Social & creative life** — friends, home visits (visitors or trusted collaborators), communities, careers, shared activities, gifts and trades, a marketplace for resident creations, and a real-time collaborative world editor (ORVYNE Studio) — all inside one continuous presence.
- **A life being lived** — seasonal missions with cinematic reveals, a Lane clock anchored on the server, weather, festivals, pets, your own cruiser to drive (parked where you left it, shared with passengers when others ride along), and the Book of Fate writing your story from what you actually do.

### Who it is for

- **Fashion and interior enthusiasts** who want to plan outfits and spaces in one place.
- **Developers** studying how to integrate several independent services (computer vision, generative design, LLM assistant, 3D) behind one authenticated product.

### What makes it different

- **Your own home is the starting point,** not a generic lobby.
- **Services stay independent.** Each project keeps its own API, database and logic; the gateway coordinates and does not merge them.
- **Honest integration.** If a downstream service is down or has no result, ORVYNE shows the error; it does not fake previews or meshes.

---

## What ORVYNE includes

- **BATISSE** (`batisse/`) — floor plan to validated room geometry, with room editing (add/remove/resize/connect).
- **WYA** (`WYA-Whats-Your-Aesthetic-main/`) — wardrobe intelligence and Luna chat backend used by the gateway.
- **TryOn** (`TryOn-main/`) — image-based virtual fitting previews.
- **VELARIS** (`Velaris-From-Inspiration-to-Jewellery-Design-main/`) — jewellery design/trends and GLB mesh generation.
- **Luna Stylist** (`luna-stylist-main/`) — standalone Luna project (optional; gateway Luna chat uses WYA's Luna router).
- **ar-vr** (`ar-vr/`) — FastAPI gateway, coordination DB, React/Three.js frontend, tests, and local dev scripts.

---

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
- **One user boundary.** ORVYNE JWT identity scopes gateway state; downstream credentials are linked/coordinated through the gateway. The browser only ever talks to the gateway, never directly to a downstream service.
- **Honest integration.** Downstream failures are surfaced as errors; missing previews/meshes are not faked.
- **One ownership record.** The gateway's unified inventory decides who owns what — purchases, scans, thrift, marketplace, gifts/trades, rewards and crafted items all mirror into it transactionally, with a read-only reconciliation audit against the legacy records it replaced.
- **Server-resolved identity.** Avatars, presence, vehicles and activity rewards are decided on the gateway from durable records — clients render them, they don't assert them.

---

## Repository layout

```text
ORVYNE/
├── ar-vr/                                         # gateway + unified frontend (start here)
├── batisse/                                       # floor plan -> 3D geometry service
├── WYA-Whats-Your-Aesthetic-main/                 # wardrobe/Luna backend
├── TryOn-main/                                    # virtual try-on service
├── Velaris-From-Inspiration-to-Jewellery-Design-main/  # jewellery service
├── luna-stylist-main/                             # standalone Luna project
├── report/                                        # project documentation & status (see report/DOCUMENTS_INDEX.md)
└── .github/workflows/ci.yml                       # CI
```

---

## Quick start (local)

### Prerequisites

- Python 3.12+ (3.9+ may work for individual services; CI uses 3.12)
- Node.js 22+
- BATISSE for home geometry; WYA/TryOn/VELARIS only for the flows you want to exercise live

### Run the game

```bash
# gateway (from ar-vr/)
PYTHONPATH=backend python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8001
# frontend (from ar-vr/frontend/)
npm run dev
```

**Controls:** WASD/arrows move · drag look · Shift sprint · Space jump · C crouch ·
E interact/talk · V first-person · P photo mode (drag aim, WASD pan, wheel zoom) ·
✦ button = emote wheel (wave/twirl/pose/dance/sit) · Tab/L sidebar ·
gamepad: left stick move, right stick look, bottom button interact, RT sprint ·
touch: on-screen pad on phones. Press F9 in-game for live renderer stats.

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

---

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

---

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

---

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

Test status, coverage notes and known failures are recorded in
[`report/ORVYNE_IMPLEMENTATION_STATUS.md`](report/ORVYNE_IMPLEMENTATION_STATUS.md).

---

## CI/CD

**CI is live; CD is planned.**

Workflow: [`.github/workflows/ci.yml`](.github/workflows/ci.yml). Triggers on every push and pull request to `main`.

| Job | Runs in | What it checks |
|---|---|---|
| `backend-tests` | `ar-vr/` | Gateway pytest (with a real Redis service for the presence contract suites) |
| `frontend-checks` | `ar-vr/frontend/` | `tsc`, unit tests, production build |
| `docker-build-and-smoke` | `ar-vr/` | Docker build, compose stack, gateway health |
| `playwright-e2e` | `ar-vr/` | Browser E2E against locally started services |

There is no automated deployment for ORVYNE as a whole yet; image publishing and staged deploys are planned work.

---

## Persistence and local data

- `ar-vr` uses a coordination SQLite DB (`arvr_integration.db` by default) for users, links, navigation, furniture, inventory, looks, world/avatar/NPC state, and related metadata.
- Downstream projects keep their own databases/storage.
- SQLite files are local runtime data. Do not delete them as "build output" unless you intentionally want a reset.

---

## Known limitations

- **Live downstream dependencies.** WYA/TryOn/VELARIS features require those services to be running and configured; health may report `degraded` when optional services are down.
- **Stubbed vs live verification.** Browser/gateway tests cover integration behavior with stubs/mocks in many cases; live generation quality is not guaranteed by those tests.
- **Luna behavior.** Luna chat is explicitly mock or live depending on config/provider availability; live model quality is unverified.
- **World scope.** The street stays rendered while you step into venues, but only the nearest interior is built at a time; lavish dressing of every lot simultaneously is future work.
- **Avatar realism.** Avatar generation is parametric/photo-derived, not photogrammetry; trained reconstruction is an optional upgrade over the operational avatar.
- **Partial multiplayer.** Presence is DB/transports over the outbox (Redis optional); not every scene syncs movement seamlessly.
- **External model features.** VELARIS trained classifiers, photoreal avatar reconstruction, live providers and Redis are optional upgrades over operational local paths.

---

## Roadmap

- Deepen city life: shopper/staff routines crossing venues, richer lots and skyline dressing.
- Deepen NPC routines and conversations; give Luna more object/NPC-specific actions in every location.
- Improve photo-derived avatar reconstruction and garment fit.
- Finish CD: image publishing, E2E in CI, staging/production deploys.
- Re-run and record a clean full regression with live downstream services where available.

---

## License

This repository contains multiple components with their own licenses/terms. Check each project directory before reuse. In particular, WYA is source-available under PolyForm Strict 1.0.0 (see `report/WYA-Whats-Your-Aesthetic-main/LICENSE.md`). Project documentation (everything except the `README.md` files, which stay with their projects) lives under `report/` — see `report/DOCUMENTS_INDEX.md`.
