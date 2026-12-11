# ORVYNE Implementation Roadmap

**Date**: 2026-12-11
**Status**: PARTIAL
**Principle**: integration and player experience before new disconnected features.

## Current foundation

- Gateway + five independent services, one ORVYNE identity.
- Persistent homes, avatars, furniture, inventory, world objects, creations, social data and Luna identity.
- 24 destinations with real 3D venues, verified in-browser.
- Distributed presence over the coordination database with a Redis adapter (unverified).
- Station workspaces for WYA, TryOn and VELARIS with stubbed downstream journeys passing.

## Workstreams

### 1. Shared world (highest value, unblocked)
1. Add venue scopes to the presence allow-list with authorization checks.
2. Render remote avatars and companions inside venues.
3. Design a collaborative edit protocol: per-object ownership, optimistic versions, presence cursor, conflict resolution.
4. Verify with two isolated accounts.
5. Add Redis transport verification when a broker exists.

### 2. Companion
1. Verify one live Luna chat turn when a provider key exists.
2. Keep position continuity across venue transitions.
3. Add navmesh if dense obstacle fields exceed the steering solver.
4. E2E for remote companion rendering.

### 3. Avatar / TryOn
1. Provision a compatible reconstruction checkpoint and GPU; run one real inference through the existing pipeline.
2. Feed avatar animation deltas into the cloth solver; add self-collision.
3. Provision CatVTON for the photoreal try-on path.

### 4. VELARIS
1. Provision the PyTorch stack, checkpoints and training data.
2. Run one real classification and record model version and output.
3. Keep deterministic fallbacks clearly labelled.

### 5. Performance
1. Add whole-world FPS/heap budgets under furniture/NPC load.
2. Measure with multiple remote avatars and companions.
3. Add GPU timing where hardware exposes it.

### 6. Accessibility / input
1. Controller-driven UI navigation.
2. Remappable bindings.
3. Hardware controller test.

### 7. Verification
1. Extend CI to downstream services with path filters.
2. Run the full Playwright suite in CI.
3. Keep the honest status reports updated whenever counts change.

## Dependency order

```
shared world protocol ─┬─ venue presence ── remote companions in venues
                       └─ collaborative editing ── conflict handling ── 2-user acceptance
model provisioning ──── avatar reconstruction / CatVTON / VELARIS classifiers (independent, all blocked on weights+GPU)
input layer ─────────── controller UI navigation ── remapping ── hardware test
```

## Definition of done for the next sprint

- Two users see each other and their companions inside a venue.
- A shared venue layout can be edited by an owner and an editor, with a viewer unable to modify it, verified E2E.
- Whole-world performance is measured under multiplayer conditions.
- Model-dependent features remain explicitly BLOCKED until inference is demonstrated.
