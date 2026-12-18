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
3. A decision on feeding live avatar motion into the cloth solver.

## Photo-replica reconstruction update — 2026-12-17

### What is now implemented
- **CPU provider (real path)**: `ar-vr/backend/app/avatar_cpu_provider.py`, key `cpu`, version `cpu-photo-reconstruction/1`. Pipeline: client + server quality gates → validated/preprocessed photo (EXIF stripped, size bounded) → corner-background + GrabCut + connected-component segmentation with multi-person and border-crop checks → silhouette/landmark/palette/hair analysis → face/torso/leg photo atlas (background replaced with sampled garment colour, face colour-matched/feathered) → skinned mesh parts (`body-skin`, `face`, `hair`, `photo-outfit-top`, `photo-outfit-bottom`, `photo-outfit-shoes`) → custom glTF 2.0 binary with 7-joint skeleton (`Hips, Spine, Head, LeftArm, RightArm, LeftUpLeg, RightUpLeg`), JOINTS_0/WEIGHTS_0/UVs and embedded PNG atlas → mesh + GLB validation → persistence.
- **Endpoints**: `POST /api/avatar/reconstruct` (rate-limited 5/min, explicit consent required), `GET/PUT /api/avatar/consent`, `PUT /api/avatar/adjust`, `POST /api/avatar/reset`, `GET /api/avatar/versions`, `POST /api/avatar/versions/{v}/rollback`, `GET/DELETE /api/avatar/photo` (owner only), `DELETE /api/avatar` (hard delete), `GET /api/avatar/assets/{id}.glb` (public render-only opaque asset), `GET /api/avatar/readiness`. Identity GET reports reconstruction readiness, consent, estimated regions and fidelity without exposing raw photos.
- **Privacy/deletion/versioning**: consent version + timestamp + keep-raw choice stored; raw photo deleted by default, opt-in retention stored 0600 under `private/<user>/raw.png` and downloadable only by the owner; derived atlas private; deleting the photo removes it; hard delete removes public GLBs, private dir, versions, consent and profile spec/baked image; versions keep latest 5; rollback restores stored version and marks it active.
- **Identity across surfaces**: reconstructed spec `model_format=reconstruction-glb-v1`, `method=cpu-photo-reconstruction-v1`, with `glb_url`, `reconstruction`, `fidelity`, `estimated_regions`, `measurements`. Fine-tuning preserves these fields through `canonical_manual_spec`; reset restores the original base spec. Frontend resolves relative GLB URLs to the gateway origin; worn garments hide only matching `photo-outfit-*` layers.
- **UI**: `PhotoAvatarFlow` inside the avatar creator (title → New Game, and Settings → Update avatar from photo): upload or webcam with body-outline guide, client quality gate, explicit consent screen with keep-photo opt-in, processing state, side-by-side photo vs rotating 3D preview, fidelity summary, "Back and sides are estimated", fine-tune sliders/colours, reset to photo, retake, delete retained source photo. The manual path remains as a clearly labelled starter avatar (not a replica). The old parametric photo upload was replaced.

### Readiness labels
| Capability | Status |
|---|---|
| CPU photo-replica reconstruction (login photo → rigged GLB → persisted avatar) | **VERIFIED** on synthetic full-body fixture in pytest (not yet browser-E2E verified) |
| Quality rejection of unusable photos | **VERIFIED** (tiny, blank/no person, blurry, head cropped, feet cropped, two people, landscape) |
| Consent gate, raw-photo default deletion, opt-in owner download/delete, hard delete | **VERIFIED** in pytest |
| Versioning/rollback/fine-tune preserving replica base | **VERIFIED** in pytest |
| Per-user isolation / opaque public render asset | **VERIFIED** in pytest |
| Back/sides/unseen body/back hair are estimated, never claimed observed | **VERIFIED** (explicit `estimated_regions` + UI note) |
| Frontend client quality gate | **VERIFIED** in Vitest (pure metrics/thresholds) |
| Browser E2E photo flow (`avatar-home-journey.spec.ts` updated) | **NOT TESTED** (Playwright not run this session) |
| GPU single-image-to-3D provider | **BLOCKED** — no CUDA GPU and no trained permissively licensed checkpoint installed |
| Face-embedding likeness metric | **NOT TESTED** — no permissively licensed face-embedding model installed (MediaPipe task weights absent; no network assumed) |

### Measured fidelity (synthetic fixture `fullbody.png`, CPU run)
- Silhouette IoU: 0.6528 (threshold ≥ 0.40)
- Landmark reprojection error: 0.0638 (threshold ≤ 0.12)
- Proportion error: 0.0745 (threshold ≤ 0.20)
- Colour ΔE: skin 0.75 (≤10), hair 0.00 (≤12), outfit max 0.00 (≤14)
- Warnings: none; `passed: true`; estimated regions: `back`, `sides`, `unseen_body`, `back_of_hair`; face-likeness: NOT TESTED.
- Note: these numbers are on a synthetic test portrait, not a real user photograph.

### Verification this session
| Suite | Result |
|---|---|
| `tests/test_avatar_reconstruction_cpu.py` | 12 passed |
| `tests/test_ai_readiness.py` | 17 passed |
| Frontend `vitest run src/lib/avatarCapture.test.ts src/lib/avatarModel.test.ts` | 12 passed |
| `tsc --noEmit` | FAILED only on pre-existing `src/lib/avatarIdentity.test.ts(55,21): Cannot find name 'AvatarSurface'`; changed files clean |
| Playwright | NOT TESTED |
