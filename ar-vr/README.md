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

Latest verified local run (2026-12-12): gateway **571 passed, 9 skipped**; frontend **542 passed in 76 files**; typecheck and production build passed; targeted Playwright for wardrobe hangers, venue coverage and venue studio **9 passed, 5 skipped**; looks-sync browser test **1 passed**; venue presence and collaborative studio sync **2 passed**; three-visitor venue render baseline **1 passed** (~54-60 fps (three clients)).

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
- Multiplayer is partial: presence, friends, visits, chat/emotes, shared activities, shared-layout roles, venue-scoped chat/emotes/activities, remote avatars/Luna/pets and conflict-safe near-real-time shared editing work; cursor-level co-editing, whole-world performance and full movement sync remain incomplete. Redis is optional; the database outbox is verified.
- All 24 catalogue destinations have explorable 3D interiors with ambient NPC dialogue; WYA, TryOn, VELARIS and Luna open through physical in-world service doors. The wider city/mall/street continues to expand.
- VELARIS trained classifiers, photoreal avatar reconstruction, live providers and Redis are optional upgrades; local/deterministic paths report honestly rather than faking results.



## Lifestyle Mastery & Rewards

ORVYNE features a unified five-pillar progression system that tracks your experience across all sub-projects. Earn XP for activities in each pillar and level up to unlock titles and cosmetics.

### Five Pillars

| Pillar | Focus | Key Activities | XP |
|--------|-------|---------------|----|
| **Architect** | BATISSE home design | Home built, room discovered, room function assigned, room harmony tier, furniture placed | 30, 10, 5, 10, 5 |
| **Stylist** | TryOn & WYA wardrobe | Wardrobe synced, fabric scanned, outfit scored, try-on generated, look saved | 15, 8, 8, 15, 20 |
| **Jeweller** | VELARIS jewelry design | Design generated, mesh generated, jewellery displayed | 12, 15, 10 |
| **Artisan** | Crafting & resources | Resource collected, item crafted, space saved | 1, 12, 15 |
| **Companion** | Luna & NPCs | NPC conversation, Luna chat, Luna docked, capture saved, memory framed | 8, 6, 8, 10, 8 |

### Progression Mechanics

- **XP Thresholds**: Level up every 300 XP (global); each pillar has its own level curve
- **Titles**: Unlock at milestones (Novemeter → Home Architect → Personal Stylist → Master Jeweller → Artisan Maker → Kindred Spirit → Cozy Curator → Curator of ORVYNE)
- **Cosmetics**: Unlock avatar items, decorative lamps, and other visual rewards
- **Cross-Pillar Synergy**: Certain actions grant bonus XP in related pillars (e.g., saving a look with jewellery grants +10 jeweller XP)

### API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/user/progression?user_id=` | GET | Fetch your mastery progress: global level, pillar XP, unlocked titles/cosmetics |
| `/api/progression/award` | POST | Award XP: `{user_id, pillar, xp, source_kind, detail?, dedupe_key?}` |

### Quick Start

XP is awarded automatically when you use the system:

- **TryOn**: Generating a try-on preview awards 15 Stylist XP
- **Velaris**: Generating a 3D mesh awards 12 Jeweller XP (plus 15 for mesh generation)
- **WYA**: Scanning fabric awards 8 Stylist XP; scoring outfits awards 8 Stylist XP
- **Batisse**: Creating a home project awards 30 Architect XP; assigning room functions awards 5 Architect XP
- **Luna**: Conversations and interactions award Companion XP (tracked internally)

Run `GET /api/health` to check service status, then `GET /api/user/progression?user_id=YOUR_ID` to view your progression.

### Development

The progression system lives in `backend/app/progression_service.py`. Each service adapter (tryon, velaris, wya, batisse) calls `emit_world_event()` to award XP when key actions occur. The frontend displays progression via the `ProgressionHeader` component.


## Playable game build (persistent world)

The game client is `frontend/src/game/` (`OrvyneGame.tsx` mounts
`world/WorldCanvas.tsx` once for every screen). Current state, controls and
test evidence are tracked in [`../report/ar-vr/HANDOFF.md`](../report/ar-vr/HANDOFF.md);
overnight work log and decisions live in `../report/ar-vr/OVERNIGHT_LOG.md`
and `../report/ar-vr/DECISIONS.md`. All non-README project markdown is kept
under `../report/`; this README stays in place.

Quick start for the game only (gateway + frontend; downstream services are
optional — the game degrades honestly when they are down):

```bash
# terminal 1 (from ar-vr/)
PYTHONPATH=backend python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8001
# terminal 2 (from ar-vr/frontend/)
npm run dev        # http://127.0.0.1:5173
npm test           # unit tests
npm run typecheck && npm run build
npx playwright test tests/e2e/game-pack3.spec.ts   # example journey spec
```

Controls: WASD move · drag look · Shift sprint · Space jump · C crouch ·
E interact · V first-person · P photo mode · gamepad/touch supported.
Settings (in-game) covers graphics tiers, audio buses (music/ambience/SFX),
Luna's voice (device voices, opt-in), sound and reduced-motion behaviour.

## Related docs

- Root overview: [`../README.md`](../README.md)
- Backend env template: [`backend/env.example`](backend/env.example)
- CI workflow: [`../.github/workflows/ci.yml`](../.github/workflows/ci.yml)
