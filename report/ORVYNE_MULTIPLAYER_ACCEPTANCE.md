# ORVYNE Multiplayer Acceptance

**Date**: 2026-12-11
**Status**: PARTIAL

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
| Shared venue visits | **not implemented** (venues are not presence scopes) |
| Role-aware permissions | shared creations expose owner/editor/viewer |
| Shared world layouts | persisted and visible to collaborators |
| Collaborative editing | **not implemented** (no live co-editing) |
| Conflict handling | optimistic version checks on creation updates |
| Remote Luna presence | companion/pet cosmetics shared; rendered by the world viewer |
| Messaging | chat and emotes, sanitised and bounded |
| Reconnection | exponential backoff + reconnect snapshot |

## Distributed architecture

- Presence state and an append-only event outbox live in the coordination database by default; the Redis adapter exists but is unverified.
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
| Two-user browser multiplayer specs | previously passed; not re-run in this session |
| Redis contract | **skipped** (no package/broker) |

## Security and isolation

- Presence payloads are clamped and allow-listed.
- Companion sharing is owner-controlled; private memories, reminders, speech and AI context are never shared.
- Home scopes require server-side visit-session validation.
- Creations require a role; viewers cannot edit.
- Two accounts cannot see each other's private layouts.

## Known limitations

1. No venue-scoped presence, so users cannot meet inside the 24 venues.
2. No real-time collaborative editing; shared layouts sync only on load/save.
3. Redis transport unverified.
4. Manual multi-host verification outstanding (automated two-process test only).
5. No two-user browser verification of remote companion rendering.

## Remaining blockers

- None external for venue presence / live co-editing; these are engineering work.
- Redis broker for the optional transport.

## Status

**PARTIAL.** Distributed presence, ownership isolation and shared persistent layouts are verified; real-time shared world editing and venue presence are not implemented.
