# ORVYNE Multiplayer Acceptance

**Date**: 2026-12-12
**Status**: PARTIAL (improved)

## What was inspected

- `ar-vr/backend/app/presence.py`, `presence_store.py`
- `ar-vr/frontend/src/lib/presence.ts`, `hooks/usePresence.ts`, `hooks/WorldHud.tsx`, `components/ThreeViewer.tsx`, `components/SocialPanel.tsx`
- `ar-vr/backend/app/creation_studio.py`, `ar-vr/frontend/src/pages/StudioPage.tsx`
- `ar-vr/tests/test_presence.py`, `test_presence_distributed.py`, `test_presence_multiprocess.py`, `test_home_visit_access.py`, `test_creation_studio.py`
- Playwright `multiplayer.spec.ts`, `presence.spec.ts`, `home-visit.spec.ts`, `shared-activity-ui.spec.ts`

## What is implemented

| Requirement | State |
|---|---|
| Friend presence | implemented (presence hub + social panel) |
| Online/offline transitions | join/leave events, stale-session pruning (45 s TTL) |
| Invitations | implemented via friends/visit flow |
| Home visits | permissioned, revocable, host-scoped |
| Shared venue visits | **implemented** (`venue:<id>` scopes; remote avatars, Luna and pets rendered in venues) |
| Role-aware permissions | shared creations expose owner/editor/viewer |
| Shared world layouts | persisted and visible to collaborators |
| Collaborative editing | **near-real-time** (5 s poll; clean editors auto-adopt, dirty editors preserve work and explicitly reload) |
| Conflict handling | optimistic version checks plus client auto-adopt/preserve with explicit reload |
| Remote Luna presence | companion/pet cosmetics shared; rendered by the world viewer **and inside venues** |
| Messaging | chat and emotes, sanitised and bounded |
| Reconnection | exponential backoff + reconnect snapshot |

## Distributed architecture

- Presence state and an append-only event outbox live in the coordination database by default; the database transport is verified. The Redis adapter is an optional lower-latency transport and is unverified only because no broker is installed here; it is not required for multiplayer.
- A `PresenceBridge` per process polls the outbox and delivers remote events to local sockets.
- Two gateway processes can therefore exchange presence without a broker.

## What was tested

| Test | Result |
|---|---|
| `test_presence.py` (single process, validation, chat/emotes, activities, reconnect) | passed |
| `test_presence_distributed.py` (two hubs over one database, leaves, replacement, companion, pruning) | passed |
| `test_presence_multiprocess.py` (two real gateway processes) | passed |
| `test_home_visit_access.py` | passed |
| Creation permissions and role-aware listing | passed |
| Two-user browser multiplayer specs | passed (2026-12-12) |
| `venue-presence.spec.ts` (two accounts in one venue: avatars, Luna, pets, chat, shared activity) | passed |
| `studio-collab-sync.spec.ts` (two editors; auto-adopt clean, preserve dirty, explicit reload) | passed |
| `venue-multiplayer-performance.spec.ts` (three clients in one venue) | passed; ~54-60 fps, ~403-435 draws, ~32-33 MB heap per client |
| Redis contract | **skipped** (no package/broker) |

## Security and isolation

- Presence payloads are clamped and allow-listed.
- Companion sharing is owner-controlled; private memories, reminders, speech and AI context are never shared.
- Home scopes require server-side visit-session validation.
- Creations require a role; viewers cannot edit.
- Two accounts cannot see each other's private layouts.

## Known limitations

1. Venue presence is real, but movement is not synchronised across one seamless city map; each venue/session remounts at its own spawn.
2. Shared editing is polling-based (5 s), not cursor-level co-editing; there is no presence list of who is currently editing.
3. Redis is an optional transport and remains unverified without a broker; the verified database outbox is the default and requires no extra infrastructure.
4. Manual multi-host verification outstanding (automated two-process test only).
5. Remote companion rendering is browser-verified for venue and mall presence; cross-venue position continuity is not carried.

## Remaining blockers

- No external blocker. Remaining items are engineering: cursor-level co-editing, whole-world multi-user performance and full movement sync.
- Redis is an optional performance upgrade, not a blocker; the verified database outbox already provides cross-process delivery.

## Status

**PARTIAL.** Distributed presence, ownership isolation, shared persistent layouts, venue-scoped presence (avatars/Luna/pets/chat/activities) and conflict-safe shared editing are verified. Cursor-level co-editing, whole-world movement sync and horizontal presence scaling remain open.
