# ORVYNE Data and Persistence Architecture

**Layer 8 deliverable** · Date 2026-12-11 · Evidence: `ar-vr/backend/app/database.py` (78 tables), `mall.py`, `presence_store.py`, `alembic/versions/`.

## 1. Principles

1. One coordination database for world state; downstream databases stay independent (ADR-002).
2. Additive migrations only; no destructive rewrites (existing `_apply_additive_migrations` path continues).
3. Every state has an owner, a lifetime and a consistency requirement.
4. Financial state is transactional and auditable.

## 2. State classification

| Domain | Representative tables | Persistent | Session | Cache | Ephemeral | Replicated |
|---|---|---|---|---|---|---|
| User identity | `accounts`, `users`, `user_profiles` | yes | - | - | - | - |
| Avatar identity | `avatar_profiles`, `avatar_equipped_items` | yes | - | client render cache | - | presence palette only |
| Home ownership | `house_assignments` | yes | - | - | - | - |
| Home layout | `room_saves`, `furniture_saves`, `world_states` | yes | - | GLB geometry cache | - | visit scope (host-authoritative) |
| World objects | `interactive_object_states` | yes | - | optimistic client state | - | per-object version |
| Destination visits | `world_destination_visits` | yes | - | - | - | - |
| Inventory | `inventory_states`, `garment_representations` | yes | - | client hotbar | - | - |
| Economy | `mall_wallets`, `mall_orders`, `mall_order_lines`, `mall_transactions`, `gift_transfers`, `trade_offers` | yes (ledger) | - | balance read | - | - |
| Social | `friend_requests`, `friendships`, `user_blocks`, `user_mutes`, `notifications`, `home_visit_invites`, `home_visit_sessions` | yes | - | - | - | - |
| NPC state | `npc_states` | yes | - | - | - | - |
| Companion memory | `luna_memory`, `luna_messages`, `luna_state`, `luna_companions`, `luna_proactive_*`, `luna_reminders` | yes | per chat | - | - | - |
| Stories | `story_progress` | yes | - | - | - | - |
| Albums/memories | `photo_albums`, `photo_album_items`, `captures`, `memory_favourites` | yes | - | - | - | - |
| Progression | `mastery_progress`, `progression_events`, `activity_events`, `commissions`, `crafting_*` | yes | - | - | - | - |
| Multiplayer presence | `presence_sessions`, `presence_events` | - | yes | - | events pruned | yes (outbox) |
| Player position | `player_state` | yes (last position) | - | local | in-memory frame state | home/venue scope only |
| Vehicle state | `world_states.vehicle_state`, `user_vehicle_sessions` | yes | session rows pruned | - | - | - |

## 3. Ownership

```mermaid
flowchart TB
    subgraph UserOwned["User-owned (owner_id = user)"]
        AV["avatar"]
        HOME["home layout"]
        INV["inventory"]
        WAL["wallet"]
        MEM["Luna memory"]
        STORY["story progress"]
        ALB["albums"]
        PROG["progression"]
    end
    subgraph Shared["Shared / world-owned"]
        DEST["destination catalogue & visits"]
        OBJ["venue object state (per user key)"]
        ACTIV["shared activity state (server)"]
        NPC["NPC schedules"]
    end
    subgraph Derived["Derived / ephemeral"]
        PRES["presence snapshots"]
        POS["current position"]
        CACHE["client render caches"]
    end
```

- Private home data is owned by the host and read by visitors only through a visit check.
- Venue objects are keyed by stable object keys and scoped to the authenticated user (server-authoritative state bag), plus shared activity state owned by the server.
- Avatar identity is one authority (ADR-009).

## 4. Consistency and transactions

| Operation | Requirement | Mechanism |
|---|---|---|
| Purchase / trade / gift | Strong, no partial apply | One locked DB transaction + idempotency key (`mall.py`) |
| Object interaction | Strong per object | Row update with lock, version check |
| Activity completion | Strong, deduplicated | Unique `(user_id, event_id)` index on `activity_events` |
| Progression award | Strong, deduplicated | `dedupe_key` in `progression_events` |
| Presence update | Weak (last-write-wins after validation) | Outbox events with TTL |
| Home layout save | Strong per user | User-scoped row update |
| Journey/quest progress | Strong per user | New `world_journey_progress` row per stage (additive) |

## 5. Replication and caching

- Presence is replicated through the outbox; clients keep a local projection.
- Render assets (GLB, textures, garment meshes) are cached client-side with bounded LRU (`worldStreaming.LruAssetCache`).
- Downstream service results (wardrobe lists, try-on previews) are fetched on demand, not mirrored into the coordination DB except where an existing table already stores a representation (`garment_representations`).
- No cache is authoritative; every cache is invalidatable.

## 6. Migration plan

- Existing tables are untouched.
- New tables (additive): `world_journey_progress`, `world_destination_sessions` (instance/member rows if separated from `presence_sessions`).
- New columns (additive, via `_ADDITIVE_COLUMNS`) only where a table must grow.
- Alembic revisions are added alongside the runtime additive path, mirroring `0001`/`0002`.
- Rollback: dropping new tables/columns is safe because no existing table depends on them.

## 7. Data retention and privacy

- Presence events are pruned (retention window in `presence_store`).
- Luna memory is user-controllable (list, correct, delete, opt-out).
- Chat history is per-user and private.
- No biometric data is shared through presence; only cosmetic palette.
- Offline copies: SQLite dev files and Postgres volumes are runtime data, not build artifacts.
