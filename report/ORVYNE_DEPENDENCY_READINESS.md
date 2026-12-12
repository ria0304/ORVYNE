# ORVYNE Dependency Readiness

**Date**: 2026-12-12 · **Method**: source inspection of `backend/app/model_readiness.py`,
`ml_adapters.py` and the downstream service integrations, plus what is actually installed in this
workspace. No model was downloaded, loaded or executed. No credential value is shown.

## Status vocabulary

`NOT_CONFIGURED` · `DEPENDENCY_MISSING` · `DATASET_MISSING` · `CHECKPOINT_MISSING` ·
`INFERENCE_UNVERIFIED` · `READY` · `INFERENCE_FAILED`

`READY` is only ever claimed after a real compatible inference succeeded. Nothing in this report is
`READY` beyond the deterministic, non-ML fallbacks that already ship.

**Blocking policy (2026-12-12):** only **CatVTON photoreal try-on** is classified as blocked. The
other rows are optional external upgrades or optional transports; their local/deterministic paths
are operational and are not required for the product to run.

## Capability matrix

| Capability | Status in this workspace | Evidence / blocker | What unblocks it |
|---|---|---|---|
| VELARIS trained classifiers (type, style, gemstone) | **OPTIONAL UPGRADE** (local heuristics operational) | `Velaris-.../backend/ml/checkpoints/{type_classifier,style_classifier,gemstone_detector}` weights are absent; the service uses deterministic heuristics. | Install compatible trained checkpoints, then run one real classification through the VELARIS service. |
| CatVTON photorealistic try-on | **BLOCKED** (`CHECKPOINT_MISSING` / `DEPENDENCY_MISSING`) | CatVTON repo and stand-in assets are not present under `TryOn-main/backend/third_party`, `diffusers` is not installed and the HF weights are not cached. Image-based fitting remains available. | Install the CatVTON stack, cache `zhengchong/CatVTON`, add stand-in photos, run one inference through TryOn. |
| Luna live chat provider | **OPTIONAL UPGRADE** (explicit mock mode operational) | `OPENROUTER_API_KEY` is not configured here; mock mode is explicit and live mode honestly refuses. | Configure the key and `LUNA_CHAT_MODE=live`, then verify one real chat turn. |
| VELARIS photoreal jewellery render | **OPTIONAL UPGRADE** (procedural boards operational) | `HUGGINGFACE_API_KEY` is not configured; procedural PIL boards still work. | Set the key and verify one render. |
| Photorealistic avatar reconstruction | **OPTIONAL UPGRADE** (parametric/photo-derived avatar operational) | No compatible trained reconstruction checkpoint at `ar-vr/backend/models/avatar_reconstruction.pt` and no reconstruction dataset. The parametric/photo-derived avatar remains functional. | Install a compatible checkpoint and dataset, then run one reconstruction. |
| Distributed presence - database outbox | **READY (verified)** | Full backend suite includes cross-process tests over two real gateway processes. | - |
| Distributed presence - Redis broker | **OPTIONAL TRANSPORT** (DB outbox verified; Redis unverified) | No `redis` package or Redis server in this workspace; the adapter exists behind the same interface and its integration test is skipped. | Install the client and broker, run the skipped integration test, then re-verify. |
| WebSocket gateway tests | **READY (verified)** | Both previously deadlocked files run against real uvicorn and pass (18 passed in 4.86 s). | - |
| 3D venue exploration | **READY (verified)** | Every catalogue destination has an interior blueprint; the Studio browser test enters, renders, moves, interacts and exits. | NPC/audio layers remain a product enhancement. |

## Environment variables referenced by the code

`OPENROUTER_API_KEY`, `HUGGINGFACE_API_KEY`, `REDIS_URL`, `LUNA_CHAT_MODE`,
`TYPE_CLASSIFIER_CHECKPOINT`, `STYLE_CLASSIFIER_CHECKPOINT`, `GEMSTONE_DETECTOR_WEIGHTS`,
`AVATAR_RECONSTRUCTION_CHECKPOINT`.

Presence and the gateway work without any of these. Variable *values* are never read into this
report, logged or written to disk.
