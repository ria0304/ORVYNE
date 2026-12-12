# ORVYNE AI Model Readiness

**Date**: 2026-12-11
**Status**: Learned-model inference BLOCKED; adapter/readiness architecture is COMPLETE
**Product blocker policy (2026-12-12)**: only CatVTON blocks a user-facing path. VELARIS classification, avatar creation, Luna and Redis have operational deterministic/local paths; their learned/external versions are optional upgrades.

## Inspected

- `ar-vr/backend/app/model_readiness.py`
- `ar-vr/backend/app/ml_adapters.py`
- `ar-vr/backend/app/avatar_reconstruction.py`
- `ar-vr/backend/app/services/tryon_service.py`, `velaris_service.py`, `wya_service.py`
- `ar-vr/tests/test_ai_readiness.py`
- Downstream projects: `Velaris-.../`, `TryOn-main/`, `WYA-.../`

## Adapter architecture

`ModelRegistry` holds five adapters:

| Adapter | Capability | Architecture (declared) |
|---|---|---|
| `velaris_type_classifier` | `velaris_classifiers` | EfficientNet-B0 (version `efficientnet-b0`) |
| `velaris_style_classifier` | `velaris_classifiers` | EfficientNet-B0 |
| `velaris_gemstone_detector` | `velaris_classifiers` | EfficientNet-B0 |
| `catvton` | `catvton` | CatVTON diffusion try-on |
| `avatar_reconstruction` | `avatar_reconstruction` | not bundled (provider protocol) |

Each adapter checks readiness **before** inference and returns an explicit `AdapterResult`: `UNAVAILABLE`, `INFERENCE_UNVERIFIED`, `INFERENCE_FAILED` or success only after real inference. Inputs are validated and errors are bounded. Heuristic outputs are never labelled as model predictions.

## Per-capability matrix

### VELARIS type classifier / style classifier / gemstone detector
- **Architecture**: EfficientNet-B0 (declared by the adapter; no model code is bundled in the gateway).
- **Checkpoint**: absent (`TYPE_CLASSIFIER_CHECKPOINT`, `STYLE_CLASSIFIER_CHECKPOINT`, `GEMSTONE_DETECTOR_WEIGHTS` or the VELARIS `backend/ml/checkpoints` defaults).
- **Loading status**: cannot load.
- **Inference test**: not run (no model).
- **CPU/GPU**: `torch`/`torchvision` absent; GPU absent. CPU inference would be possible with checkpoints; training needs a GPU.
- **Fallback**: deterministic VELARIS design heuristics, clearly not ML.
- **Status**: **OPTIONAL UPGRADE** (deterministic VELARIS classification is operational).

### CatVTON photoreal try-on
- **Architecture**: CatVTON (diffusion-based virtual try-on).
- **Checkpoint/weights**: absent; CatVTON repository and stand-in photos absent; `diffusers`, `transformers`, `torch` absent.
- **Loading status**: cannot load.
- **Inference test**: not run.
- **CPU/GPU**: GPU required for practical use.
- **Fallback**: image-based fitting and parametric 3D garment preview.
- **Status**: **BLOCKED**.

### Avatar reconstruction
- **Architecture**: provider-defined; none bundled.
- **Checkpoint/dataset**: absent.
- **Loading status**: `NullReconstructionProvider` (never produces geometry).
- **Inference test**: not run.
- **CPU/GPU**: GPU expected; CPU possible but slow.
- **Fallback**: photo-derived parametric avatar.
- **Status**: **OPTIONAL UPGRADE** (parametric avatar is operational).

### Luna conversational AI
- **Architecture**: external provider (WYA Luna router / OpenRouter).
- **Credential**: `OPENROUTER_API_KEY` absent; `LUNA_CHAT_MODE` mock.
- **Loading status**: n/a (hosted).
- **Inference test**: not run.
- **Fallback**: deterministic commands, movement, reminders, briefing, labelled mock chat.
- **Status**: **OPTIONAL UPGRADE** (explicit mock mode operational) / live inference unverified.

### Similarity search (VELARIS)
- **Implementation**: deterministic catalog/embedding-free matching exists in the design workflow; no trained similarity model is bundled.
- **Status**: PARTIAL (rules-based), not a trained embedding search.

## What was tested

- `test_ai_readiness.py`: readiness endpoints report status, checks and next step; adapters describe themselves; unavailable models return explicit statuses; no fabricated predictions.
- Gateway VELARIS/TryOn contract tests with stubs.
- Full gateway suite: 562 passed, 9 skipped.

## Known limitations

- No learned model has been loaded or executed in this environment.
- Readiness is computed from package/file/env checks; it does not prove model quality even when resources exist.
- Checkpoint licences cannot be audited because the checkpoints are absent.

## Remaining blockers and optional upgrades

1. **CatVTON repository, weights, stand-in photos, diffusers/transformers (+GPU).** This is the only product blocker.
2. Optional: VELARIS checkpoints + training data + torch stack (+GPU).
3. Optional: avatar reconstruction checkpoint/provider + dataset (+GPU).
4. Optional: live Luna provider key.
5. Optional: GPU hardware for the upgrades above.

## Status

**BLOCKED** for every learned capability. The integration, validation, readiness and honest-degradation layers are **COMPLETE** and tested; no capability is marked complete without real inference.
