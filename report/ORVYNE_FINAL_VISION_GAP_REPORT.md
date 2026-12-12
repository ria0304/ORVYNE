# ORVYNE Final Vision Gap Report

**Date**: 2026-12-11
**Method**: original-vision weighted scoring. Each category is rated from verified behaviour (tests, browser runs, measurements), not from code volume, route count or feature claims.
**Overall status**: PARTIAL

> **2026-12-12 update**: In-venue travel now connects all 24 destinations (category/text-filtered Travel panel), Luna's `studio` command opens the Studio through routing, and the 2026-12-12 regression is green (gateway 571 passed/9 skipped; frontend 534 passed/75 files; targeted Playwright 9 passed/5 skipped plus looks-sync 1 passed).
>
> **2026-12-12 later update**: The two largest unblocked multiplayer gaps are now implemented and browser-verified. Venues are presence scopes: visitors see one another's avatars, shared Luna companion and pets, chat/emote, run shared activities, and ambient NPCs answer a short scripted line on E. A three-client venue baseline records ~54-60 fps with roughly 400-435 draw calls. The Studio synchronises shared creations with a 5 s poll; clean editors adopt newer versions automatically, while editors with unsaved work keep it and must explicitly reload. Two Playwright tests cover both behaviours. This raises the persistent-world, destinations and multiplayer categories, but the weighted score below is retained as the 2026-12-11 baseline for comparability.

## Weighted score

| Category | Weight | Completion | Earned | Status | Evidence |
|---|---:|---:|---:|---|---|
| Persistent world and neighbourhood | 15% | 75% | 11.25 | PARTIAL | walkable home, mall, district, 24 venues, persistent DB state, in-venue travel; no venue-scoped multiplayer presence, world not fully seamless |
| BATISSE and home building | 10% | 90% | 9.00 | PARTIAL | floor plan → 3D home browser journey, furniture placement/persistence, GLB export; live service quality varies |
| Avatar identity and reconstruction | 10% | 50% | 5.00 | PARTIAL | persistent parametric/photo-derived identity, outfits, rig; reconstruction BLOCKED (no model/GPU) |
| Luna companion | 10% | 70% | 7.00 | PARTIAL | identity, follow, recovery, commands, reminders, remote presence, venue presence; live AI UNVERIFIED |
| WYA wardrobe | 8% | 80% | 6.40 | PARTIAL | full browser station journey 3/3 after fix; live WYA service not exercised here |
| TryOn | 8% | 60% | 4.80 | PARTIAL | image fitting + parametric 3D preview + cloth relaxation (bending, collision, wind); no CatVTON, no self-collision |
| VELARIS | 7% | 60% | 4.20 | PARTIAL | design, materials, gemstones, 3D GLB visualisation; trained classifiers BLOCKED |
| Destinations and exploration | 10% | 85% | 8.50 | PARTIAL | all 24 entered in a real browser with unique ids, fps, Luna, clean exit; no NPCs/presence inside |
| Multiplayer and shared world | 10% | 55% | 5.50 | PARTIAL | cross-process presence, two-process test, shared activities, role-aware shared layouts; no live co-editing, no venue presence |
| Marketplace, economy and inventory | 5% | 75% | 3.75 | PARTIAL | wallet/ledger, marketplace, inventory suites pass; browser coverage limited |
| Stories, creation and memories | 3% | 80% | 2.40 | PARTIAL | creation studio, versions, marketplace, stories, albums, memories timeline; previews/story triggers shallow |
| Performance, reliability and integration | 4% | 70% | 2.80 | PARTIAL | 60 fps venue, 7 MB heap growth over 8 transitions, full suites green; multiplayer load unmeasured |
| **Total** | **100%** | | **70.60** | **PARTIAL** | |

## Interpretation

- **Weighted total: 70.6 / 100.**
- No category is COMPLETE under the strict definition (implemented *and* verified at the level its nature requires).
- The two externally blocked categories (avatar reconstruction, VELARIS ML) still earn partial credit because the surrounding working product (identity, wardrobe, jewellery design) is real and verified; the blocked capability itself earns nothing.
- Multiplayer and TryOn are the weakest unblocked categories and the best targets for the next sprint.

## Why this differs from the earlier 85/100

The earlier number used a 23-capability matrix with different rows and weights (it did not weight reconstruction or ML as heavily, and it excluded several newer capabilities). This report uses the requested original-vision weights, which include blocked model-dependent categories at their actual completion. **The 70.6 is the honest original-vision figure; the 85 is not comparable and should not be read as a higher estimate of the same model.**

## What changed in this sprint

| Change | Verified |
|---|---|
| 16 new destination venues (24/24 coverage) | all 24 entered in Chrome, 45.2 s |
| All-venue build/dispose/spawn test | 9 Vitest tests pass; 5 spawn overlaps fixed |
| WYA journey flake root-caused (selected station not a candidate) | 1/3 failed before → 3/3 passed after |
| Cloth bending constraints, wind/inertia, quality presets | cloth + garment tests pass |
| Controller input in venues, Luna in venues, shared layout roles | typecheck, full suite, venue browser specs |
| Repeated venue transition measurement | 8 cycles, +7 MB heap |
| In-venue travel between all 24 destinations (2026-12-12) | venue coverage + venue studio Playwright pass |
| Saved looks sync from TryOn to the shared avatar (Phase 5) | looks-sync Playwright + unit tests pass |

## Remaining blockers

1. Trained avatar reconstruction checkpoint + dataset + PyTorch + GPU.
2. CatVTON repository, weights, `diffusers`/`transformers`, GPU.
3. VELARIS checkpoints, training data, torch stack, GPU.
4. Live Luna provider key.
5. Redis broker for the optional presence transport.
6. Physical controller and a second machine for manual multiplayer verification.

## Remaining work (unblocked)

1. Controller UI navigation and remapping.
2. Whole-world multiplayer performance harness (a three-client venue baseline exists; the full world is not measured).
3. Feed avatar motion into the cloth solver; add self-collision.
4. Cursor-level co-editing/presence on the editor canvas (the current sync is version polling, not shared cursors).
5. One seamless physical city map linking all venues (travel is currently a menu plus venue-local walking).

## Machine-readable summary

```json
{
  "date": "2026-12-11",
  "model": "original-vision-weighted",
  "weighted_total": 70.6,
  "categories": [
    {"key": "persistent_world", "weight": 15, "completion": 0.75, "status": "PARTIAL"},
    {"key": "batisse_home", "weight": 10, "completion": 0.90, "status": "PARTIAL"},
    {"key": "avatar", "weight": 10, "completion": 0.50, "status": "PARTIAL"},
    {"key": "luna", "weight": 10, "completion": 0.70, "status": "PARTIAL"},
    {"key": "wya", "weight": 8, "completion": 0.80, "status": "PARTIAL"},
    {"key": "tryon", "weight": 8, "completion": 0.60, "status": "PARTIAL"},
    {"key": "velaris", "weight": 7, "completion": 0.60, "status": "PARTIAL"},
    {"key": "destinations", "weight": 10, "completion": 0.85, "status": "PARTIAL"},
    {"key": "multiplayer", "weight": 10, "completion": 0.55, "status": "PARTIAL"},
    {"key": "marketplace_economy", "weight": 5, "completion": 0.75, "status": "PARTIAL"},
    {"key": "stories_creation_memories", "weight": 3, "completion": 0.80, "status": "PARTIAL"},
    {"key": "performance_reliability", "weight": 4, "completion": 0.70, "status": "PARTIAL"}
  ],
  "blocked": ["avatar_reconstruction", "catvton", "velaris_classifiers", "luna_live_ai", "redis_transport"],
  "next_action": "controller navigation and whole-world multiplayer performance"
}
```

## Next recommended action

**Extend presence to venue scopes, then implement collaborative venue editing.** It is the largest unblocked gap, builds directly on the verified distributed presence and role-aware layout foundation, and raises the multiplayer and persistent-world categories without any missing external resource.
