# Remaining Vision Gap Audit

**Date**: 2026-12-11
**Scope**: `ar-vr/` gateway + frontend, plus the downstream projects it coordinates.
**Method**: repository inspection, existing report cross-check, full test runs, targeted browser runs.

## Baseline measured in this session

| Check | Result |
|---|---|
| Gateway pytest (`PYTHONPATH=backend python3 -m pytest -q`) | **562 passed, 9 skipped, 0 failed** |
| Frontend Vitest (`npm test`) | **445 passed in 60 files** (final re-run) |
| TypeScript (`npx tsc --noEmit`) | **passed** |
| Production build (`npm run build`) | **passed** |
| Playwright venue + editor (`venue-studio.spec.ts`) | **2 passed** |
| Playwright venue/editor performance (`venue-performance.spec.ts`) | **1 passed** |

The 9 backend skips are 8 optional live-downstream smoke tests (require `ORVYNE_LIVE_SMOKE=1` and running WYA/TryOn/VELARIS) and 1 Redis contract test (no `redis` package or broker in this workspace).

## Status matrix

| System | Current implementation | Missing functionality | Dependencies/blockers | Required work | Verification |
|---|---|---|---|---|---|
| **Virtual neighbourhood** | 24 catalogue destinations, each with a procedural 3D venue blueprint (shell, props, colliders, 4+ interactives, entrance, spawn); first-person movement, collision, touch pad, gamepad, streaming/LOD, exit; venue object state shared through `/api/world/objects` | No live avatar/companion presence inside venues; interactions are server-shared but building edits are per-layout; no NPCs inside venues | None for single-user exploration; multiplayer in venues needs the presence protocol extended to venue scopes | Extend presence scopes to venues; verify each venue interactively over repeated enter/leave | `venues3d.test.ts` builds and disposes **all 24** venues; `venue-studio.spec.ts` confirms every catalogue card offers a 3D venue and enter/edit/exit works |
| **Avatar identity** | Parametric + photo-derived avatar, outfit/identity persistence, avatar rig/outfit/identity unit tests; reconstruction pipeline with validate → consent → preprocess → provider gate → mesh validate → GLB export → persist stages | Photorealistic single-image reconstruction; no trained checkpoint or dataset | Missing trained reconstruction model (`ar-vr/backend/models/avatar_reconstruction.pt`) and dataset; no PyTorch; no GPU | Train/install a compatible model, then run one real inference | `test_avatar_generation.py`, avatar identity/outfit/rig Vitest suites pass; reconstruction is provider-gated and reports BLOCKED (`model_readiness.avatar_reconstruction`) |
| **TryOn** | Image-based fitting through the TryOn service plus parametric 3D garment fitting; cloth relaxation with gravity, structural constraints, **bending constraints**, ellipse collision, **wind/inertia acceleration** and **low/balanced/high quality presets** | Self-collision, fabric anisotropy, continuous response to live avatar animation, CatVTON photoreal path | CatVTON weights, diffusers/transformers, GPU are absent | Wire cloth step to live avatar movement; validate against real garment meshes | `clothSimulation.test.ts` (10 tests) and `garmentFit.test.ts` pass; existing TryOn gateway tests pass |
| **VELARIS** | Jewellery design, materials, gemstones, 3D GLB visualisation; modular classifier adapter registry with readiness, input/output validation and deferred status | Trained EfficientNet-type/style/gemstone checkpoints and training data | `torch`, `torchvision`, checkpoints under `Velaris-.../backend/ml/checkpoints`, dataset, GPU | Install/train checkpoints and run one real classification through the VELARIS service | `test_ai_readiness.py` and VELARIS gateway tests pass; `model_readiness.velaris_classifiers` reports the missing resources; no fake predictions |
| **Multiplayer** | WebSocket presence hub, shared DB outbox + bridge for cross-process delivery, heartbeats/stale-session pruning, chat/emotes, shared activities, companion and pet presence fields, shared venue layouts with owner/editor/viewer roles | Redis transport unverified; real-time collaborative venue editing; venue-scoped presence; manual multi-host verification | Redis package/server absent; no second machine | Verify Redis adapter against a broker; extend presence scopes to venues; add operational shared-editing protocol | `test_presence.py`, `test_presence_distributed.py`, `test_presence_multiprocess.py` (two real gateway processes) pass; Redis test skipped |
| **Luna** | One persisted Luna per user (unique index), appearance persistence, follow/steering/recovery, wait/resume/summon, expression/battery state, reminders, briefing, chat mock/live boundary; Luna now follows the owner inside every venue using venue colliders | Live-provider behaviour unverified; full navmesh pathfinding; venue-to-venue continuity is identity-persistent but position resets per venue | `OPENROUTER_API_KEY` and `LUNA_CHAT_MODE=live` for live AI | Verify one live AI turn; add navmesh if complex geometry demands it | `test_luna_companion.py` (single-Luna guarantees), Luna Vitest suites, full gateway suite; venue Luna typechecks and renders in the browser venue test |
| **World performance** | Streaming/LOD policy shared by main world and venues; proxy-geometry LRU cache; performance HUD in venue/editor; rendered-object animation LOD | Whole-world FPS/memory budget under multiplayer and many entities; repeated-transition leak measurement; GPU profiling | Hardware-specific; no profiling harness for the full world | Add transition-loop memory test and multiplayer load test; set budgets from those numbers | Real browser: venue open **1240 ms**, 60 fps, avg 16.67 ms, p95 17.1 ms, 128 draws, 36 MB heap; editor 60 fps, 149 draws, 42 MB heap |
| **Cross-platform input** | Keyboard/mouse; touch movement pad and pointer look in venues; world touch joystick; OrbitControls touch in editor; gamepad movement/look/action/exit in venues and gamepad camera in the editor; edge-triggered actions | Controller UI-menu navigation; remappable bindings; hardware controller test | No physical controller in this environment | Add controller focus navigation and a remapping layer; test with hardware | `input.test.ts` (15 tests) passes; browser tests run keyboard/mouse; controller paths are unit-tested only → **TEST BLOCKED** for hardware |

## What actually works

- Every destination in the catalogue now resolves to a real, non-generic venue blueprint and builds/disposes cleanly.
- Venue exploration, interaction state, layout editing, layout persistence and performance instrumentation are browser-verified.
- Distributed presence across two gateway processes over the shared coordination database is automated-test verified.
- Cross-process shared layouts carry a role so the UI can distinguish owned, editable-shared and read-only-shared layouts.

## What is blocked externally

1. Avatar reconstruction and CatVTON: trained weights, model packages, GPU.
2. VELARIS classifiers: checkpoints, training data, PyTorch stack, GPU.
3. Live Luna AI: provider key and live mode.
4. Redis presence transport: `redis` package and broker.
5. Hardware controller verification: physical device.

## What is not implemented

- Real-time collaborative venue editing.
- Venue-scoped avatar/companion presence.
- Controller-driven UI navigation and input remapping.
- Whole-world multiplayer performance profiling.
