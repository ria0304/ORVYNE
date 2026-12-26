# Asset Licences (Phase 6)

## Summary
- External 3D character model files added: **none**.
- External textures/audio added by this phase: **none**.

## In-repo procedural characters/animation (used)
| Asset | Source | Author | Licence | Files | Modifications |
|---|---|---|---|---|---|
| Procedural rigged avatar + animation states | This repository (original code) | ORVYNE repo contributors | Project code (no third-party asset) | `ar-vr/frontend/src/lib/avatar.ts`, `ar-vr/frontend/src/game/avatar/animationState.ts`, `ar-vr/frontend/src/game/world/characterLife.ts`, used by `world/systems/PlayerController.ts`, `world/laneNpcs.ts`, `world/venueLife.ts`, `world/remotePlayers.ts`, `world/echoes.ts` | Existing/maintained in-repo; no external import |

## Street/asset note
- “One street” visuals are procedural scene geometry/materials in `ar-vr/frontend/src/game/world/*` (no imported mesh packs).

## Import rule (future)
For every external asset record: name, source URL, author, licence (CC0/CC-BY/etc.), exact files, modifications. Do not add unlicensed assets.
