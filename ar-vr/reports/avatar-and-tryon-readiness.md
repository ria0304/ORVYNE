# Avatar and TryOn Readiness

**Date**: 2026-12-11

## 1. Avatar identity

### What works
- Avatar profile persistence in the coordination database (`AvatarProfiles`), versioned through `model_spec` / `model_format` / `generation_status`.
- Parametric avatar creation and photo-derived appearance generation (`avatar_generation.py`).
- Outfit, rig and identity logic with unit coverage: `avatar.test.ts`, `avatarIdentity.test.ts`, `avatarOutfit.test.ts`, `avatarRig.test.ts`, plus gateway `test_avatar_generation.py` and `test_avatar_outfit.py`.
- The same avatar identity and outfit are used by the home world, TryOn previews, capture and the presence payload (only body type + two colours are shared).

### Photo-to-3D reconstruction pipeline
`ar-vr/backend/app/avatar_reconstruction.py` implements the full orchestration:

```
validate image → explicit consent → preprocess (metadata stripped, bounded size)
→ provider availability → reconstruct → validate mesh → export GLB → persist avatar
```

- Providers implement a small protocol (`key`, `version`, `available()`, `reconstruct()`).
- `NullReconstructionProvider` is the default and **never produces geometry**; it raises an explicit 503.
- A registered provider is still unavailable unless `available()` is true, and a result is only reported `READY` after real inference, mesh validation, GLB export and persistence.

### Readiness: BLOCKED
`model_readiness.avatar_reconstruction` checks:

| Requirement | Expected location | Present |
|---|---|---|
| PyTorch | `torch` package | no |
| trimesh | `trimesh` package | yes |
| Pillow | `PIL` package | yes |
| Trained reconstruction checkpoint | `ar-vr/backend/models/avatar_reconstruction.pt` (or `AVATAR_RECONSTRUCTION_CHECKPOINT`) | **no** |
| Reconstruction dataset | `ar-vr/backend/data/avatar_reconstruction` (optional) | **no** |
| GPU | `nvidia-smi` | no |

The current avatar is photo-derived and parametric. **No photorealistic reconstruction is claimed.** The fallback keeps the existing avatar fully usable.

## 2. TryOn

### What works
- Image-based try-on through the TryOn service adapter, and a parametric 3D garment preview with layering (`garmentFit.ts`).
- Garment meshes ride avatar joints (body, arms, legs) so sleeves, shoes and jewellery follow animation.
- Layering thickness, polygon offset and draw order prevent z-fighting.

### Cloth simulation (real, limited)
`ar-vr/frontend/src/lib/clothSimulation.ts` is a deterministic position-based relaxation solver:

| Feature | Status |
|---|---|
| Gravity | implemented |
| Verlet integration + damping | implemented |
| Structural (stretch) constraints | implemented |
| Bending constraints (opposite vertices across shared edges) | **implemented in this session** |
| Collision detection/response (elliptical torso) | implemented |
| Fabric stiffness control (0–1) | implemented |
| Wind / body-motion inertia acceleration | **implemented in this session** |
| Quality presets (low/balanced/high) | **implemented in this session** |
| Self-collision | not implemented |
| Anisotropy / real fabric parameters | not implemented |
| Continuous coupling to live avatar animation | not wired (the solver accepts inertia, but the animation loop does not feed it) |

`drapeTorsoGeometry` now runs the balanced preset with bending stiffness 0.18, so garment previews use the stiffer, more realistic drape.

### Readiness: PARTIALLY COMPLETE
- Static garment placement and fitted preview: working.
- Physics-based draping with bending, collision and external forces: working in the solver and garment drape, covered by unit tests.
- Photorealistic try-on (CatVTON): **BLOCKED** on `diffusers`, `transformers`, CatVTON repository, cached weights and a GPU (`model_readiness.catvton`).
- The UI distinguishes a static/fitted preview from the simulated drape; no animation is presented as physics.

## Verification

| Suite | Result |
|---|---|
| `clothSimulation.test.ts` (edge/bending lists, gravity, pinned anchors, edge lengths, ellipse collision, determinism, immutability, bending stiffness, wind, quality) | passed |
| `garmentFit.test.ts` | passed |
| Avatar unit suites + `test_avatar_generation.py` / `test_avatar_outfit.py` | passed |
| Full gateway suite | 562 passed, 9 skipped |
| Full frontend suite | 445 passed |

## Required to unblock
1. A compatible trained reconstruction checkpoint and its inference code, plus the matching dataset/licence.
2. PyTorch and a GPU (or a CPU-compatible, slower configuration).
3. CatVTON repository, `diffusers`, `transformers`, cached `zhengchong/CatVTON` weights and stand-in photos for the photoreal try-on path.
4. A decision on feeding live avatar motion into the cloth solver.
