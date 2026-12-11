# ORVYNE Phase 7 Feature Roadmap

**Date**: 2026-12-11
**Scope**: local monorepo only. No GitHub, deployment or remote-service operations were performed.
**Basis**: inspection of the actual source at HEAD plus the Phase 1-4 and Phase 6 reports. No Phase 5
report exists in this workspace, so Phase 5 state was inferred from source and later evidence only.

## 1. Repository audit summary

| Area | Actual state found |
|---|---|
| Gateway | FastAPI app in `ar-vr/backend` with ORVYNE JWT identity, BATISSE/WYA/TryOn/VELARIS adapters, SQLite coordination DB (PostgreSQL supported through the same SQLAlchemy models). |
| Frontend | React 19 + TypeScript + Three.js + Vite. The main world lives in `ThreeViewer.tsx`; the creator surface in `pages/StudioPage.tsx`. |
| Presence | `PresenceHub` (socket owner) + `presence_store` (database outbox, sessions, heartbeats, prune) + `PresenceBridge`. Redis adapter exists but is unverified (no broker/client locally). Cross-process tests start two real gateway processes. |
| Venues | `venues3d.ts` already contains a blueprint for every catalogue destination and a shared procedural asset factory; before Phase 7 nothing in the product UI entered those venues. |
| World editor | `editor.ts` is a complete pure document core (selection, transforms, snapping, undo/redo, groups, clipboard). `StudioPage` rendered controls and a hierarchy but no 3D viewport. |
| Streaming | `worldStreaming.ts` provided LOD, frustum, chunk priority and LRU cache functions with unit tests, but no renderer imported it. |
| Known blockers | VELARIS classifiers, CatVTON, avatar reconstruction and live AI providers need external weights/credentials that are not in this repository. |

Documentation drift was confirmed: the status index described the WebSocket pytest files as
"deadlocked/excluded", but at HEAD they run against real uvicorn (`tests/ws_support.py`) and both pass.

## 2. Prioritised plan

### P0 - correctness and core world
1. Fix the flaky WYA wardrobe browser journey by finding its real race, not by sleeps/skips.
2. Connect destination discovery to the actual 3D venue renderer.
3. Wire the streaming policy into a real Three.js render loop.
4. Keep the full backend and frontend suites green, including the two WebSocket files.

### P1 - flagship experiences
5. Build the Three.js viewport for the world editor (selection, gizmos, snapping, preview, save/reload).
6. Add renderer instrumentation so performance claims are measured, not assumed.

### P2 - ecosystem
7. Events, community threads, story triggers in-world, marketplace 3D previews, mobile/controller input.

### P3 - expansion
8. Per-venue NPC activity and audio, collaborative editing sessions, further visual polish.

## 3. Acceptance criteria used

- A user can enter a destination from the catalogue and walk its real 3D interior with collision.
- A user can select, move, rotate and scale an editor object in a real 3D viewport and save/reload it.
- The streaming policy culls/LODs real scene objects and reports measured FPS/draw calls.
- The WYA journey passes repeatedly (independent, in its serial group and in the full suite) without
  sleeps, removed assertions, skips or retry-only masking.
- Every optional AI capability is reported honestly as NOT_CONFIGURED/DEPENDENCY_MISSING/CHECKPOINT_MISSING
  until a real inference succeeds.
