# Multiplayer Distributed Synchronisation Report

**Date**: 2026-12-11
**2026-12-12 clarification**: the Redis adapter is optional, not a blocker. The database outbox is the verified default transport and needs no broker; Redis is only an unverified lower-latency upgrade when a broker is present.
**Sources**: `ar-vr/backend/app/presence.py`, `presence_store.py`, `ar-vr/frontend/src/lib/presence.ts`, `hooks/usePresence.ts`, `components/ThreeViewer.tsx`, `ar-vr/tests/test_presence*.py`

## 1. Architecture

```
WebSocket clients ──► PresenceHub (one per gateway process)
                         │  local socket fan-out
                         ▼
                 PresenceStore (shared)
                 ├─ DatabasePresenceStore (default, verified)
                 └─ RedisPresenceStore (optional, unverified)
                         ▲
                 PresenceBridge (polls the outbox, delivers remote events)
```

- **Hub**: owns sockets for one process, validates and clamps every field (`position`, `yaw`, `room`, `display_name`, avatar palette, companion/pet cosmetics).
- **Store**: shared presence sessions and an append-only event outbox. The database adapter uses the existing coordination database (SQLite locally, PostgreSQL in deployment), so no extra infrastructure is mandatory.
- **Bridge**: polls the outbox (150 ms), delivers events from other instances, heartbeats locally owned sessions (10 s) and prunes stale ones.
- **Limits**: 45 s session TTL, 1 h event retention, 16 KiB maximum event payload, 64 players, 4 KiB client message limit.

## 2. What is synchronised

| Data | Shared | Notes |
|---|---|---|
| Avatar position, yaw, room | yes | clamped to world bounds |
| Display name, avatar type/colours | yes | no biometric data |
| Luna companion cosmetics + mode | yes | only when the owner's `share_in_presence` is on; gateway strips it otherwise |
| Pet cosmetics | yes | species, name, coat colour, accessory |
| Chat and emotes | yes | one line, 280 chars, printable only |
| Shared activities | yes | server-authoritative state and participants |
| Presence sessions / heartbeat / stale pruning | yes | cross-process via the store |
| Shared venue layouts | yes, persisted | owner/editor/viewer roles returned by the list API |
| Real-time building edits | **no** | not implemented |

Private memory, reminders, speech and AI context are never part of a presence payload.

## 3. Shared building state

- Creations are owned by one user and can be shared with collaborators (`CreationCollaborators` with roles).
- `GET /api/creations` now returns the caller's `role` for every row. The venue loader prefers an owned layout, then an editor-shared layout, then any shared layout, and labels it in the venue ("… · your layout" / "shared as editor" / "shared as viewer").
- Viewer-shared layouts open read-only; the "Edit venue" action is hidden and the edit entry point refuses to run.
- Changes are persisted through the existing creation-studio API and become visible to collaborators on their next load.
- **This is shared persistent state, not live co-editing.** Two users can see the same saved building, but they cannot see each other's edits in real time.

## 4. Remote companions

- The protocol carries companion and pet cosmetics for each player.
- The frontend normalises them (`normalizePresenceCompanion`, `normalizePresencePets`) with strict allow-lists and bounds, and the world renderer displays a companion beside each remote avatar.
- Ownership isolation is server-side: a player's presence entry is keyed by their authenticated user id, companions are cosmetic copies with no control channel, and one user cannot command or duplicate another's companion.
- Two users always have independent companion rows (unique `user_id` index, verified by `test_luna_companion.py`).

## 5. Reconnection and failure handling

- Reconnect uses exponential backoff (0.5 s → 8 s) on the client.
- On reconnect the server sends a `reconnect` snapshot with the player's state, and the hub rebuilds the welcome snapshot from the shared store.
- A second connection for the same user replaces the first across processes; the old session is closed.
- Stale sessions are pruned after the TTL; events are pruned after retention.

## 6. WebSocket test lifecycle

The previously reported Starlette TestClient deadlock was traced to a `Session` reused after being closed in the presence handler, leaking pooled connections until pool exhaustion. The handler now uses short-lived sessions. `test_presence.py` and `test_home_visit_access.py` run inside the full suite without hanging. No test was removed or skipped to achieve this.

## 7. Verification

| Test | What it proves | Result |
|---|---|---|
| `test_presence.py` | single-process presence, validation, chat/emotes, activities, reconnect | passed |
| `test_presence_distributed.py` | two hubs over one database: updates, leaves, replacement, companion visibility, stale pruning, Redis contract (skipped) | passed |
| `test_presence_multiprocess.py` | **two real gateway processes** exchange presence events | passed |
| Full gateway suite | no regression | 562 passed, 9 skipped |

The Redis integration test is **skipped**: the `redis` package and a broker are unavailable. `RedisPresenceStore` is therefore **UNVERIFIED**, not working. `presence_store_status()` reports exactly that.

## 8. Remaining gaps

1. Redis adapter verification against a real broker.
2. Venue-scoped presence (venues are not in the allowed scope list) so users can see each other inside the 24 venues.
3. Real-time collaborative editing with per-object ownership, versioning and conflict resolution.
4. Manual multi-host verification (the automated test uses two local processes).
