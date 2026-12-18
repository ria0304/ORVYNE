"""Export the gateway's OpenAPI schema as the shared service contract.

Every sub-project (BATISSE, WYA, TryOn, VELARIS, Luna Stylist, frontend) codes
against one generated contract instead of hand-written assumptions:

    python3 scripts/export_openapi.py            # writes contracts/openapi.json
    npx openapi-typescript contracts/openapi.json -o src/lib/gateway-types.ts

Run from the ar-vr directory with the backend on PYTHONPATH:

    PYTHONPATH=backend python3 scripts/export_openapi.py
"""

from __future__ import annotations

import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "contracts" / "openapi.json"


def main() -> int:
    # Importing the app only builds the ASGI object; no server or DB is opened.
    os.environ.setdefault("ORVYNE_ENV", "test")
    os.environ.setdefault("INTEGRATION_JWT_SECRET", "contract-export-secret-at-least-32-chars")
    sys.path.insert(0, str(ROOT / "backend"))
    from app.main import app  # noqa: E402

    schema = app.openapi()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote {OUT} ({len(schema.get('paths', {}))} paths)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
