# ORVYNE Multiplayer Architecture

**Layer 7 deliverable** · Date 2026-12-11 · Evidence: `presence.py`, `presence_store.py`, `tests/test_presence.py`, `tests/test_presence_distributed.py`, `tests/test_presence_multiprocess.py`.

ORVYNE is a social lifestyle world, not a competitive shooter. The multiplayer design is proportional to that: authoritative persistent state, validated presence, and small cooperative activities. No MMO-scale capacity is claimed anywhere in this document; what exists is measured, what is proposed is labelled.

## 1. What is verified today

| Capability | Status | Evidence |
|---|---|---|
| WebSocket presence with JWT query auth | Implemented | `main.py` `/api/world/presence` |
| Payload validation/clamping | Implemented | `presence.sanitize_*` + tests |
| Public scope `mall` and private `home:<host>` with access checks | Implemented | `sanitize_scope`, home-visit validation |
| Cross-process sessions and outbox | Verified | `test_presence_distributed.py`, `test_presence_multiprocess.py` |
| Redis presence transport | Unverified | No broker in workspace; adapter behind same interface |
| Chat, emotes, shared activities (server-owned) | Implemented | `test_presence.py` |
| Shared object ownership/versioning | Not implemented | - |
| Venue-scoped presence | Not implemented | Only `mall` + home scopes |
| Reconnection reconciliation | Partial | Reconnect loop in client; no world-state resync |

## 2. Authority model

```mermaid
flowchart LR
    subgraph Server["Server (authoritative)"]
        IDENT["Identity & permissions"]
        PERSIST["Persistent world state<br/>(home, objects, inventory, economy,<br>social, story, progression)"]
        VALID["Consequential validation<br/>(purchase, object transition,<br>activity completion, trade)"]
        PRES["Presence state<br/>(position snapshot, room, avatars)"]
    end
    subgraph Client["Client (predicted)"]
        MOVE["Local movement & animation"]
        OPT["Optimistic UI"]
    end
    MOVE -->|"coarse snapshot ~4/s"| PRES
    OPT -->|"request"| VALID
    VALID -->|"authoritative result"| OPT
    PERSIST -->|"on enter / periodic"| MOVE
```

- **Server owns**: identity, persistent world state, consequential actions, presence truth.
- **Client predicts**: local movement and animation only.
- **Shared objects**: explicit owner (`user_id` or `world`) and a monotonically increasing `version`; writes require `expected_version` and return `409` on conflict.
- **Private homes**: only shared inside `home:<host>` to users who passed a visit check; never in public scopes.

## 3. Sessions and instances

```mermaid
erDiagram
    WORLD_INSTANCE ||--o{ SESSION_MEMBER : contains
    WORLD_INSTANCE {
        string instance_id
        string destination_id
        string scope
        string authority "server"
        int max_members
        datetime created_at
    }
    SESSION_MEMBER {
        string user_id
        string instance_id
        string role "owner|editor|visitor"
        datetime joined_at
        datetime heartbeat
    }
```

An instance is a running copy of a destination that accepts members: a public venue instance, a private home instance (`home:<host>`), or a collaborative editing instance (creation collaborators). Presence scopes map onto instances. Sessions are stored in the coordination DB (`presence_sessions` today; instance/member rows added additively in the migration).

## 4. Synchronization

```mermaid
sequenceDiagram
    participant C1 as Client A
    participant S as Gateway
    participant C2 as Client B

    C1->>S: WS connect (token, scope)
    S->>S: validate token, scope, access
    S-->>C1: joined (self + current members)
    loop every 250 ms while moving
        C1->>S: update {position, yaw, room, avatar}
        S->>S: clamp + validate
        S-->>C2: broadcast update
    end
    C1->>S: activity_start
    S->>S: verify proximity + membership
    S-->>C1: activity started
    S-->>C2: activity invite
    C2->>S: activity_join
    S->>S: record completion (ActivityEvents)
    S-->>C1: activity completed
    C2-->>C1: reconnect after loss
    C1->>S: WS connect again
    S-->>C1: snapshot of members and activities
```

- Transport: WebSocket; fan-out per scope.
- Rate: client sends at a bounded interval (default 250 ms), server validates and broadcasts.
- Interest: scope (destination instance) is the interest unit; a future spatial interest grid is only needed if a single instance grows large (not now).
- Delta vs snapshot: movement is delta-ish snapshots; join/reconnect is a full snapshot.
- Reconciliation: last-writer-wins per field after validation for ephemeral presence; persistent objects use version checks.
- Reconnection: exponential backoff; the server prunes stale sessions after TTL (45 s today) and re-joining returns a fresh snapshot.

## 5. Conflict resolution

| Data | Strategy |
|---|---|
| Ephemeral player position | Server-clamped last write wins |
| Shared activity membership | Server-owned state machine |
| Collaborative world editing | Explicit ownership + version; optimistic concurrency (409) |
| Private home layout | Owner-only writes; visitors read |
| Economy | DB transaction with locks and idempotency keys |

## 6. Invitations and messaging

Existing social primitives (friend requests, home invites, home visit sessions, notifications, block/mute/report) are the invitation and messaging substrate. World-level invitations reuse them (`home_visit_invites`), with expiry and revocation. Chat inside presence is bounded (280 chars) and validated.

## 7. Security and privacy

- Token in query string for WS is unavoidable in browsers; it is validated exactly like HTTP and never logged.
- Payloads are clamped (`WORLD_LIMIT`, y range, yaw, string lengths, EMOTE/ACTIVITY allow-lists).
- Presence shares only coarse position, room, avatar palette, companion/pet cosmetics the owner allows.
- Home scopes require an active visit session or accepted invite, and honour blocks.
- Display names never leak email (derived handles; legacy rows redacted).

## 8. Scaling path

1. **Now:** single-process hub + DB outbox; multiple gateway processes verified; Redis adapter optional and unverified.
2. **Next:** destination instance rows; per-instance membership; scope routing (`venue:<id>`, `home:<host>`).
3. **Later, only if load tests justify it:** spatial interest management within large instances, dedicated world simulation workers, Redis/NATS fan-out.

Each step is measured; none is assumed.

## 9. Explicit non-claims

- Not an MMO. No claim of thousands of concurrent users per instance.
- No server-side physics or anti-cheat for movement beyond clamping (movement is cosmetic; persistent state is validated).
- No lockstep or rollback netcode; this world does not need it.
