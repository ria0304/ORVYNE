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
