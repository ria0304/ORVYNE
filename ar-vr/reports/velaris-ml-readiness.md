# VELARIS ML Readiness

**Date**: 2026-12-11
**Sources**: `ar-vr/backend/app/ml_adapters.py`, `ar-vr/backend/app/model_readiness.py`, `ar-vr/backend/app/services/velaris_service.py`, `Velaris-From-Inspiration-to-Jewellery-Design-main/`

## What works

- VELARIS jewellery design workflow: inspiration input, material and gemstone selection, design records and GLB mesh generation/visualisation through the gateway.
- The deterministic design/geometry fallbacks keep the studio usable with no models.
- The gateway exposes readiness and adapter metadata:
  - `GET /api/ai/readiness`
  - `GET /api/ai/readiness/{capability}`
  - `GET /api/ai/adapters`
  - `GET /api/ai/adapters/{key}`

## Adapter architecture

`ml_adapters.py` defines a `ModelAdapter` base class and a `ModelRegistry`:

- `key` and `version` are required and unique.
- `describe()` reports the adapter, its capability and the readiness status.
- `run()` validates input, checks readiness **before** inference, and returns an explicit `AdapterResult`:
  - `UNAVAILABLE` when the model is missing,
  - `INFERENCE_UNVERIFIED` when resources exist but no real inference has been verified,
  - `INFERENCE_FAILED` with a bounded error when inference fails,
  - success only when real inference returns.
- `VelarisImageClassifierAdapter` wraps the VELARIS type/style/gemstone classifiers; `CatVTONAdapter` and `AvatarReconstructionAdapter` follow the same contract.

No adapter fabricates a prediction. Heuristic VELARIS output is never labelled as a trained-ML result.

## Readiness: BLOCKED

`model_readiness.velaris_classifiers` requires:

| Requirement | Expected location / variable | Present |
|---|---|---|
| PyTorch | `torch` | no |
| TorchVision | `torchvision` | no |
| Pillow | `PIL` | yes |
| Type classifier checkpoint | `TYPE_CLASSIFIER_CHECKPOINT` or `Velaris-.../backend/ml/checkpoints/type_classifier.pt` | **no** |
| Style classifier checkpoint | `STYLE_CLASSIFIER_CHECKPOINT` or `.../style_classifier.pt` | **no** |
| Gemstone detector weights | `GEMSTONE_DETECTOR_WEIGHTS` or `.../gemstone_detector.pt` | **no** |
| Training data | `Velaris-.../ml_training/data` | **no** |
| GPU | `nvidia-smi` | no |

The VELARIS service owns execution; the gateway only reports readiness.

## Verification

| Check | Result |
|---|---|
| `tests/test_ai_readiness.py` | passed |
| VELARIS gateway / mesh tests | passed |
| Full gateway suite | 562 passed, 9 skipped |

## Required to enable genuine inference

1. Install `torch` and `torchvision` (CPU wheels are enough to run, GPU is needed for practical training/inference).
2. Train or obtain `type_classifier.pt`, `style_classifier.pt` and `gemstone_detector.pt`.
3. Provide the training/evaluation dataset with a compatible licence.
4. Run one real classification through the VELARIS service and record its output and model version.
5. Only then change the capability status from BLOCKED/INFERENCE_UNVERIFIED to READY.

## Licence note

The checkpoints and dataset are not present, so their licences cannot be audited here. Each model must carry its own licence before redistribution.
