# ORVYNE World Runtime Design

**Layer 2 deliverable** · `ar-vr/frontend/src/world/` · Reference implementation: `worldRuntime.ts`, `worldEvents.ts`, `destinationRegistry.ts`, `destinationSession.ts`, `activityBridge.ts` (added in this redesign, unit-tested).

The runtime is the heart of the redemption from "dashboard with a 3D page" to "world client". It is deliberately small: it coordinates subsystems, it does not implement them.

## 1. Design principles

1. **Modular subsystems, narrow interfaces.** No subsystem reaches into another's internals.
2. **State in refs/stores, not React state per frame.** React renders HUD; the runtime ticks outside the render loop.
3. **Event-driven where appropriate, tick-based where required.** Movement/collision run per frame; progression and persistence run per event.
4. **Data over code.** Destinations, activities and interactives are declarations.
5. **Failure is contained.** A failed destination load unloads safely and returns to the previous destination.

## 2. Runtime composition

```mermaid
flowchart TB
    RT["WorldRuntime (orchestrator)"]
    RT --> CLK["clock (injectable)"]
    RT --> IN["input source<br/>(usePlayerControls / gamepad / touch)"]
    RT --> REG["destinationRegistry"]
    RT --> SES["destinationSession"]
    RT --> ENT["entity registry<br/>(player, NPCs, objects, remote avatars)"]
    RT --> IR["interactionRouter"]
    RT --> BUS["worldEvents bus"]
    RT --> BR["activityBridge"]
    RT --> PER["persistence port<br/>(gateway API)"]
    SES --> REG
    SES --> ENT
    BR --> BUS
    IR --> BUS
    BUS --> PER
```

Injected dependencies (clock, input, persistence) keep the runtime unit-testable without a browser or a server.

## 3. Core types

```ts
type EventSource = 'player' | 'npc' | 'world' | 'service' | 'system'

interface WorldEvent<T = Record<string, unknown>> {
  id: string
  kind: string            // e.g. 'destination.entered', 'object.interacted'
  source: EventSource
  destinationId: string | null
  actorId: string | null
  timestamp: number
  payload: T
}

interface WorldRuntimeState {
  status: 'idle' | 'entering' | 'active' | 'exiting' | 'failed'
  destinationId: string | null
  playerId: string | null
  entities: number
  lastEventId: string | null
}
```

## 4. Destination registry

```ts
interface DestinationDescriptor {
  id: string
  name: string
  category: 'residential' | 'commercial' | 'recreational' | 'cultural' | 'personal'
  kind: 'interior' | 'exterior' | 'home'
  blueprintId: string
  spawn: { x: number; y: number; z: number }
  capabilities: string[]
  activityIds: string[]
  presenceScope: 'public' | 'personal' | 'private'
  streamRadius: number
}
```

The registry validates descriptors (unique ids, known category/kind, finite spawn, non-negative radius) and rejects duplicates. The existing `worldDestinations.ts` catalogue is the source of truth for discoverable places; `venues3d.ts` provides the blueprint for each.

## 5. Destination session lifecycle

```mermaid
sequenceDiagram
    participant U as User
    participant RT as WorldRuntime
    participant R as Registry
    participant S as DestinationSession
    participant P as Persistence (gateway)

    U->>RT: enter('orvyne-museum')
    RT->>R: validate('orvyne-museum')
    R-->>RT: descriptor
    RT->>S: create(descriptor)
    S->>S: load()  (scene components, blueprint)
    S->>S: initialize() (colliders, interactives, spawn)
    S->>P: GET destination visit/state
    P-->>S: persisted state
    S->>S: enter() (player placed, entities registered)
    S-->>RT: active
    RT-->>U: HUD shows destination
    U->>S: interact(object, action)
    S->>P: POST world object interaction (server-authoritative)
    S->>RT: emit('object.interacted')
    U->>RT: exit()
    RT->>S: persist() + exit() + unload()
    S->>P: PUT player position / session state
    S-->>RT: unloaded
```

Lifecycle phases are explicit and each is independently testable. A failure in any phase transitions to `failed` and disposes resources, never leaving half-loaded state.

## 6. Enters and exits are idempotent and ordered

- `enter()` while entering the same destination is a no-op.
- `enter()` while another destination is active first exits it.
- `exit()` when idle is a no-op.
- Events emitted during transitions are queued and delivered after the transition completes.

## 7. Interaction routing

```ts
interface InteractionRequest {
  objectKey: string     // e.g. 'venue:museum:entrance-door'
  kind: string          // door, bench, info_display...
  action: string        // open, sit, read...
  payload?: Record<string, unknown>
}
```

The router:
1. validates against `OBJECT_INTERACTIONS` definitions (shared with `interactions.ts`),
2. applies an optimistic local result for immediate UI,
3. sends the authoritative request to the gateway,
4. replaces local state with the server response,
5. emits `object.interacted` with `changed` and the resulting state.

## 8. Activity bridge

The bridge subscribes to world events and maps them through declarative `ActivityDefinition`s:

```ts
interface ActivityDefinition {
  id: string
  label: string
  category: 'construction' | 'wardrobe' | 'fitting' | 'exploration' | 'creation' | 'social' | 'narrative' | 'world-building'
  trigger: string           // world event kind
  destinationKinds?: string[]
  progressionEvent: string  // server event kind (EVENT_XP_RULES key)
  xp: number
}
```

Mapping examples:

| World event | Activity | Progression event |
|---|---|---|
| `object.interacted` (furniture placed) | construction | `furniture_placed` |
| `station.opened` (wardrobe) | wardrobe | `wardrobe_synced` |
| `station.opened` (fitting room) | fitting | `tryon_generated` |
| `destination.entered` (jewellery) | exploration | `jewellery_displayed` |
| `story.advanced` | narrative | (journey advancement) |
| `presence.activity_completed` | social | `shared_activity_completed` |

The bridge never awards XP locally. It emits a progression intent; the server decides with its existing rules and dedupe keys. The client journey is a projection of server state (ADR-007).

## 7b. Simulation tick

```mermaid
flowchart LR
    I["input sample"] --> M["movement step<br/>(dt clamp)"]
    M --> C["collision resolve"]
    C --> G["ground/ramp snap"]
    G --> A["animation state"]
    A --> N["NPC update<br/>(throttled)"]
    N --> E["environment/time"]
    E --> R["render"]
```

Tick budget: movement and collision every frame; NPC behaviour and environment throttled by distance and interval; progression and network sends event-driven. The runtime exposes a `tick(dt)` entry so tests can drive it deterministically.

## 9. Errors and recovery

| Failure | Behaviour |
|---|---|
| Unknown destination | Reject with a typed error; world stays as-is |
| Blueprint load failure | Session `failed`; previous destination restored |
| Interaction rejected by server | Local optimistic state rolled back; toast |
| Presence socket loss | Reconnect with backoff; local movement continues |
| Luna/model unavailable | Companion degrades to deterministic fallback; world unaffected |

## 10. Performance considerations

- No per-frame React state updates; HUD subscribes at bounded rates.
- Streaming uses the existing `worldStreaming` policy (frustum, LOD, LRU) rather than loading a whole destination.
- Entity registry is a flat map with stable ids; no per-frame allocation of descriptors.
- Destination unload disposes geometries/materials/textures (the existing `disposeObject` helper).

## 11. Integration with the current client

`BatissePage` remains the host during migration, but it becomes a consumer:

- it owns the DOM canvas and passes the renderer to the runtime,
- it delegates destination switching to `worldRuntime.enter/exit`,
- it delegates activity recording to `activityBridge`,
- its station panels become destination capabilities rather than page-level routes.

The runtime is introduced as a sibling module with tests first (done in this redesign), then wired in incrementally (see `ORVYNE_MIGRATION_ROADMAP.md`).
