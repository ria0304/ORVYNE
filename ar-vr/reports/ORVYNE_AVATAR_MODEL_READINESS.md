# ORVYNE Avatar Model Readiness

**Date**: 2026-12-11
**Status**: PARTIAL (parametric/photo-derived avatar works; photoreal reconstruction BLOCKED)

## What was inspected

- `ar-vr/backend/app/avatar_generation.py`
- `ar-vr/backend/app/avatar_reconstruction.py`
- `ar-vr/backend/app/model_readiness.py` (`avatar_reconstruction`)
- `ar-vr/backend/app/image_inputs.py`
- `ar-vr/frontend/src/lib/avatar.ts`, `avatarModel.ts`, `avatarRig.ts`, `avatarOutfit.ts`, `avatarIdentity.ts`
- `ar-vr/tests/test_avatar_generation.py`, `test_avatar_outfit.py`

## What exists

### Working avatar identity
- Avatar profile persisted per user (`AvatarProfiles`) with generation status and model format.
- Parametric humanoid creation plus photo-derived appearance (skin/hair/body parameters).
- Customisation, outfit layering, rig and animation compatibility.
- Identity consistency across the home world, TryOn previews, captures and presence (only body type + two colours are shared).
- Graceful fallback: if photo generation fails, the existing/default avatar remains usable.

### Reconstruction pipeline (integration-ready, not producing geometry)
`avatar_reconstruction.py`:

1. Validate image data URL (MIME, size).
2. Require explicit consent.
3. Preprocess: decode, resize to a bounded 1024 px side, strip metadata, re-encode PNG.
4. Resolve a provider (`AVATAR_RECONSTRUCTION_PROVIDER`); default `NullReconstructionProvider`.
5. If unavailable, return an explicit `available: false` result and keep the parametric avatar.
6. If available: reconstruct → validate mesh (finite coordinates, index bounds, vertex/face caps) → export GLB with trimesh → persist to the avatar record.

No random geometry is ever substituted for a model output.

## Model readiness

| Requirement | Expected | Available |
|---|---|---|
| Trained reconstruction checkpoint | `ar-vr/backend/models/avatar_reconstruction.pt` or env override | **no** |
| Reconstruction dataset | `ar-vr/backend/data/avatar_reconstruction` | **no** |
| PyTorch | `torch` | no |
| trimesh / Pillow | packages | yes |
| GPU | `nvidia-smi` | no |

**Inference test**: not run — no checkpoint exists. The pipeline is tested for validation, consent, preprocessing, provider gating and GLB export of a supplied mesh, not for learned reconstruction.

## Architecture / checkpoint notes

No model architecture is bundled, so architecture, checkpoint format, licence and resource needs are undefined until a model is chosen. A compatible provider must implement:

```python
class ReconstructionProvider(Protocol):
    key: str
    version: str
    def available(self) -> bool: ...
    def reconstruct(self, image: PreparedAvatarImage, *, subject_hint: str = "") -> ReconstructionOutput: ...
```

`ReconstructionOutput` returns vertices, faces, optional texture PNG, provider name/version and metadata, which the pipeline validates and exports.

## Fallback behaviour

- No provider → explicit 503-style status; parametric avatar continues.
- Invalid image → 422.
- Missing consent → 422.
- Invalid/oversized mesh → 422.
- GLB export failure → 500 with an honest message.

## Remaining blockers

1. Choose and licence a trained single-image humanoid reconstruction model.
2. Provide its checkpoint and inference code as a provider.
3. Provide the dataset needed for validation/evaluation (and any fine-tuning).
4. Install PyTorch and provide GPU (or accept slower CPU inference).
5. Run one real inference and verify the resulting GLB in the frontend before marking the capability READY.

## Status

**PARTIAL**: persistent, customisable, photo-derived identity is complete; photorealistic reconstruction is **BLOCKED** and not claimed.
