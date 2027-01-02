# Third-Party Licenses and Notices

ORVYNE's own source code is licensed under the MIT License (see [`LICENSE`](LICENSE)).
That license covers **only** the original code in this repository. It does not
cover third-party libraries, pretrained models, model checkpoints, fonts,
textures, audio or other media, each of which remains under its own terms.
The CC0 media ledger is separate: [`CC0_ASSET_LEDGER.md`](CC0_ASSET_LEDGER.md).

This file is an inventory, not legal advice. It lists **direct** dependencies
from the project manifests plus the models/assets that are actually referenced
or bundled. Transitive dependencies inherit their upstream terms; run a
dependency scanner before distributing a build.

## Summary of terms that need attention

| Component | Term | What it means for distribution |
|---|---|---|
| Ultralytics YOLO (`ultralytics`, used by VELARIS detection paths) | AGPL-3.0 (or a paid Ultralytics license) | Network use of modified code can trigger source-offer obligations; a commercial license removes them. |
| PyMuPDF (`pymupdf`, BATISSE PDF import) | AGPL-3.0 | Same copyleft consideration if BATISSE is distributed or offered as a service. |
| psycopg2 (`psycopg2-binary`, gateway Postgres driver) | LGPL-3.0-or-later with exceptions | Allowed in proprietary software under its exception; keep notices and allow relinking. |
| svglib (VELARIS SVG/PDF path) | LGPL-3.0 | Keep notices; do not statically modify without releasing changes. |
| pywebpush (WYA push notifications) | MPL-2.0 | File-level copyleft: changes to its files must be published. |
| DOMPurify (VELARIS frontend) | MPL-2.0 OR Apache-2.0 | Repository uses the dual license; pick one when distributing. |
| Pretrained ML checkpoints (see below) | Model-specific | Some allow commercial use, some do not; several have **no documented terms**. |

## Python dependencies (direct)

License identifiers are as declared by the upstream projects.

### ar-vr gateway (`ar-vr/backend/requirements.txt`)

| Package | License |
|---|---|
| fastapi | MIT |
| uvicorn | BSD-3-Clause |
| pydantic | MIT |
| httpx | BSD-3-Clause |
| sqlalchemy | MIT |
| alembic | MIT |
| psycopg2-binary | LGPL-3.0-or-later with exceptions |
| python-dotenv | BSD-3-Clause |
| slowapi | MIT |
| PyJWT | MIT |
| python-multipart | Apache-2.0 |
| trimesh | MIT |
| redis | MIT |
| numpy | BSD-3-Clause (bundled components: 0BSD, MIT, Zlib, CC0-1.0) |
| scipy | BSD-3-Clause (bundles OpenBLAS/LAPACK, GCC runtime under their notices) |
| Pillow | MIT-CMU |
| pytest (test only) | MIT |

### BATISSE (`batisse/backend/requirements*.txt`)

| Package | License |
|---|---|
| fastapi, pydantic | MIT |
| uvicorn | BSD-3-Clause |
| sqlalchemy | MIT |
| numpy | BSD-3-Clause |
| opencv-python-headless | MIT wrapper; OpenCV itself Apache-2.0 |
| pillow | MIT-CMU |
| pymupdf | AGPL-3.0 |
| pytesseract | Apache-2.0 (Tesseract itself Apache-2.0) |
| python-multipart | Apache-2.0 |
| shapely | BSD-3-Clause |
| torch, torchvision (optional AI extra) | BSD-3-Clause |
| httpx, pytest (dev) | BSD-3-Clause, MIT |

### WYA (`WYA-Whats-Your-Aesthetic-main/requirements.txt`)

| Package | License |
|---|---|
| fastapi, slowapi, python-multipart | MIT, MIT, Apache-2.0 |
| uvicorn | BSD-3-Clause |
| pydantic[email] | MIT (email-validator under its own upstream term) |
| httpx, requests | BSD-3-Clause, Apache-2.0 |
| numpy, scikit-learn | BSD-3-Clause |
| opencv-python, Pillow | MIT wrapper / Apache-2.0 (OpenCV), MIT-CMU |
| torch | BSD-3-Clause |
| transformers | Apache-2.0 |
| rembg[cpu] | MIT (bundled model weights have their own terms) |
| PyJWT, python-dotenv | MIT, BSD-3-Clause |
| bcrypt, boto3 | Apache-2.0 |
| pywebpush | MPL-2.0 |

### TryOn (`TryOn-main/backend/requirements.txt`)

| Package | License |
|---|---|
| fastapi, pydantic, python-multipart | MIT, MIT, Apache-2.0 |
| uvicorn | BSD-3-Clause |
| mediapipe | Apache-2.0 (framework; model assets per Google's terms) |
| numpy, scikit-learn, scipy | BSD-3-Clause |
| opencv-python-headless | MIT wrapper / Apache-2.0 (OpenCV) |
| pillow | MIT-CMU |
| rembg | MIT (model weights separate) |
| requests | Apache-2.0 |
| sqlalchemy | MIT |
| torch, torchvision, transformers | BSD-3-Clause, BSD-3-Clause, Apache-2.0 |
| pytest, pytest-cov | MIT, MIT |

### VELARIS (`Velaris-From-Inspiration-to-Jewellery-Design-main/requirements*.txt`)

| Package | License |
|---|---|
| fastapi, slowapi | MIT |
| uvicorn | BSD-3-Clause |
| pydantic | MIT |
| httpx | BSD-3-Clause |
| numpy, scipy | BSD-3-Clause |
| opencv-python | MIT wrapper / Apache-2.0 (OpenCV) |
| Pillow | MIT-CMU |
| torch, torchvision | BSD-3-Clause |
| transformers, huggingface_hub | Apache-2.0 |
| ultralytics | **AGPL-3.0** (or commercial Ultralytics license) |
| ezdxf, python-dotenv | MIT, BSD-3-Clause |
| pypdf, reportlab | BSD-3-Clause |
| svglib | LGPL-3.0 |
| requests | Apache-2.0 |
| matplotlib | Matplotlib license (PSF-based) |
| roboflow | See upstream package metadata |
| huggingface_hub, scikit-learn (ML extra) | Apache-2.0, BSD-3-Clause |

### Luna Stylist (`luna-stylist-main/server/requirements.txt`)

| Package | License |
|---|---|
| fastapi, pydantic | MIT |
| uvicorn | BSD-3-Clause |
| httpx | BSD-3-Clause |
| python-dotenv | BSD-3-Clause |

## JavaScript / TypeScript dependencies (direct)

| Project | Package | License |
|---|---|---|
| ar-vr frontend | react, react-dom | MIT |
| ar-vr frontend | react-router-dom | MIT |
| ar-vr frontend | three | MIT |
| ar-vr frontend | @playwright/test, playwright | Apache-2.0 |
| ar-vr frontend | typescript | Apache-2.0 |
| ar-vr frontend | vite, vitest | MIT |
| ar-vr frontend | @vitejs/plugin-react | MIT |
| BATISSE frontend | @react-three/fiber, @react-three/drei | MIT |
| BATISSE frontend | react, react-dom, react-router-dom | MIT |
| BATISSE frontend | three, zustand | MIT |
| BATISSE frontend | tailwindcss, @tailwindcss/vite | MIT |
| BATISSE frontend | typescript | Apache-2.0 |
| BATISSE frontend | vite, vitest | MIT |
| WYA frontend | @google/genai | Apache-2.0 |
| WYA frontend | html2canvas | MIT |
| WYA frontend | lucide-react | ISC |
| WYA frontend | react, react-dom, react-router-dom | MIT |
| WYA frontend | tailwindcss, postcss, autoprefixer | MIT |
| WYA frontend | vite, typescript | MIT, Apache-2.0 |
| TryOn frontend | @react-three/fiber, @react-three/drei | MIT |
| TryOn frontend | express, multer | MIT |
| TryOn frontend | motion, lucide-react | MIT, ISC |
| TryOn frontend | react, react-dom, three | MIT |
| TryOn frontend | tailwindcss, @tailwindcss/vite | MIT |
| TryOn frontend | vite, esbuild, tsx, typescript | MIT, MIT, MIT, Apache-2.0 |
| VELARIS frontend | react, react-dom | MIT |
| VELARIS frontend | dompurify | MPL-2.0 OR Apache-2.0 |
| VELARIS frontend | motion, lucide-react | MIT, ISC |
| VELARIS frontend | tailwindcss, @tailwindcss/vite | MIT |
| VELARIS frontend | vite, typescript | MIT, Apache-2.0 |
| Luna Stylist frontend | react, react-dom, motion | MIT |
| Luna Stylist frontend | lucide-react | ISC |
| Luna Stylist frontend | tailwindcss, @tailwindcss/vite | MIT |
| Luna Stylist frontend | vite, typescript | MIT, Apache-2.0 |

Notable transitive terms seen in installed trees: `lightningcss` (MPL-2.0),
`caniuse-lite` (CC-BY-4.0), `tslib` (0BSD), `source-map-js` (BSD-3-Clause),
`graceful-fs` in BATISSE (BlueOak-1.0.0).

## ML models, checkpoints and inference providers

No license file accompanies most model weights in this repository. The
following table records what each entry is and what is known (or not known)
about its terms.

| Model / provider | Where | Terms |
|---|---|---|
| `type_classifier.pt`, `style_classifier.pt` | `Velaris-From-Inspiration-to-Jewellery-Design-main/backend/ml/checkpoints/` | **UNKNOWN / undocumented.** No model card, author or license is recorded in the repository. Do not redistribute until provenance is established. |
| Gemstone detector (YOLO / OWL-ViT path) | VELARIS detection, `ar-vr/backend/app/main.py` | Depends on the weights used: Ultralytics YOLO weights are AGPL-3.0 or commercial; OWL-ViT weights from Hugging Face carry their model-card license. |
| Avatar reconstruction checkpoint | `AVATAR_RECONSTRUCTION_CHECKPOINT` (not bundled) | Depends on the checkpoint obtained; the CPU provider is original code, the GPU provider is optional. |
| MediaPipe hand/pose models | TryOn | MediaPipe framework Apache-2.0; bundled model assets follow Google's model terms. |
| rembg / U²-Net style segmentation weights | WYA, TryOn | rembg code MIT; each model weight has its own source and license. |
| Hugging Face models (transformers, diffusers) | WYA, TryOn, VELARIS, gateway ML adapters | Per model card: some Apache-2.0/MIT, some research-only or gated. Check each model id before shipping. |
| Hugging Face Inference API | VELARIS presentation renders | Hugging Face terms of service plus the selected model's license. |
| OpenRouter / Google / Meta / Mistral model chain | gateway `DEFAULT_MODEL_CHAIN` | Each provider's terms and each model's license; model names alone do not grant rights. |
| WYA Luna router | Luna chat (`LUNA_LIVE_PROVIDER=wya`) | WYA's own code plus whichever model WYA is configured to call. |

If you add or download weights, record the model id, source URL, license and
whether commercial use is allowed in this table.

## Media and assets

| Asset group | Where | Terms |
|---|---|---|
| CC0 media ledger | `CC0_ASSET_LEDGER.md` | CC0-1.0 **when the listed assets are actually added**; the ledger is currently a template and the listed paths do not yet exist. |
| TryOn mannequin GLBs | `TryOn-main/public/models/`, `TryOn-main/dist/models/` | No license file is bundled. Treat as all-rights-reserved until the owner documents them. |
| Gateway avatar GLBs / capture PNGs | `ar-vr/backend/app/assets/` | No license file is bundled. Runtime captures include third-party avatar renderings; treat as all-rights-reserved until documented. |
| `wya-test.glb` | `ar-vr/backend/app/tests/models/` | Test fixture; no separate license recorded. |

## How to audit / regenerate

```bash
# Python direct dependencies per project
find . -path '*/node_modules' -prune -o -name 'requirements*.txt' -print

# Installed Python licenses (for whatever is installed in the environment)
python -m pip install pip-licenses && pip-licenses --format=markdown

# JavaScript dependency licenses
npx license-checker --summary          # or: npx license-checker --json
npx @cyclonedx/cyclonedx-npm --output-file sbom.json

# Model and asset inventory
find . -path '*/node_modules' -prune -o -type f \
  \( -name '*.pt' -o -name '*.pth' -o -name '*.onnx' -o -name '*.safetensors' \
     -o -name '*.glb' -o -name '*.gltf' -o -name '*.tflite' \) -print
```

Before any public distribution, resolve the **UNKNOWN** checkpoint entries and
the unlicensed GLB/media assets listed above.
