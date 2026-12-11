# Remaining Vision Implementation Plan

**Date**: 2026-12-11
**Baseline**: 562 gateway tests passing (9 skipped), 444 frontend tests passing, typecheck and build green.

This plan follows the required dependency order. Each stage lists the work that is done, what remains, and the acceptance evidence that already exists.

## Stage 1 — Audit and baselines (DONE)

- Eight subsystems inspected; see `remaining-vision-gap-audit.md`.
- Full gateway and frontend suites run green before changes.
- Known skips are recorded (live downstream smoke, Redis).

## Stage 2 — Multiplayer foundation (PARTIAL)

Done:
- Shared presence state and an append-only event outbox backed by the coordination database (`presence_store.py`).
- Cross-process `PresenceBridge`; automated tests run two hub instances and a test that starts two real gateway processes.
- Heartbeats, 45 s session TTL, stale-session pruning, reconnect snapshots.
- Companion and pet presence fields in the protocol with server-side owner visibility checks.
- Shared venue layouts: list responses now include the caller's role; the venue loader prefers owned → editor-shared → any shared layout and blocks editing of viewer-only layouts.

Remaining:
1. Redis transport verification against a real broker (adapter exists, test skipped).
2. Venue-scoped presence (venues are not in `ALLOWED_SCOPES`).
3. Real-time collaborative building edits (conflict resolution, per-object ownership). This requires a protocol design before code.

## Stage 3 — Luna reliability (PARTIAL)

Done:
- Single persisted Luna per account with a unique index; two users are independent.
- Deterministic follow/steering/recovery, wait/resume/summon, appearance persistence.
- Luna follows inside venue scenes with the venue's own colliders; she is disposed with the scene.
- Remote companion presence is normalized and rendered for other players.

Remaining:
- One provider-backed live chat turn (needs `OPENROUTER_API_KEY`, `LUNA_CHAT_MODE=live`).
- Navmesh pathfinding if obstacle fields become denser than the steering solver handles.
- Venue-to-venue continuity keeps identity but not position (each venue remounts).

## Stage 4 — Virtual neighbourhood (PARTIAL)

Done:
- All 24 catalogue destinations have distinct blueprints with their own palettes, layout, props and interactives.
- Every venue builds, disposes and has a spawn clear of prop colliders (a new test caught and fixed four overlapping spawns).
- Browser test verifies every catalogue card offers a 3D venue and that enter → edit → save → return → exit works.

Remaining:
- Avatar and companion presence inside venues (depends on Stage 2 scope work).
- NPC inhabitants inside venues.
- Repeated enter/leave memory measurement.

## Stage 5 — Avatar and TryOn (PARTIAL)

Done:
- Persistent avatar identity and outfit data.
- Reconstruction pipeline stages and provider gating; readiness reports exact missing resources.
- Cloth relaxation now includes bending constraints, wind/inertia, and quality presets; garment draping uses them.

Remaining:
- Install a trained reconstruction model and run one verified inference.
- Link the cloth solver to live avatar animation deltas (the `inertia` input exists but is not yet fed from the animation loop).
- Self-collision and a CatVTON photoreal path.

## Stage 6 — VELARIS ML (BLOCKED)

Done:
- Adapter interface, registry, readiness checks, validation and honest deferred states.
- Existing jewellery design and GLB visualisation preserved.

Remaining:
- Obtain/train checkpoints, install the PyTorch stack, run one real classification, then mark the adapter verified.

## Stage 7 — Performance (PARTIAL)

Done:
- Shared LOD/frustum/caching policy applied to the main world and venues.
- Real measurements from the venue and editor renderers (see `world-performance-report.md`).

Remaining:
- Whole-world budget under multiplayer load.
- Repeated transition leak test.
- GPU usage measurement (the environment exposes only renderer counters).

## Stage 8 — Cross-platform interaction (PARTIAL)

Done:
- Gamepad helpers; venue movement/look/interact/exit; editor camera.
- Touch movement pad, pointer look, touch joystick in the world, OrbitControls touch.

Remaining:
- Controller UI navigation (menus, inventory, customisation, building tools).
- Remappable bindings.
- Hardware controller test (TEST BLOCKED here).

## Stage 9 — Final integration and regression (DONE for this session)

- Full gateway suite, full frontend suite, typecheck, build, venue browser tests and performance spec all run in this workspace.
- Remaining blockers are documented in `remaining-vision-final-status.md`.

## Priority order for the next engineer

1. Venue-scoped presence + shared building protocol (unlocks multiplayer depth).
2. Controller UI navigation and remapping (unlocks accessibility).
3. Whole-world performance harness with repeated transitions.
4. Model provisioning for avatar/TryOn/VELARIS once hardware and weights exist.
