# ORVYNE World Service Integration

**Layer 6 deliverable** · Date 2026-12-11 · Evidence: gateway domain modules and `services/` adapters, downstream service trees.

Each existing ORVYNE system keeps an independent service boundary and is reached through a well-defined contract. The world client talks only to the gateway (ADR-003); the gateway adapts downstream services.

## 1. Capability map

| Existing system | New role in the world | Contract (gateway surface) | Backing |
|---|---|---|---|
| **BATISSE** | Home & construction simulation | `/api/batisse/*` geometry, GLB; room/furniture APIs | BATISSE service + coordination tables |
| **WYA** | Wardrobe & fashion | `/api/wardrobe/*` | WYA service |
| **TryOn** | Garment fitting & avatar visualization | `/api/tryon/*`, `/api/wardrobe/3d` | TryOn service |
| **VELARIS** | Jewellery boutique & design | `/api/jewellery/*`, `/api/velaris/*` | VELARIS service |
| **Luna** | Personal AI companion | `/api/luna/*` | Gateway Luna modules + WYA provider |
| **Galleria / Mall** | Shopping & commerce | `/api/mall/*` | `mall.py` + wallet |
| **Marketplace** | User-created content & trading | `/api/marketplace/*` | `creation_studio.py` |
| **Stories** | Quests & narrative | `/api/stories/*` | `story_service.py` |
| **Albums** | Memories & photos | `/api/albums/*`, `/api/captures/*` | `album_service.py` |
| **Creation Studio** | World editing & creator tools | `/api/creations/*`, `/api/creators/*` | `creation_studio.py` |
| **Progression** | Activities, XP, titles, commissions | `/api/identity/progress`, `/api/commissions/*` | `progression_service.py` |
| **Social** | Friends, visits, gifts, trades | `/api/social/*`, `/api/economy/*` | gateway + `mall.py` |
| **Presence** | Multiplayer | `/api/world/presence` (WS) | `presence.py`/`presence_store.py` |
| **World objects** | Interactive venue/home objects | `/api/world/objects/*` | `world_objects.py` |

## 2. Adapter contracts

Every downstream adapter follows the same rules (already the house style in `services/`):

```python
async def call(...) -> Result:
    # 1. validate input (no path traversal, bounded payloads)
    # 2. map ORVYNE identity to the downstream identity/token
    # 3. HTTP call with explicit timeout
    # 4. on failure: raise a typed error the gateway surfaces honestly
    # 5. never fabricate a preview/mesh/prediction
```

- Health is reported per service (`services/health.py`, `/api/health` returning `ok`/`degraded`).
- Optional services being down must not stop the world; only the capability degrades.
- Downstream credentials are coordinated by the gateway (`downstream_links`); the browser never sees them.

## 3. Dependency graph

```mermaid
flowchart LR
    subgraph WorldCapabilities
        H["Home (BATISSE)"]
        WD["Wardrobe (WYA)"]
        FIT["Fitting (TryOn)"]
        JEW["Jewellery (VELARIS)"]
        LUN["Luna"]
        SHOP["Galleria"]
        MKT["Marketplace"]
        STO["Stories"]
        ALB["Albums"]
        CR["Creation Studio"]
    end
    AV["Avatar identity"]
    INV["Inventory"]
    WAL["Wallet & ledger"]
    PROG["Progression"]
    SOC["Social"]
    PRES["Presence"]
    OBJ["World objects"]

    H --> OBJ
    WD --> AV
    FIT --> AV
    FIT --> WD
    JEW --> INV
    SHOP --> WAL
    MKT --> WAL
    MKT --> CR
    MKT --> INV
    STO --> OBJ
    STO --> PROG
    CR --> OBJ
    ALB --> CR
    LUN --> H
    LUN --> WD
    LUN --> SHOP
    LUN --> SOC
    SOC --> PRES
    PROG --> H
    PROG --> WD
    PROG --> FIT
    PROG --> JEW
    PROG --> STO
```

Rules visible in the graph:
- Avatar identity is a shared dependency of wardrobe and fitting (one authority).
- Wallet is the only dependency of commerce and marketplace.
- Progression depends on capabilities, never the reverse (no access gating).
- Presence depends on social scopes, not on private data.

## 4. In-world access

A capability is reached through the world, not a separate site:

| Capability | World access |
|---|---|
| Wardrobe | Wardrobe station in the home; fashion venue |
| TryOn | Fitting room station; TryOn venue |
| VELARIS | Display case; jewellery district boutique/atelier |
| BATISSE | Build/edit mode inside the home |
| Luna | Companion present everywhere; dock in home |
| Galleria | Mall interior |
| Stories | Venue landmarks and story NPCs |
| Albums | Capture action in the world |
| Creation Studio | Venue editing through the studio |

A station is a destination capability: entering a station opens a workspace *within the current destination*, preserving world context (which room/venue, which activity).

## 5. Contracts between world runtime and services

```ts
// The client's service port. Implemented by lib/api + world modules.
interface WorldServicePort {
  enterDestination(id: string): Promise<DestinationSnapshot>
  recordActivity(event: WorldEvent): Promise<ActivityResult>
  interactObject(req: InteractionRequest): Promise<ObjectState>
  loadAvatar(): Promise<AvatarIdentity>
  savePlayerState(state: PlayerSnapshot): Promise<void>
}
```

The gateway exposes matching endpoints; the runtime does not care whether a capability is local (coordination DB) or downstream (HTTP adapter).

## 6. Failure semantics

| Downstream | World behaviour |
|---|---|
| BATISSE down | Home falls back to persisted geometry or starter home; upload shows an honest error |
| WYA down | Wardrobe station shows unavailable with retry; world continues |
| TryOn down | Fitting room degrades to 3D garment stand-in or unavailable label |
| VELARIS down | Boutique still explorable; design actions show unavailable |
| Luna provider down | Companion uses deterministic local replies; labelled as fallback |
| Mall DB locked | Purchase returns a typed error; no partial credit |

## 7. Non-goals

- No database merging for convenience.
- No downstream service called directly by the browser.
- No capability hidden behind progression XP or payment to access essential functionality.
