<div align="center">

[![GitHub](https://img.shields.io/badge/GitHub-ORVYNE-black?style=flat-square&logo=github)](https://github.com/ria0304/ORVYNE)
<img src="https://img.shields.io/badge/Frontend-React%2019%20%2B%20TypeScript-blue?style=flat-square&logo=react" />
<img src="https://img.shields.io/badge/Backend-FastAPI-green?style=flat-square&logo=fastapi" />
<img src="https://img.shields.io/badge/3D-Three.js-orange?style=flat-square&logo=three.js" />
<img src="https://img.shields.io/badge/Coordination-SQLite%20%7C%20Postgres-lightgrey?style=flat-square&logo=postgresql" />
<a href="https://github.com/ria0304/ORVYNE/actions/workflows/ci.yml"><img src="https://github.com/ria0304/ORVYNE/actions/workflows/ci.yml/badge.svg" alt="ORVYNE CI" /></a>
<img src="https://img.shields.io/badge/Status-Active%20Development-orange?style=flat-square" />
<img src="https://img.shields.io/badge/Overall%20Implementation-Strong%20progress%20%C2%B7%2083%25-brightgreen?style=flat-square" />

# ORVYNE

**A personal virtual world built around your own home.**

**Upload your floor plan. Walk your home. Wear your wardrobe. Design your jewellery. Live your story.**

ORVYNE turns a real floor plan into a walkable 3D home and connects that home to your wardrobe, virtual try-on, jewellery design, and Luna — an AI companion who lives in the world with you. One ORVYNE account carries you from "my floor plan" to "my wardrobe on my avatar in my home, on my street, in my city".

</div>

---

> **Status: Active development.** Overall implementation: **Strong progress · 83%**. Implementation status and test results live in [`report/ORVYNE_IMPLEMENTATION_STATUS.md`](report/ORVYNE_IMPLEMENTATION_STATUS.md).

## The Problem

Home planners, wardrobe apps, virtual fitting rooms, jewellery designers and AI companions were each built to solve one slice of a person's life — and none of them talk to each other. You still plan a room in one tool, pick an outfit in another, preview it in a third, and share the result in a fourth, with your identity, your purchases and your taste scattered across all of them.

Nothing in that stack starts from the place you actually live, and nothing remembers you between tools: the room you planned, the clothes you own and the companion who knows you are three disconnected accounts.

## The Solution

ORVYNE stitches those slices together around the two things they all ultimately refer to: **your home** and **your avatar**. Your own floor plan becomes the stage. Your wardrobe hangs in that home. Your outfit is worn by that avatar — at home, on your street, in a fitting room, and in front of other players. Every purchase, scan, gift and creation lands in one ownership record, so "what you own" means the same thing in every room of the world. And Luna — who knows your morning briefing, your colour season and your neighbours' birthdays — lives alongside you in all of it, not in a chat window off to the side.

**ORVYNE is a personal virtual world that starts from your real home.** You upload a floor plan, and ORVYNE converts it into a walkable 3D version of your space. Around that home it builds a fashion-and-lifestyle universe: your wardrobe, a fitting room, a jewellery studio, a living street and city to explore, and **Luna**, an AI assistant who accompanies you everywhere in the world.

It is **one continuous world**, served by six independently maintained projects coordinated by one gateway (`ar-vr/`), so a single account spans planning, dressing, designing, socialising and creating. You experience one product, not a menu of services.

The six projects stay deliberately independent underneath: each keeps its own API, database and logic, and the gateway coordinates them behind your single ORVYNE identity. If a downstream service is unavailable, ORVYNE says so plainly instead of faking a preview or a mesh.

### A day in ORVYNE

You arrive to find the Lane at dusk, your avatar as you left her — outfit, parked cruiser and all. Luna's morning card already knows today's weather and suggests a palette; your neighbours are out on their schedules, one of them commenting on the coat you wore yesterday. A boutique mission asks for a look with a particular brief: you pull pieces from your wardrobe rail, step into the fitting room to see them move, and present the look at the boutique stage for its rating. Your cruiser takes you across town to the Jewellery District, where you design a necklace in the workshop, buy the piece, and wear it — the same necklace your friend sees when she visits your home later, where (as a trusted collaborator) she rearranges the sofa you keep meaning to move. Evening brings a dance-floor night with the neighbourhood, and as you log off the Book of Fate turns another page — not because a timer fired, but because you actually lived that chapter.

---

## The idea in one journey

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

```mermaid
flowchart LR
    A["Create account"] --> B["Upload floor plan<br/>BATISSE geometry"]
    B --> C["Walk your 3D home<br/>furnish & decorate"]
    C --> D["Shape your avatar<br/>photo or manually"]
    D --> E["Build wardrobe & looks<br/>WYA · TryOn"]
    E --> F["Design jewellery<br/>VELARIS"]
    F --> G["Live on the Lane<br/>missions · neighbours · Luna"]
    G --> H["City, friends & creations<br/>visit · build · publish"]
    H --> I["Your story accrues<br/>Book of Fate · Codex · mastery"]
    I --> G
```

Every step feeds the next: the home you furnish is dressed from the wardrobe you filled, worn by the avatar you shaped, seen by the friends you invite home.

---

## The world you live in

- **Your home** — generated from your floor plan, furnished by you, with paint, floors and lighting you control. It persists, down to where you parked and what time of day it is.
- **Your street and city** — one continuous walkable world: the Lane outside your door connects to avenues of shops, studios and venues you step into through their doors without loading screens. Neighbours keep schedules, remember your outfits, and talk back.
- **Your avatar** — one saved body (shaped by you or derived from a photo) and outfit, drawn identically at home, on the street, in try-on, and to other players — who always see the real, server-resolved version.
- **Your wardrobe & looks** — garments hang in your 3D wardrobe, combine into saved looks, and follow you everywhere. One ownership record behind mall, thrift, marketplace, rewards and crafting keeps "what you own" truthful, wherever you bought it.
- **Fashion systems** — virtual fitting with cloth-aware previews, a jewellery workshop, outfit scoring, a style passport, colour-season palettes, thrift markets, magazine covers, dance floors and costume challenges.
- **Luna** — a companion who follows you through doors, remembers, speaks (text always, voice where supported), navigates you across the city, dresses with you in mind, and briefs you each morning. Behind her sits a small council of specialised agents (fashion, architecture, jewellery, world, organiser) whose briefs are assembled server-side from your own data only — anything unavailable is shown as unavailable, never invented — and a unified memories timeline gathers your captures, looks and milestones in one place.
- **Social & creative life** — friends, home visits (visitors or trusted collaborators), communities, careers, shared activities, gifts and trades, a marketplace for resident creations, and a real-time collaborative world editor (ORVYNE Studio) — all inside one continuous presence.
- **A life being lived** — seasonal missions with cinematic reveals, a Lane clock anchored on the server, weather, festivals, pets, your own cruiser to drive (parked where you left it, shared with passengers when others ride along), and the Book of Fate writing your story from what you actually do.

```mermaid
flowchart TB
    HOME["Your home<br/>from your floor plan"] --> LANE["The Lane<br/>your street"]
    LANE --> AV["Avenues & venues<br/>shops · studio · museum"]
    AV --> IN["Venue interiors<br/>walk in through the door"]
    LANE --> LIFE["City life<br/>neighbours · traffic · your cruiser"]
    HOME --> PRES["Presence scopes<br/>city · your visited home<br/>the venue you are in · a studio you co-edit"]
    LANE --> PRES
    IN --> PRES
```

**How the world fits together.** There is no lobby-and-loading-screen structure: your home opens onto the Lane, the Lane runs into avenues, and every venue stands physically behind its own street facade — you walk through its door and the interior is already there, rendered in the same scene, with your exact position, heading, outfit, Luna and parked car preserved across the threshold (and across reloads). Presence is scoped to where you actually are — the city, someone's home, a specific venue, or a studio being co-edited — so you only ever see, hear and chat with the people who share your space. Presence is coordinated across gateway processes through a shared event outbox, so the same world stays connected when more than one gateway serves it, and sessions held by an unresponsive gateway are adopted by a healthy one. Everyone in that space moves through one shared propulsion system: a server clock for the day, a shared navigation grid for neighbours, venue staff, Luna and pets alike, and persistent venue inhabitants who remember you between visits. Your creations, once published, take their place on the same streets as permanent facades other residents can walk into.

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

### The services behind the world

- **BATISSE** turns a floor-plan image into validated room geometry the game can build walls, openings and furniture placement from. It also powers room add/remove/resize and doorway editing on your linked plan: edits go back through BATISSE's own validation, so the plan you edit is always a plan BATISSE accepts. If BATISSE is down, home generation is the one flow that cannot proceed — everything else in ORVYNE keeps working and says so.
- **WYA (What's Your Aesthetic)** is the wardrobe brain: it stores your garments (including photo-scanned pieces), knows what you own and what you wear, scores outfits, and provides the Luna chat backend the gateway uses. Your 3D wardrobe — hangers, shelves, assigned rooms — is a projection of WYA's records, mirrored into the gateway's ownership record on every save, scan and browse so the two never disagree about what you have.
- **TryOn** is the fitting room: image-based garment previews on a mannequin or your avatar, with motion-aware cloth-feel (turning and walking move the fabric), afterwards feedable straight into a saved look you can wear anywhere.
- **VELARIS** is the jewellery atelier: trend- and inspiration-led design, a catalogue with real pricing and ownership, and mesh generation you can wear in-session or persist as a saved design and regenerate later. Generated pieces are fitted onto your avatar like any other garment.
- **Luna Stylist** is the original standalone Luna project. The product's Luna runs through WYA's Luna router behind the gateway (mock or live, labelled either way); the standalone project remains available as an optional reference deployment.
- **ar-vr** is the product itself: the gateway that authenticates you once and coordinates the rest, the coordination database holding everything cross-project (identity, inventory, looks, world, presence, vehicles, social state), and the React/Three.js frontend where the world actually renders — one scene graph from your hallway to the far side of the city.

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

### System layers

The same system, viewed as layers: what the user touches, what coordinates, what does the work, and where data lives.

```mermaid
flowchart TB
    subgraph L1["1 · Experience — ar-vr/frontend (React + Three.js)"]
        direction LR
        H["Game client<br/>home · street · venues"]
        WS["Station workspaces<br/>Wardrobe · Try-on · Jewellery"]
        LH["Luna HUD<br/>companion & chat"]
        SO["Social & Studio<br/>visits · editor · marketplace"]
    end
    subgraph L2["2 · Coordination — ar-vr/backend (FastAPI gateway)"]
        direction LR
        AU["Auth<br/>ORVYNE identity"]
        AD["Service adapters<br/>BATISSE · WYA · TryOn · VELARIS"]
        GS["Gateway state<br/>world · inventory · presence<br/>vehicles · social · progression"]
    end
    subgraph L3["3 · Domain services — independent projects"]
        direction LR
        B["BATISSE<br/>floor plan to geometry"]
        W["WYA<br/>wardrobe & Luna provider"]
        T["TryOn<br/>virtual fitting"]
        V["VELARIS<br/>jewellery & meshes"]
    end
    subgraph L4["4 · Data"]
        direction LR
        CDB[("Coordination DB<br/>SQLite dev · Postgres deploy")]
        PS[("Presence store<br/>sessions · activities · outbox")]
        DDB[("Per-service<br/>databases & storage")]
    end
    L1 -->|"HTTPS + Bearer token"| L2
    AD -->|"HTTP, errors passed through"| L3
    GS --> CDB
    GS --> PS
    B --> DDB
    W --> DDB
    T --> DDB
    V --> DDB
```

- **Experience → Coordination:** the browser only ever talks to the gateway, never directly to a downstream service.
- **Coordination → Domain:** adapters translate ORVYNE requests into each service's own API and report timeouts or failures honestly.
- **Coordination → Data:** the gateway owns coordination state only — users, links, inventory, looks, world, presence, vehicles. Domain services keep their own storage; ORVYNE never merges them.

### How ownership and appearance flow

```mermaid
flowchart LR
    SRC["Ways to acquire<br/>buy · scan · thrift · marketplace<br/>gift / trade · reward · craft"] --> OWN["Unified inventory<br/>one ownership record"]
    OWN --> GATE{"Wear it?"}
    GATE -->|owned| LOOK["Saved looks & outfits"]
    GATE -->|not owned| REFUSE["Refused honestly<br/>nothing is faked"]
    LOOK --> SPEC["Canonical appearance<br/>one render spec + content version"]
    SPEC --> LOCAL["You, locally"]
    SPEC --> REMOTE["Other players<br/>server-resolved presence"]
    OWN -.-> AUDIT["Reconciliation audit<br/>drift reported read-only"]
```

In plain terms: every way of acquiring something — buying in the mall, scanning a garment, thrifting, winning a marketplace listing, receiving a gift or trade, earning a reward unlock, crafting — writes the same canonical record inside the same transaction as the purchase itself, idempotently, so retries never mint duplicates. Wearing anything the gateway sold is checked against that record (unowned items are refused, never silently worn), and your rendered appearance — locally and to everyone else — is assembled from that one spec, versioned by content so it changes exactly when what you wear changes. Legacy records are reconciled against this one at startup and auditable on demand, so the migration converges instead of drifting.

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
├── report/                                        # project documentation & status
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
ORVYNE_INSTANCE_ID=                # stable identity per gateway process (multi-gateway)
ORVYNE_DELIVERY_ID=                # unique durable consumer identity per worker
REDIS_URL=                         # optional low-latency presence transport
```

Notes:
- Outside development, `INTEGRATION_JWT_SECRET` must be a real high-entropy secret.
- `DATABASE_URL` is relative to the gateway launch directory unless absolute.
- When more than one gateway serves the same database, set a stable `ORVYNE_INSTANCE_ID` per process and a unique `ORVYNE_DELIVERY_ID` per worker: the presence delivery journal is keyed by that identity, so a restart resumes where it left off instead of skipping the events produced while it was down. `REDIS_URL` only adds a lower-latency session transport — the database outbox stays authoritative, so a broker outage cannot lose or renumber events.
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

Workflow: [`.github/workflows/ci.yml`](.github/workflows/ci.yml). Triggers on every push and pull request to `main`, plus a nightly scheduled run.

| Job | Runs in | What it checks |
|---|---|---|
| `backend-tests` | `ar-vr/` | Gateway pytest with coverage (70% floor) against a real Redis service, plus Ruff, mypy ratchet, Bandit and pip-audit |
| `subproject-tests` | each service | WYA, VELARIS, TryOn, BATISSE backend and Luna Stylist suites |
| `frontend-checks` | `ar-vr/frontend/` | `tsc`, ESLint, unit tests, production build |
| `batisse-frontend-checks` | `batisse/frontend/` | `tsc`, unit tests, production build |
| `docker-compose-validate`, `docker-build-and-smoke` | `ar-vr/` | Compose config, image builds, stack health |
| `playwright-e2e` | `ar-vr/` | Smoke browser journeys on PRs; the full E2E suite nightly |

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
- **Performance and mobile are unverified.** There is no recorded frame-rate, draw-call or asset-size baseline on mid-range hardware, and no real-device phone pass. The browser build is desktop-verified only; treat "it runs" as different from "it is a game" until those measurements exist.

---

## Roadmap

- Measure and enforce performance budgets (frame rate, draw calls, asset sizes) on mid-range hardware and phones, then fix what misses.
- Deepen city life: shopper/staff routines crossing venues, richer lots and skyline dressing.
- Deepen NPC routines and conversations; give Luna more object/NPC-specific actions in every location.
- Improve photo-derived avatar reconstruction and garment fit.
- Finish CD: image publishing, E2E in CI, staging/production deploys.
- Re-run and record a clean full regression with live downstream services where available.

The prioritized remaining work is tracked in [`report/ORVYNE_ROADMAP.md`](report/ORVYNE_ROADMAP.md).

---

## License

This repository contains multiple components with their own licenses/terms. Check each project directory before reuse. In particular, WYA is source-available under PolyForm Strict 1.0.0 (see its project README). Project documentation (everything except the `README.md` files, which stay with their projects) lives under `report/`.
