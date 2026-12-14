# Priority 3 follow-up — live verification (2026-12-14)

Closes the three honest limits left by the Priority 3 fashion-ecosystem pass:
parametric-only fitting, deterministic-fallback VELARIS classifiers, and
live downstream generation exercised only opportunistically. All services
below were running locally (gateway :8001, BATISSE :9001, WYA :9002,
TryOn :9003, VELARIS :9004) and every call went through the gateway with a
freshly registered account.

## 1. VELARIS ML — trained classifiers (real checkpoints)

Dataset: `sidd707/jewelry-design-dataset` (HF, MIT) via the project's own
`prepare_dataset.py` (layout fixed to the current revision:
`dataset/{bracelet,earring_best,necklace,ring_best}`), 6,157 images,
80/10/10 split. Style labels are the project's weak caption-keyword labels
(1,820 images matched; caveat stands). Checkpoints are gitignored
(`backend/ml/checkpoints/*.pt`) — they live on this machine, and
`ml_training/train_head_cached.py` reproduces them: frozen ImageNet
EfficientNet-B0 features + class-weighted linear head (standardisation
folded into the saved Linear), no backbone fine-tuning.

| Classifier | Val accuracy | Test accuracy | Notes |
|---|---:|---:|---|
| Type (bracelet/earring/necklace/ring) | 96.2% | **95.5%** | test confusion in `ml_training/results/type_classifier_evaluation.json`; ring 22/24 |
| Style (traditional/modern, weak labels) | 84.0% | **81.5%** | traditional recall 126/156; weak-label ceiling applies |

Live after restart: `/api/health` loaders report available on first use;
gateway cascade is now **trained CNN → local CV features → keyword (text
only)**. The standalone CNN temperature-scales confidences (~0.3 typical),
so the gateway keeps its top-1 and attaches the local-CV reading when
confidence < 0.45 instead of discarding it.

Local CV (`ar-vr/backend/app/velaris_image_classifier.py`, Pillow+NumPy) is
real pixel analysis — foreground shape features for type, warm-gold/
ornateness features for style, per-label saturated-hue blob components
(compactness-gated so gold metal ≠ citrine) plus bright-sparkle for
gemstones. The standalone detector gained the same classical-CV as its
third backend (yolo > owlvit > cv-color, with OWL-empty rescue).

Similarity search: CLIP index built by `ml_training/build_similarity_index.py`
(1,086 embeddings over the training pool) and verified live — a synthetic
ring drawing returns real ring matches at similarity ≈0.80 through the
gateway. When the index is absent the gateway's labelled local fallback
(own saved designs) applies instead.

## 2. TryOn / cloth — higher fidelity, still honest

- Garment geometry resolution raised (torso capsule 28 radial segments,
  skirt/dress cones 24×6), fabric presets shared front/back
  (`fabricPresetFor` ↔ `fitting_service.FABRIC_PRESETS`).
- **Live per-frame cloth now covers torso, skirt and dress hem** (was torso
  only): each mesh carries a cloth descriptor (kind, radii, preset) and the
  avatar solver re-relaxes it every frame with locomotion inertia + wind.
- Garment photos (WYA `image_url`) are now threaded onto the shared avatar
  as textures (`LookItem.image_url` → `AvatarOutfitPiece.image_url`), for
  both wardrobe-worn and TryOn-previewed pieces.
- Still honestly **not photoreal**: low-resolution position-based relaxation
  over parametric meshes. The live TryOn service (`fitting-warp`) agrees —
  `\"photoreal\": false` in its status, surfaced unchanged.

## 3. Live downstream results (this exact run)

| Call (via gateway) | Result |
|---|---|
| `GET /api/wardrobe` (fresh user) | 200, empty, then 1 item after scan-add |
| `POST /api/wardrobe/fabric-scan` (synthetic dress photo) | 200 — WYA classified Wine #7a1f2b, Polyester, "Striped Wine Skirt" (colour exact; category/fabric are model guesses) |
| `POST /api/game/wardrobe/scan-add` | 200 — filed in WYA as category `bottom` (normalised), photo stored by WYA, visible in wardrobe GET |
| `POST /api/wardrobe/outfit-score` | 200, score 75 with WYA breakdown |
| `POST /api/wardrobe/outfit-recommendations` | 200, `[]` for a 1-item wardrobe (WYA curation returns nothing yet) |
| `GET /api/tryon/status` | 200 ready, `fitting-warp`, `photoreal: false` |
| `POST /api/tryon/generate` | 200 warped PNG on the stand-in mannequin (image pipeline, deprecated route) |
| `POST /api/tryon/fit` | 200 parametric report (ease 8 cm @ M, regular) |
| `GET /api/velaris/catalogue` | 200, 12 priced pieces, credits 10000 |
| `GET /api/jewellery/designs` | 200 live trends |
| `POST /api/jewellery/generate-design` | **502 — `OPENROUTER_API_KEY` not configured** on the standalone service (honest upstream error; needs a real key to enable LLM design generation) |
| `POST /api/velaris/mesh` | 200 real GLB, 1,748 verts / 3,488 faces |
| `POST /api/velaris/classify-type` | 200 CNN top-1 + local-CV attached (synthetic OOD drawing); verified on real test-split photos too |
| `POST /api/velaris/classify-style` | 200 `source: velaris-cnn` |
| `POST /api/velaris/detect-gemstones` | 200 Ruby box exact via CV rescue (OWL-ViT found none on the drawing) |
| `POST /api/velaris/find-similar` | 200 real CLIP matches (labelled local fallback when the index is absent) |
| `POST /api/jewellery-advisor` | local fallback labelled (standalone advisor needs the same LLM key) |
| BATISSE `/api/health` | ok, OCR unavailable (no tesseract) — geometry over OCR-less plans remains the known BATISSE limit |

## 4. Remaining honest limits

- Photoreal cloth simulation (production solver + scanned textures) — not
  attempted; current state is higher-res parametric + live relaxation.
- VELARIS LLM design generation/advisor — blocked on an OpenRouter key in
  this environment; everything else runs key-free.
- Gemstone *detection* has no fine-tuned YOLO (Roboflow key + labelled
  boxes needed); OWL-ViT zero-shot + CV colour run instead, labelled.
- Style accuracy is bounded by weak caption labels, by the dataset's own
  design.
