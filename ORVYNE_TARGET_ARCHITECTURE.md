# ORVYNE Target Architecture

**Status:** proposed, evidence-based · **Date:** 2026-12-11 · **Basis:** `ORVYNE_ARCHITECTURE_AUDIT.md`, `ORVYNE_CURRENT_ARCHITECTURE.md`.

ORVYNE is designed as a **persistent world runtime**: a world client, a runtime core, simulation systems, a destination layer, identity systems, world services, multiplayer, persistence, AI, and economy. The individual applications become capabilities reached *inside* the world, not pages outside it.

## 1. Architecture alternatives considered

Three coherent options were compared against the current codebase.

### Alternative A - "Service mesh with a web shell" (evolution of today)
Keep the gateway + downstream services, improve the dashboard, add more 3D.

- Complexity: low to add, high to keep coherent.
- Performance: fine; no world simulation cost.
- Multiplayer: presence only.
- Persistence: already good.
- Development effort: lowest short-term.
- Reliability: high (little changes).
- Scalability: scales as a web app.
- Compatibility: perfect.
- Migration risk: very low.
- **Verdict: rejected.** It does not satisfy the core requirement: there is no world runtime, no destination lifecycle, no unified activity model. It is the current state with polish.

### Alternative B - "Rewrite the client on a game engine (Unity/Unreal/Godot web export)"
Replace the React/Three.js client with a real game engine.

- Complexity: very high (new language, new toolchain, rebuild 12k lines of world UI + 22k lines of lib).
- Performance: excellent for large scenes.
- Multiplayer: engine networking available.
- Persistence: must re-bridge everything to the gateway.
- Development effort: very high (months).
- Reliability: regression risk across every verified feature.
- Scalability: strong.
- Compatibility: none with the existing frontend or its 444 tests.
- Migration risk: extreme.
- **Verdict: rejected.** No detailed justification can outweigh discarding a working, tested client and the React/Three.js stack the product is built around; the task constraints explicitly forbid it without detailed analysis.

### Alternative C - "World Runtime in the existing client + world session in the gateway" (selected)
Keep React/Three.js and FastAPI, but introduce a **world runtime** layer in the client (scene, player, entity, interaction, event dispatch, destination lifecycle) and a **world session** contract in the gateway (destination sessions, unified activity events, server-owned journey state), reusing the existing coordination DB and services.

- Complexity: moderate, bounded, incremental.
- Performance: unchanged rendering; small extra bookkeeping.
- Multiplayer: extends the verified presence/outbox design with destination scopes and server-owned session state.
- Persistence: reuses the coordination DB; additive tables only.
- Development effort: staged, each stage shippable.
- Reliability: existing tests keep running; new subsystems are pure modules with tests.
- Scalability: same operational profile as today; capacity claims stay measured.
- Compatibility: high - no stack replacement.
- Migration risk: controlled by a strangler pattern.
- **Verdict: selected.**

Selection summary: C is the only option that changes the *architecture* (runtime, destination lifecycle, event contract, world session) while preserving the verified platform. A changes nothing structural; B discards the platform.

## 2. Target structure

```mermaid
flowchart TB
    subgraph Client["Layer 1 · World Client (React 19 + Three.js)"]
        RENDER["Rendering, camera, animation, audio, accessibility"]
        CONTROLS["Player controls & input (keyboard, gamepad, touch)"]
        HUD["HUD, inventory & station surfaces"]
        COMPONENTS["Reusable scene components"]
    end
    subgraph Runtime["Layer 2 · World Runtime (frontend/src/world)"]
        WR["worldRuntime - active scene, player, entities,<br/>interaction, event dispatch"]
        EV["worldEvents - typed envelope + bus"]
        DEST["destinationRegistry + destinationSession<br/>(discover→load→init→enter→interact→persist→exit→unload)"]
        ACT["activityBridge - world activity → progress"]
        Q["interactionRouter"]
    end
    subgraph Sim["Layer 3 · Simulation Systems"]
        MOV["movement"] --- COL["collision/physics"] --- ANIM["animation"] --- VEH["vehicles"]
        NPC["NPC behaviour"] --- ENV["environment"] --- TIME["time & activity"]
        SOC["social presence"] --- EVT["world events"]
    end
    subgraph Identity["Layer 5 · Identity & Player"]
        ID["user identity"] --- AV["avatar identity (authoritative)"] --- INV["inventory"] --- PREF["preferences"]
    end
    subgraph Services["Layer 6 · World Services (gateway + downstream)"]
        BAT["BATISSE home & construction"]
        WYA["WYA wardrobe & fashion"]
        TRY["TryOn fitting"]
        VEL["VELARIS jewellery"]
        LUN["Luna companion"]
        GAL["Galleria & marketplace"]
        STO["Stories & albums"]
        CRE["Creation Studio"]
    end
    subgraph Net["Layer 7 · Multiplayer & Networking"]
        SESS["World session / instance"]
        PRES["Presence hub + outbox"]
        AUTHZ["Authority & ownership"]
    end
    subgraph Data["Layer 8 · Persistence"]
        CDB[("Coordination DB (Postgres/SQLite)")]
        DDB[("Per-service storage")]
    end
    subgraph AI["Layer 9 · AI & Companion"]
        REG["Model registry & readiness"] --- INF["Inference adapters"] --- FB["Deterministic fallbacks"]
    end
    subgraph Eco["Layer 10 · Economy"]
        WAL["Wallet & ledger"] --- MKT["Marketplace"] --- OWN["Ownership & permissions"]
    end

    Client --> Runtime
    Runtime --> Sim
    Runtime --> Identity
    Runtime -->|"world contracts / HTTP + WS"| Services
    Runtime --> Net
    Services --> Data
    Net --> Data
    Services --> AI
    Services --> Eco
```

## 3. Layer responsibilities

| Layer | Owns | Must not own |
|---|---|---|
| 1 World client | Rendering, input, HUD, audio, accessibility | Business rules, persistence |
| 2 World runtime | Active scene/player/entities, interaction routing, event dispatch, destination lifecycle | Domain data, network transport details |
| 3 Simulation | Movement, collision, animation, vehicles, NPCs, environment, time, social, world events | UI layout |
| 4 Destinations | Descriptor registry, scene components, lifecycle | Per-destination bespoke logic |
| 5 Identity | User, avatar (one authority), home ownership, inventory, preferences, social identity | Auth token issuance details |
| 6 World services | BATISSE, WYA, TryOn, VELARIS, Luna, Galleria, Marketplace, Stories, Albums, Creation Studio | World rendering |
| 7 Multiplayer | Sessions, presence, instances, membership, sync, invitations, messaging, ownership/versioning | Private home content sharing |
| 8 Persistence | State classification, replication, consistency, transactions | UI |
| 9 AI | Model registry/readiness, adapters, queue, timeouts, fallbacks, privacy | Blocking the world |
| 10 Economy | Wallet, ledger, inventory, marketplace, purchases, ownership | Visual-only rewards |

## 4. Layer 4 - destination architecture

Every destination is a data-driven descriptor conforming to one contract:

```ts
interface DestinationDescriptor {
  id: string                 // stable world id
  name: string
  category: 'residential' | 'commercial' | 'recreational' | 'cultural' | 'personal'
  kind: 'interior' | 'exterior' | 'home'
  blueprintId: string        // scene component source
  spawn: { x: number; y: number; z: number }
  capabilities: string[]     // services reachable here (wardrobe, tryon, velaris, luna…)
  activities: ActivityDefinition[]
  presenceScope: 'public' | 'personal' | 'private'
  streamRadius: number
}
```

All destinations go through one lifecycle (`destinationSession`):

```mermaid
stateDiagram-v2
    [*] --> Discovered: catalogue lookup
    Discovered --> Loading: enter()
    Loading --> Initializing: scene built
    Initializing --> Active: spawn placed, entities registered
    Active --> Active: interact(event)
    Active --> Persisting: significant change / exit
    Persisting --> Exiting: state written
    Exiting --> Unloaded: resources disposed
    Unloaded --> [*]
    Loading --> Failed: error
    Failed --> Unloaded: dispose
```

Reusable components (shell, colliders, interactives, props, ambient NPC layer, streaming policy) are shared; a destination supplies a blueprint and capabilities, not a new implementation. This prevents "24 unrelated implementations".

## 5. Layer 2 - runtime boundaries

The runtime is a small orchestrator, never a monolith. Its public surface:

```ts
interface WorldRuntime {
  enter(destinationId: string): Promise<void>
  exit(): Promise<void>
  dispatch(event: WorldEvent): void
  subscribe(listener: (event: WorldEvent) => void): () => void
  readonly state: RuntimeState   // active destination, player, entity count
}
```

Subsystems receive narrow dependencies (a clock, an input source, an event sink, a persistence port).

## 6. Identity authority

- One user identity: the gateway account (`accounts.id`), carried as the ORVYNE JWT.
- One avatar identity: `avatar_profiles` is authoritative for type, palette and model spec; every surface (home, street, mall, fitting room, wardrobe, jewellery, studio) reads the same identity via `avatarIdentity.ts` surface mapping.
- Downstream services receive derived context, never independent identities.

## 7. Progression as world activities

Activities are declarative:

```ts
interface ActivityDefinition {
  id: string
  label: string
  category: 'construction' | 'wardrobe' | 'fitting' | 'exploration' | 'creation' | 'social' | 'narrative' | 'world-building'
  destinationKinds: string[]
  trigger: string           // world event kind
  progressionEvent: string // server progression event kind
  xp: number
}
```

Examples: building a house → construction; creating an outfit → wardrobe; trying clothing → fitting; visiting the jewellery boutique → exploration; creating jewellery → creation; meeting a friend → social; completing a story → narrative; creating a venue → world-building. The bridge maps world events to the existing server progression model; nothing is forced to grind.

## 8. What stays the same

- React 19, TypeScript, Three.js, Vite, FastAPI, SQLAlchemy, the coordination DB, the four downstream services, the JWT auth boundary, the presence hub/outbox, the wallet ledger.
- Existing tests remain the regression net; the redesign adds to them.

## 9. What changes

- The frontend becomes a world client with a runtime layer and an explicit destination lifecycle.
- The gateway gains a world-session/activity contract and server-owned journey state.
- Gameplay progression is unified across client journey, activity history and mastery.
- Multiplayer gains destination scopes and shared-session state on top of the verified presence design.

Detailed decisions are in `ORVYNE_ARCHITECTURE_DECISION_RECORDS.md`; runtime internals in `ORVYNE_WORLD_RUNTIME_DESIGN.md`; data in `ORVYNE_DATA_AND_PERSISTENCE_ARCHITECTURE.md`.
