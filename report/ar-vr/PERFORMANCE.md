# ORVYNE performance budgets & measurements (Pack 11, F11.1)

Measured on this machine only (Intel Iris Xe via ANGLE/Mesa, headless Chrome
with `--enable-gpu --use-angle=gl`). Numbers without a load note are not
claims: the same scene has measured anywhere from 6 fps to 60 fps depending
on machine load (concurrent agents/services sharing the CPU).

## Budgets (targets, spawn view, Medium tier)

| Metric | Budget | Measured (latest per row; load noted) |
|---|---|---|
| fps (idle load, spawn view) | ≥ 50 desktop | **60 fps** (HUD + rAF 5s counts 58–60 idle) |
| fps (under heavy parallel load) | ≥ 25 playable | 8–31 observed in multi-worker sweeps; governor auto-steps effects down |
| Draw calls / frame (all passes incl. shadow+composer) | ≤ 700 | **1,210** (12:11, current world; window instancing saved ~80 calls, the concurrent city expansion added far more) |
| Triangles / frame | ≤ 80k | **78,262** (12:11; within the 80k budget) |
| Geometries alive | ≤ 700 | **799** (over budget after the city expansion) |
| Textures alive | ≤ 40 | **50** (over budget after the city expansion) |

## How the numbers were taken

- Debug overlay (F9 or `?debug=1`): `renderer.info` accumulated across all
  composer passes (`autoReset=false`, reset per frame), read at the spawn
  view on the title→play route. 828 calls / 48k tris before the tiny-prop
  shadow cull (meshes with bounding radius × scaleY < 0.35 m no longer cast
  shadows); 630 calls / 42k tris after. Triangles dropped because shadow
  casters stopped rendering into the shadow map.
- Tier fps (3s rAF counts, Pack 2 spec): Low = 60 idle / 42 under 2-worker
  load; High = 60 idle / 37 under load; GPU spec 5s count = 58 idle / 10
  under load. The governor (`createPerfGovernor`, 90 slow frames) blends
  these automatically: pixel ratio steps down, then effects switch off.

## Techniques in use today

- One renderer/scene/loop; direct render on Low tier, bloom composer on
  Medium/High; pixel-ratio caps per tier (1 / 1.5 / 2) + resolution-scale
  setting ceiling.
- Shared geometries/materials for repeated props (unit box/sphere/cylinder
  scaled per mesh, one shared lit-window material, instanced skyline
  windows via a single InstancedMesh).
- Tiny-prop shadow casting culled at build time (measured above).
- **12:04 vs 12:11:** the window-instancing win was measured at 12:04
  (557 calls / 43,384 tris / 594 geometries / 26 textures). At 12:05 the
  concurrent writer expanded the city (East/West Avenues, museum facade,
  district connectors), and the same overlay now reads 1,210 calls /
  78,262 tris / 799 geometries / 50 textures at 54 fps. Geometry and
  texture budgets are now exceeded; the expansion is the writer's work
  and was not reverted.
- Lane window frames and panes are emitted as six InstancedMeshes
  (trim, lit/dark grid panes, trim, lit/dark bay panes) instead of two
  meshes per window: draw calls 630 → 557 and geometries 660 → 594 at
  the spawn view (pack11 debug overlay).
- Points-based particles (footstep dust, seasonal fall) pooled in fixed
  buffers — zero per-frame allocation in those loops.
- Canvas-generated textures only (no downloads); no KTX2/glTF shipped in
  the procedural packs (Pack 2b may add CC0 glTF+meshopt later).

## Known costs / next optimizations (Pack 11 debt)

- Neighbourhood buildings are still individual meshes (now the biggest
  call contributor); instancing repeated facade props (plinths, cornices,
  chimneys) is the next win.
- Shadow map renders casters every frame; static-scene shadow caching is
  not implemented (sun moves, so it would need invalidation logic).
- `WorldCanvas.tsx` (~1,100 lines) bundles input/camera/dust/seasonal
  logic; splitting it is scheduled with the Pack 11 file-size pass.
- No LOD/streaming yet: the whole Lane + house is always resident
  (~660 geometries is acceptable at this world size).

---

## Round 2 (A2) recovery — 2026-12-14 14:23

Baseline at R2 start (dev server, spawn-view route point (0,-20) facing north,
load 1.7): **2,881 calls / 239,872 tris / 889 geo / 50 tex**, ~25 fps. At the
true spawn inside the home (0,0,9) it was similar with the mirror Reflector
re-rendering the scene.

After recovery, same route point, Medium tier, load 1.5–2.5: **549–564 calls /
~82k tris / 360–377 geo / 26 tex / 48–60 fps** (pack11 spec F9 readout:
`calls 549 · tris 82732 · geo 361 · tex 26` at 60 fps; independent measure
script agreed). All A2 targets met at the canonical spawn-view route point:
≤600 calls ✓, ≤400 geo ✓, ≤40 tex ✓, ≥45 fps ✓. Triangles 82k sit just over
R1's informal 80k line (more of the city is now in frame; prompt targets did
not include triangles). At the true indoor spawn (0,0,9) the view is
~1,003–1,018 calls / 358 geo / 26 tex / 44–49 fps — the dressed home interior
is still call-heavy; recorded honestly as remaining debt, not hidden.

### What changed (all behaviour-preserving, tests green)
- Shared unit geometries in neighbourhood/scene/district box() helpers
  (was a fresh BoxGeometry per mesh); shared avatar rig geometries
  (garmentFit deliberately NOT shared: the cloth solver mutates garment
  vertex positions per avatar — a shared-geometry build failed the cloth
  test with delta exactly 0 and was reverted).
- Facade LOD radius `reduced+35` → `reduced` (Medium 40 m) via pure
  `facadeVisible()` in lod.ts (+unit tests); backdrop buildings cull at
  `reduced-5`; avenue dashes/lamps, skyline blocks, trees and puddles
  instanced; neighbourhood lot boxes merged per material, district facades
  merged per material (walls = 1 shadow caster per facade), backdrop
  windows merged, car body/wheel-rim parts merged per material.
- Mirror Reflector only renders within 3.2 m of the mirror (it re-rendered
  the whole scene at spawn, ~500 calls).
- Shadow gates: NPC rigs cast only within 16 m, traffic within 22 m, pet
  never, home-interior/boutique/café innards never, facade trim/glass never
  (building masses still cast).
- Sign textures start untextured and swap in only within the tier's `full`
  range — initial-frame uploads of off-screen facade signs cost ~17 textures.
- Debug hooks `__oryScene/__oryCamera/__oryTHREE` (same pattern as the
  pre-existing `__oryPlayer`) for breakdowns; visible-mesh breakdown at the
  lane point: facades 103, city direct 38, NPCs 24, traffic 19–23, player 19.

Full suites at A2 green: typecheck clean, 895 unit tests / 119 files, build
ok, pack11 spec PASS (24.9s). Backend suite unchanged by A2 (no backend edits).

### Wrap note (16:05)
Final samples after all R2 features: pack11 F9 at (0,-20) read 530 calls in
both A4 full runs and 606 in one later sample (traffic/NPC sim state varies
run to run; typical ≤600). Texture count settled at 26–27, geometries
358–377. The new capsule/co-op/photo panels are drawer UI (DOM), adding no
per-frame 3D cost when closed. Indoor-spawn interior cost (~1,003 calls)
remains the known over-budget view; see Round 2 section above.
