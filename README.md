<div align="center">

# ORVYNE

**A personal virtual world built around your own home.**

[![GitHub](https://img.shields.io/badge/GitHub-ORVYNE-black?style=flat-square&logo=github)](https://github.com/ria0304/ORVYNE)
<img src="https://img.shields.io/badge/Frontend-React%2019%20%2B%20TypeScript-blue?style=flat-square&logo=react" />
<img src="https://img.shields.io/badge/Backend-FastAPI-green?style=flat-square&logo=fastapi" />
<img src="https://img.shields.io/badge/3D-Three.js-orange?style=flat-square&logo=three.js" />
<img src="https://img.shields.io/badge/Coordination-SQLite%20%7C%20Postgres-lightgrey?style=flat-square&logo=postgresql" />
<a href="https://github.com/ria0304/ORVYNE/actions/workflows/ci.yml"><img src="https://github.com/ria0304/ORVYNE/actions/workflows/ci.yml/badge.svg" alt="ORVYNE CI" /></a>
<img src="https://img.shields.io/badge/Status-In%20Progress-orange?style=flat-square" />

</div>

ORVYNE turns a real floor plan into a walkable 3D home and connects that home to wardrobe, try-on, jewellery, and Luna assistant workflows. The repository is a monorepo of independent projects; **`ar-vr/`** is the integration gateway and unified frontend that coordinates them behind one ORVYNE account.

> **Status: 🚧 Active development.** Core home/world flows, gateway auth, station workspaces, 24 explorable destination venues, in-world travel, venue-scoped multiplayer presence, communities, careers, and Luna briefing are implemented and covered by automated tests. The home, city streets and all 24 interiors now share **one continuous world session, one WebGL renderer and one scene graph** (each venue standing physically behind its own street facade; exact player/vehicle/avatar/companion restoration across transitions and reloads), the Studio editor collaborates in real time (cursors, selection and live transforms over one presence socket), and Luna accompanies the player inside venues. **CI is live; CD is not yet wired up** (see [CI/CD](#cicd)). Live downstream generation still depends on the corresponding services being available and configured; the latest verified regression is in [`report/ORVYNE_IMPLEMENTATION_STATUS.md`](report/ORVYNE_IMPLEMENTATION_STATUS.md).


## Current playable game build (overnight session, 2026-12-13)

The persistent ORVYNE game (`ar-vr/frontend/src/game/`) is playable end-to-end:
title (live 3D Lane at dusk) → avatar creator (live rotating 3D preview) →
arrival at home → walk/drive the Lane with 16 scheduled neighbours who talk,
wave and remember your outfits (every friendship persona now keeps a Lane
schedule) → 12 data-driven missions across 4 seasons with
cinematic rating reveals → Style Level + Reputation ranks (Newcomer → Icon) →
54-achievement Codex (6 families) → wardrobe/mirror/fitting room/shop drawers, all in **one
renderer that never unmounts**. Luna (AI companion) follows you, speaks in text
always, and can speak aloud with device voices you choose in Settings.
Pack 4 game feel (smooth/photo/first-person cameras, emote wheel, adaptive
procedural music + rain/café ambience, surface footsteps, coin-flight reward
juice, gamepad rumble) landed the same night.
Pack 5 fashion core (3D wardrobe rail, Smart Mirror scoring, jewellery
workshop viewer, style evolution timeline — plus the concurrent writer's
Passport/Forecast/Thrift/Magazine/Dance surfaces) and Pack 6 home build
(plan editor with placed 3D furniture, paint/floors/lighting, mood-board
decorator, housewarming evenings) landed the same night.
Pack 7 events/seasons (weekly trend engine, seasonal invitations with
dress-code scoring, beat runway, async Mirror Duels, photoshoot album,
28-day seasonal world) landed the same night.
Pack 8 Luna 2.0 (full companion drawer: context chat with labelled local
fallback, bond levels + dress-Luna upgrades, memory view/delete/opt-out,
speech in/out where supported, navigation commands) landed the same night.
Pack 9 social/creator (real friends + home visits, closet swaps of cosmetic
copies, careers/commissions/communities hub, garment diary, block/mute/
report safety) landed the same night.
Pack 10 living city (adoptable following pets, driving autopilot + radio,
photo filters/stickers, illustrated Book of Fate from lived signals,
procedural daily errands, travel packing, garden secret + NPC birthdays,
three forgiving mini-games) landed the same night.
Pack 11 (full settings incl. resolution/FOV/sensitivity/remap/subtitles/text
scale, versioned local resume save with vehicle/driving state, F9 debug overlay
with measured budgets in report/ar-vr/PERFORMANCE.md, AmbientFx extraction)
landed the same night. World continuity: the parked/mid-drive Lane car,
driving state, camera mode (first-person resumes; photo stays deliberate),
look pitch and seated spot, and the Lane clock (world day, weather, season,
night) survive reloads (flushed on page-hide, cleared at sign-out),
“Guide me” drops a
pulsing in-world beacon at the destination, and distance-based LOD
(`world/lod.ts`) culls far NPC rigs on weaker devices. The headless
`src/world` destination runtime is bridged into the 3D venue session
(`world/worldRuntimeBridge.ts`), and background NPC/visitor avatars skip the
per-vertex cloth solver so crowds stay cheap.
Press F9 in-game for the live renderer stats.
Bonus backlog landed the same night: Lane Phone with trend widget/camera,
fast-travel to unlocked places, intro + season title cards, weather events
(dawn fog, soft storm flashes, festival bunting), accessibility suite
(colour-vision sim, dyslexia type, one-handed, high contrast), Daily Muse
challenge (no streaks), and Icon Mode NG+ after the finale. Docs live in
[`report/ar-vr/`](report/ar-vr/) — start with `HANDOFF.md`.

**Afternoon of 2026-12-15** (after the overnight packs above): the gateway was
split for maintainability — `database.py`'s models moved to 13 `models_*.py`
modules over `db_base.py`, eight route groups moved to `routes_*.py`, and a
unified inventory service (`inventory_service.py`) became the canonical
ownership record (see [Current capabilities](#current-capabilities)). Six
venue/home NPC personas (Lumi, Orin, Mia, Sora, Noor, Juno) joined the one
friendship table, venue staff became talkable through the same conversation
path as Lane neighbours, and the wardrobe read path switched to the unified
inventory first (legacy wallet unioned in until mirrored). Later that
afternoon the inventory work deepened: outfit saves now refuse unowned
gateway items; WYA scans, thrift buys, marketplace purchases and gift/trade
transfers, reward unlocks, crafted/gathered items (with recipe inputs
debited) mirror into `owned_items`, and every wardrobe browse re-syncs the
WYA mirror; the startup backfill reconciles
quantities against the wallet (granting shortfalls, debiting excesses) and
copies thrift/marketplace history; wardrobe + VELARIS reads union unified
and legacy rows so an unmirrored purchase is never hidden, and the wardrobe
list survives a WYA outage (`wya_available` flag); one canonical appearance
resolver (`GET /api/identity/appearance`) feeds local/remote/presence
rendering, and the world event bus deduplicates by idempotency key (the
activity bridge dedupes progression on the same key), and multiplayer
presence avatars are now resolved server-side from that canonical spec
instead of trusting the client; reward-bearing activities dedupe by
request material so retries can't farm XP, and the journey stage map now
resolves the bridge's progression vocabulary; transfers are now
exact-or-refused with a read-only reconciliation audit, trade offers
expire, appearance specs carry a content version, the Lane day is anchored
by a server clock (per-day rewards can no longer be farmed with invented
`day_index` values), floor plans gained room add/remove/resize/doorway
editing through BATISSE, user creations get physical street sites, venue
inhabitants keep their positions and memories across cell reloads, Lane
neighbours path around blockers on a shared A* nav grid (street facades
share geometry/materials with proper disposal, and dynamic creator facades
are permanent street geometry in streaming), presence
state became DB-authoritative across workers, and driving players share
their cruiser pose with nearby players. Latest verified
counts (implementation still landing in parallel): gateway pytest
**787 passed / 9 skipped**,
frontend Vitest **1002 passed in 130 files**, `tsc` + production build green;
targeted Playwright **6 passed, 1 failed** — `game-venue-presence.spec.ts`
failed a fifth attempt (UI create-account → title transition stalls;
backend registration itself works) — details in
[`report/ORVYNE_IMPLEMENTATION_STATUS.md`](report/ORVYNE_IMPLEMENTATION_STATUS.md).

**Run it:**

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
touch: on-screen pad on phones.

## Table of contents

1. [What is ORVYNE?](#what-is-orvyne)
   - [The idea in one journey](#the-idea-in-one-journey)
   - [Who it is for](#who-it-is-for)
   - [What makes it different](#what-makes-it-different)
2. [What ORVYNE includes](#what-orvyne-includes)
3. [Architecture](#architecture)
   - [System layers](#system-layers)
4. [Current capabilities](#current-capabilities)
5. [Repository layout](#repository-layout)
6. [Quick start (local)](#quick-start-local)
   - [Prerequisites](#prerequisites)
   - [Option A — managed dev script (recommended)](#option-a--managed-dev-script-recommended)
   - [Option B — run services manually](#option-b--run-services-manually)
   - [Option C — Docker Compose](#option-c--docker-compose-gateway--frontend--postgres)
7. [Port map](#port-map)
8. [Configuration](#configuration)
9. [Tests](#tests)
10. [CI/CD](#cicd) — 🚧 *in progress*
    - [Continuous integration](#continuous-integration---live) — ✅ live
    - [Continuous deployment](#continuous-deployment---not-yet-implemented) — 🔜 planned
11. [Persistence and local data](#persistence-and-local-data)
12. [Known limitations](#known-limitations)
13. [Roadmap](#roadmap)
14. [License](#license)

---

## What is ORVYNE?

**ORVYNE is a personal virtual world that starts from your real home.** You upload a floor plan, and ORVYNE converts it into a walkable 3D version of your space. Around that home it builds a fashion-and-lifestyle universe: your wardrobe, a fitting room, a jewellery studio, a street and mall to explore, and **Luna**, an AI assistant that lives in the world with you.

It is not one app. It is **six independent projects stitched together by one gateway**, so a single ORVYNE account carries you from "my floor plan" to "my wardrobe on my avatar in my home".

### The idea in one journey

| Step | You do | ORVYNE uses |
|---|---|---|
| 1 | Sign up and upload a floor plan | Gateway auth + **BATISSE** |
| 2 | Walk through your generated 3D home | React / Three.js frontend |
| 3 | Fill your wardrobe and get outfit suggestions | **WYA** |
| 4 | Preview garments on a mannequin or avatar | **TryOn** |
| 5 | Design and display jewellery | **VELARIS** |
| 6 | Ask for help, navigation or styling advice | **Luna** |
| 7 | Explore the street and mall, craft, meet friends | World simulation, NPCs, social layer |
| 8 | Read — and live — your life story | **Book of Fate**: your journey narrated as an open book whose chapters turn only when you actually live them |

### Who it is for

- **Fashion and interior enthusiasts** who want to plan outfits and spaces in one place.
- **Developers** studying how to integrate several independent services (computer vision, generative design, LLM assistant, 3D) behind one authenticated product.

### What makes it different

- **Your own home is the starting point,** not a generic lobby.
- **Services stay independent.** Each project keeps its own API, database and logic; the gateway coordinates and does not merge them.
- **Honest integration.** If a downstream service is down or has no result, ORVYNE shows the error; it does not fake previews or meshes.

---

## What ORVYNE includes

- **BATISSE** (`batisse/`) — floor plan to validated room geometry.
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
- **One user boundary.** ORVYNE JWT identity scopes gateway state; downstream credentials are linked/coordinated through the gateway.
- **Honest integration.** Downstream failures are surfaced as errors; missing previews/meshes are not faked.
- **Gateway layout (2026-12-15).** The former monolithic model layer is split into `models_*.py` (13 modules: accounts, companion, core, creation, game, inventory, journey, luna_state, presence, social, style, world, world_objects) over a shared `db_base.py`; eight route groups (communities, creations, marketplace, memories, pets, photo albums, stories, world objects) live in `routes_*.py` with shared helpers in `gateway_helpers.py`. `database.py` remains as a compatibility re-export shim. `main.py` still mounts the remaining routes (~7.1k lines) — further extraction is tracked work, not hidden.

### System layers

The same system, viewed as layers: what the user touches, what coordinates, what does the work, and where data lives.

```mermaid
flowchart TB
    subgraph L1["1 · Experience layer — ar-vr/frontend (React 19 + Three.js)"]
        direction LR
        H["3D home<br/>and world"]
        WS["Station workspaces<br/>Wardrobe · Try-on · Jewellery"]
        LH["Luna HUD<br/>and chat"]
        SO["Mall · Crafting<br/>Social · Avatar studio"]
    end

    subgraph L2["2 · Coordination layer — ar-vr/backend (FastAPI gateway :8001)"]
        direction LR
        AU["Auth<br/>ORVYNE JWT"]
        RL["Rate limiting<br/>and request context"]
        AD["Service adapters<br/>BATISSE · WYA · TryOn · VELARIS"]
        GS["Gateway state services<br/>world · NPCs · inventory · looks<br/>social · crafting · progression · Luna"]
    end

    subgraph L3["3 · Domain services — independent projects"]
        direction LR
        B["BATISSE :9001<br/>floor plan to geometry"]
        W["WYA :9002<br/>wardrobe and Luna provider"]
        T["TryOn :9003<br/>virtual fitting"]
        V["VELARIS :9004<br/>jewellery design and GLB"]
    end

    subgraph L4["4 · Data layer"]
        direction LR
        CDB[("Coordination DB<br/>SQLite dev · Postgres compose")]
        DDB[("Per-service<br/>databases and storage")]
    end

    L1 -->|"HTTPS + Bearer JWT"| L2
    AD -->|"HTTP, errors passed through"| L3
    GS --> CDB
    B --> DDB
    W --> DDB
    T --> DDB
    V --> DDB
```

**Reading the diagram**

- **Layer 1 → 2:** the browser only ever talks to the gateway, never directly to a downstream service.
- **Layer 2 → 3:** adapters translate ORVYNE requests into each service's own API and report timeouts or failures honestly.
- **Layer 2 → 4:** the gateway writes only to the coordination DB (users, links, navigation, furniture, inventory, looks, world, avatar, NPC state).
- **Layer 3 → 4:** each domain service owns its own storage; ORVYNE never merges them.

---

## Current capabilities

- ORVYNE account register/login/session restore/logout and per-service health reporting.
- BATISSE floor-plan upload/scale/geometry, room add/remove/resize and doorway connections on the linked plan (gateway endpoints load → mutate → put back through BATISSE validation), and a walkable 3D home with room polygons, wall collision, openings, doors/windows, and furniture placement. The Lane day/count rewards run on a server-anchored clock (240 s/day from day 0, 08:24), so per-day rewards derive their day server-side instead of trusting client-supplied `day_index`.
- Wardrobe hangers and folded shelves: every owned WYA garment is placed on a real 3D wardrobe (hanging or on the shelf), follows the assigned room, and survives reloads.
- Saved looks sync: save a complete look from your home or TryOn, then wear it from either place; the shared avatar updates in the home, street, mall, TryOn and avatar studio.
- Inventory, room assignments, complete looks, gallery captures, and personal-space snapshots persisted in the gateway coordination DB.
- **Unified inventory** (`ar-vr/backend/app/inventory_service.py`): every mall/VELARIS purchase writes a canonical `owned_items` record (idempotent per `transaction_id` + `item_id`, replay-safe) inside the purchase transaction, while the legacy wallet ownership stays written for compatibility. The wardrobe read path (`_mall_owned_wardrobe_items`) and VELARIS owned-product reads now **union** the unified projection with the legacy wallet (deduplicated), so a purchase made by an older process is never hidden before mirroring; the wardrobe list likewise survives a WYA outage (response carries `wya_available`, while a not-linked account still gets the honest `424`). A startup reconciliation makes the unified record converge on the wallet (granting shortfalls under versioned deterministic transaction ids, debiting excesses FIFO) and copies thrift + marketplace history the same way. Saving an outfit that references an unowned gateway (`mall:`) item is refused with `409 item-not-owned` (VELARIS catalogue pieces keep their dedicated check; WYA/custom ids stay permissive until their path migrates). WYA photo-scans and thrift purchases also mirror into `owned_items` on write with deterministic transaction ids (`wya-add:{item_id}`, `thrift:{listing_id}`), WYA deletes revoke the mirror, the frontend loads the unified record into its inventory slice after buys (the shop's owned badges prefer it once loaded), marketplace purchases mirror per creation (`creation:{id}`, source `creator`), and gift/trade transfers are exact-or-refused: the sender is reconciled up from wallet-held units when the mirror lags, then debited in full against an equal receiver grant (never a partial debit with a partial credit; `409 insufficient-owned` rolls the whole transaction back, self-transfers are refused, and gifts are fully replay-safe — the gift id derives from the client's idempotency key, so a retry returns the same receipt). Trade offers expire after 7 days (`409 trade-expired` on late acceptance), and `GET /api/inventory/reconciliation` audits wallet-vs-unified drift read-only (quantity mismatches, unknown products, invalid quantities, unmirrored thrift) — the startup reconciliation is the repair path. Reward unlocks (mission/progression cosmetics, blueprints, titles, secrets) mirror as `cosmetic:`/`blueprint:` rows, crafting debits recipe inputs FIFO and mirrors gathered/crafted outputs, and every successful wardrobe browse re-syncs the WYA mirror (edits upserted, deletions revoked) — a scan whose mirror write fails is compensated by deleting the WYA garment and failing honestly rather than leaving the two stores diverged. The ownership gate now covers the `mall:`/`thrift:`/`creation:`/`cosmetic:`/`blueprint:` identities plus real catalogue ids, and is applied on outfit save, saved looks, and Luna's wear tool alike; inserts use savepoints so a lost race never discards the caller's transaction. Achievements and the wallet `owned_count` take the max of wallet and unified totals. Every source except the `legacy` backfill namespace now has a mirror adapter. One canonical render spec — `GET /api/identity/appearance` (`appearance_service.py`: avatar profile + equipped items, slot→attachment map, per-item ownership flag, plus a content version hash that changes iff the rendered appearance changes, carried into presence as `appearance_version`) — feeds the local avatar, remote players and presence, so consumers never rebuild appearance from separate wardrobe/catalogue copies. The migration remains incremental by design.
- Wardrobe (WYA), fitting room (TryOn), and jewellery display (VELARIS) workspaces routed through authenticated gateway endpoints.
- Luna HUD/chat state with explicit mock/live mode handling, reminders, a cross-system daily briefing, in-world Studio travel, and a companion that works the same way in every location: follow/stay/come-closer, navigation with city routing (and cruiser auto-drive/parking), outfit matching, and an `interact` action that uses whatever is in reach — on the street, at home, and inside venues via the in-venue Luna panel (contextual chat plus local interact/follow/stay actions executed against that room).
- Simulated world state (time/season/weather/wind), scheduled NPC inhabitants, crafting/resource loop, personal cruiser, and avatar/outfit persistence.
- Social layer: friends, presence, chat/emotes, permissioned home visits, persistent communities with roles/moderation, and careers driven by real activity. XP-bearing actions now carry material-derived dedupe keys (outfit scores/saves, scans, captures, furniture/space saves, TryOn/VELARIS generations, Luna chats, NPC talks): retries, replays and no-op re-saves award once, genuinely new actions still earn, the birthday friendship bonus rides the once-per-day grant instead of farming per call, and NPC conversation XP is once per NPC per day while friendship still progresses on every talk. Bridge-driven journey progress resolves the frontend's progression vocabulary to the same stages as world events (with destination-context rules), so in-world actions advance the journey they name. Presence fans chat/emotes/shared activities across gateway workers via the outbox (remote activities are mirrored locally and joinable cross-worker with the same scope/proximity/capacity rules, filtered by block/mute on remote delivery), home visits carry visitor/collaborator roles — collaborators edit the host's furniture, plain visitors cannot — sessions expire after 4 hours, and revocations force-close visitors across workers; WYA wears also mirror into the gateway wear log so shell wears count toward ORVYNE-side history. Presence state is now DB-authoritative across workers (sessions with heartbeats/reconnect grace, write-through shared activities a restarted worker reloads from the store, append-only event outbox with pruning; a Redis adapter exists behind the same interface but is unverified locally — no broker in this workspace; CI now provisions a real Redis service for the contract + multiprocess suites, pending a green run), hosts/moderators can revoke every visit to a home at once, and a driving player's cruiser pose is shared vehicle presence (sanitized/clamped server-side, rendered as a synced car rig on remote players). Shared vehicles are server-authoritative sessions — one driver, passengers to capacity 4, driver-only movement, promotion on driver leave, stale state repaired on read — so two clients can never both believe they drive the same car.
- **One friendship table for every NPC:** all 16 personas (Ines, Mara, Theo, Jun, Suki, Petra, Omar, Bea, Otto, Rhea, Lumi, Orin, Mia, Sora, Noor, Juno) now keep Lane schedules and share the single durable friendship record, so a conversation started anywhere — street, venue or home — continues everywhere else with outfit memory and relationship notes intact. Venue inhabitants additionally keep their local positions, greetings and memories across cell dispose/re-stream cycles (server-snapshotted), and Lane neighbours, venue NPCs and Luna all route around blockers on one shared A* navigation grid (rasterised colliders, smoothed legs) instead of walking through geometry — Luna follows a live planned route and only teleport-recovers when truly lost.
- ORVYNE Studio: a 24-destination discovery catalogue where **all 24 destinations have a real explorable 3D interior** with first-person controls, collision, ambient NPCs, persisted interactive state, and in-venue travel between destinations; plus a Three.js world editor (translate/rotate/scale gizmos, snapping, click and marquee selection, hierarchy, inspector, undo/redo) with version history and collaborators, a virtual-credit experience marketplace with moderation (approved-only discovery listing with creator stats, validated publish, user reports, admin approve/reject), optional replayable stories, and private/friends/public photo albums.
- One continuous world: walking to a street entrance opens the interior **in place over the still-mounted city, rendered in the city's own WebGL context** (single canvas, fade entry, spawn facing into the room). A shared world session preserves exact player position/yaw, cruiser state (including whether you were driving), avatar and companion identity through every transition — including reloads (last interior resumes; offline fallback restores position/vehicle when the server has nothing saved) and destination-to-destination travel. Venue interactions play positional audio (stereo pan + distance attenuation) and ambient NPCs pause to greet you. Inside a destination, presence is venue-scoped (you see, chat and share activities with people in the same room), venue lights/climate/doors persist per user through `/api/world/objects` and restore on reload/travel, and an environment change is broadcast to everyone in that venue so visitors see the same room state.
- Real-time Studio collaboration: co-editors publish live mouse pointers projected in the viewport, their selection, and in-progress gizmo transforms over one authenticated presence socket (`studio:<creation>`), with reconnect/backoff and cross-gateway delivery via the presence outbox. Objects you have selected are protected during drags; durable saves still go through versioned documents with three-way merge on conflict.
- Avatar identity: one saved body (type, colours, photo-derived or manually refined spec — skin, hair, height, build, shoulders, head, legs, plus a canonical face: brows, nose scale, mouth, eye colour, blush — plus outfit) is drawn identically in the home, street, mall, TryOn, wardrobe, jewellery and multiplayer presence. The creator edits that whole saved spec (skin picker now really recolours skin, not the top) and persists it via the identity APIs, so the body no longer depends on device-local preview sliders. Garments attach to their joints (sleeves/shoes/trouser legs swing with limbs, bag hangs from the hand, earrings/necklace ride the head and scale with it), GLB garments/jewellery are bounding-box fitted to their parametric spot (including the generated VELARIS mesh on the avatar), and photo/asset URLs flow wardrobe → look → worn outfit → 3D world. Walking/running/turning animation includes swing, bob, a smoothed turn lean, and live motion fed into the cloth solver (bending constraints, wind/inertia, self-collision), with cloth relaxation gated by LOD for far rigs. Presence is server-resolved: the avatar other players see is projected from the same canonical spec on the gateway (`appearance_service.presence_avatar`), client-sent avatars are ignored, and unowned gateway items are not rendered on remote rigs — what others see is always the durable identity (with a sanitized-client fallback only if server resolution fails, so a session never breaks).
- **Book of Fate** (top-left in the world): your life in ORVYNE as an open book — a prologue, seven chapters and an epilogue narrated in-universe and written only by things you actually did (walking your home, shaping/wearing an avatar, stepping into the Galleria, entering destinations, driving your cruiser, talking to neighbours, saving looks/memories). The contents page marks each chapter written / being lived / unwritten, unwritten chapters say exactly what turns the page, and a button carries you to where that chapter is waiting. Progress reuses the same per-user journey record as the HUD tracker, so the book and the tracker can never disagree.
- **Style Daybook** (sidebar ✧): eight style-life features behind `/api/style/*` (`ar-vr/backend/app/style_features.py`) — a shareable **Style Passport** card (avatar, rank, favourite colours, top three looks, downloadable as colour-crisp SVG or 2× PNG), a **Colour Season Quiz** (spring/summer/autumn/winter palette that tints wardrobe suggestions and Luna's advice, with palette dots plus an “In my palette” wardrobe filter), an **Outfit Weather Forecast** (Luna's morning HUD card shows the day's headline and palette hint straight from the Lane weather, with a once-per-day bonus rating in the drawer), a weekly **Thrift Market** (NPC stalls selling second-hand pieces for ORV; buys feed your Green Score, can be upcycled, and now appear in your wardrobe as wearable pieces), an end-of-season **Fashion Magazine cover** built from your best look and style history (SVG + PNG), a forgiving **Dance Floor** club night (A/S/D/F rhythm with wide hit windows, graded server-side), NPC **Costume Design Challenges** (ghost story, beach wedding, cyberpunk night… rated on brief fit), and **Photo-to-Style Match** (a real outfit photo's colours/bands are extracted locally in memory — never stored — and recreated from your wardrobe). Costume and photo recreations can be saved to your lookbook in one tap. Style activity also unlocks a **Style** family in the Codex, and Luna's daily briefing gains a “Style today” section (colour season, Green Score, upcycles).
- Automated coverage: gateway pytest suite, frontend unit tests, Playwright E2E specs, and a GitHub Actions CI workflow (`.github/workflows/ci.yml`).

Gateway-stubbed tests prove routing, state, and error handling. They do not prove live WYA/TryOn/VELARIS generation.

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
├── report/                                        # all project documentation (see report/DOCUMENTS_INDEX.md)
└── .github/workflows/ci.yml                       # CI (CD in progress)
```

---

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

Latest verified local run (2026-12-15 evening, implementation continuing in parallel — unit suites/`tsc`/build re-run on the current tree this pass at HEAD `a8be79e`; CI-redis/presence commit `88e128d` landed right after):

| Check | Result |
|---|---|
| Gateway pytest | **787 passed, 9 skipped** |
| Frontend Vitest | **1002 passed in 130 files** |
| TypeScript `tsc --noEmit` | **passed** |
| Production build | **passed** |
| Playwright continuous doorway walk (E in, walk out, walk in) | **1 passed** (`game-destinations.spec.ts`) |
| Playwright two-client venue presence | **FAILED ×5 attempts** (`game-venue-presence.spec.ts`) — UI create-account → title transition stalls (settled-tree ×3); backend `POST /api/auth/register` itself works (multiplayer spec passes via API); parallel session has a `zz-diag-register.spec.ts` diagnostic in tree; see report |
| Playwright multiplayer (friends/visit/activity/revocation) | **5 passed** |

Current verified test results, gaps and known limitations are recorded in
[`report/ORVYNE_IMPLEMENTATION_STATUS.md`](report/ORVYNE_IMPLEMENTATION_STATUS.md).

---

## CI/CD

**Status: 🚧 In Progress** — CI is running; CD is planned.

### Continuous integration — ✅ live

Workflow: [`.github/workflows/ci.yml`](.github/workflows/ci.yml). Triggers on every push and pull request to `main`.

```mermaid
flowchart LR
    PR["Push / PR to main"] --> BT["backend-tests<br/>Python 3.12 · gateway pytest"]
    PR --> FC["frontend-checks<br/>Node 22 · tsc · vitest · build"]
    PR --> DD["docker-build-and-smoke<br/>Docker build · compose up · health check"]
    PR --> PT["playwright-e2e<br/>Playwright with one retry"]
    BT --> OK{"All green?"}
    FC --> OK
    DD --> OK
    PT --> OK
    OK -->|yes| MERGE["Safe to merge"]
    OK -->|no| FIX["Fix before merge"]
```

| Job | Runs in | What it checks |
|---|---|---|
| `backend-tests` | `ar-vr/` | Installs gateway deps, runs `pytest -q` with `ORVYNE_ENV=test`, a CI-only JWT secret, and a real Redis 7 service (`REDIS_URL`) so the Redis presence contract + two-process suites verify against a broker |
| `frontend-checks` | `ar-vr/frontend/` | `npm ci`, `tsc --noEmit`, `vitest` unit tests, production build |
| `docker-build-and-smoke` | `ar-vr/` | Builds Docker images, starts compose stack, verifies gateway health returns 200 |
| `playwright-e2e` | `ar-vr/` | Starts gateway, frontend & BATISSE with `dev_services.py`, runs Playwright suite with one retry |

Run the same checks locally before pushing: see [Tests](#tests).

**What CI does not cover yet**

- Downstream service test suites (`batisse/`, `WYA-*/`, `TryOn-main/`, `Velaris-*/`) are not exercised in root CI.
- No linting/formatting gate, dependency audit, or coverage reporting.

### Continuous deployment — 🔜 not yet implemented

There is currently **no automated deployment for ORVYNE as a whole**. Two sub-projects ship their own AWS deploy workflows (`WYA-*/.github/workflows/deploy.yml`, `luna-stylist-main/.github/workflows/deploy.yml`), but GitHub only executes workflows located in the repository-root `.github/workflows/`, so those files will not run from this monorepo as-is. They need to be moved to the root (with `paths:` filters and a `working-directory`) or the projects deployed from their own repos.

Planned CD work:

1. Build and publish gateway + frontend images (GHCR) on merge to `main`.
2. Run Playwright E2E against a compose stack in CI.
3. Extend CI to BATISSE, WYA, TryOn, and VELARIS test suites with per-project path filters.
4. Staging deploy on merge, production deploy on tagged release, with required approval.
5. Pin secrets (`INTEGRATION_JWT_SECRET`, DB credentials) in GitHub Environments; never in the repo.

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
- **World scope.** All 24 catalogue destinations are now in the playable game shell on one continuous street network: the Lane plus East/West Avenues (centres x=±48) and North Avenue (z=-84) (`game/world/district.ts`, `destinations.ts`), spaced so every interior lot fits behind its facade without crossing permanent city geometry (unit-tested against all district/Lane colliders). Walking through a door is the transition: the nearest interior builds in place on approach, its colliders/bounds union with the street's, and the player crosses the aligned facade→lobby→venue gaps with position/yaw/pitch/camera untouched — the street stays rendered throughout, Luna and the pet follow through the same gaps, venue NPCs physically walk out to the pavement and back, and E at a door glides the same centre line. Only the nearest interior is built at a time (facades/NPC rigs LOD-cull by distance); Map "Visit" and resume remain explicit teleports. The car drives the whole street network between doors (vehicle-only blockers keep it out of doorways) and parking/driving state survives transitions and reloads.
- **Avatar realism.** Avatar generation is parametric/photo-derived, not photogrammetry; trained reconstruction is an optional upgrade over the operational avatar.
- **Partial multiplayer.** Presence, friends, visits, chat/emotes, shared activities, role-aware shared layouts, venue-scoped chat/activities, remote avatars/companions/pets inside venues, and conflict-safe real-time shared editing (live cursors, selection and transforms over the presence socket, versioned merge on save) work. Full movement sync between every scene and horizontal presence scaling remain incomplete (database outbox is the verified transport; Redis is optional).
- **External model features.** VELARIS trained classifiers, photoreal avatar reconstruction, live providers and Redis are optional upgrades over operational local paths.

---

## Roadmap

1. Deepen city life in the merged lots: shopper/staff routines that cross multiple venues, yard/alley dressing behind facades, and skyline-scale LOD for the expanded avenues.
2. Deepen NPC daily routines: schedules, shop staff/shopper behaviour, richer conversations and reactions to events and visitors.
3. Deepen Luna: object/NPC-specific actions in every location, multi-step command execution, and continued conversational memory (local replies remain the offline fallback).
4. Improve photo-derived avatar reconstruction/facial identity and garment fit (trained reconstruction stays an optional upgrade).
5. Finish CD: image publishing, E2E in CI, staging/production deploys (see [CI/CD](#cicd)).
6. Re-run and record a clean full regression with live WYA/TryOn/VELARIS where available.
7. Wire optional VELARIS/reconstruction/Luna provider upgrades when compatible weights/credentials are available.

---

## License

This repository contains multiple components with their own licenses/terms. Check each project directory before reuse. In particular, WYA is source-available under PolyForm Strict 1.0.0 (see `report/WYA-Whats-Your-Aesthetic-main/LICENSE.md`). Project documentation (everything except the `README.md` files, which stay with their projects) lives under `report/` — see `report/DOCUMENTS_INDEX.md`.
