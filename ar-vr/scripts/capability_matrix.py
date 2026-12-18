#!/usr/bin/env python3
"""Regenerate the ORVYNE capability matrix from code and configuration.

Usage (from the repository root):

    python ar-vr/scripts/capability_matrix.py

Writes ``report/CAPABILITY_MATRIX.md`` and ``report/CAPABILITY_MATRIX.json``.
The matrix is derived at generation time - do not hand-edit the outputs.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND = REPO_ROOT / "ar-vr" / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.capabilities import build_matrix, render_markdown  # noqa: E402


def main() -> int:
    matrix = build_matrix()
    out_dir = REPO_ROOT / "report"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "CAPABILITY_MATRIX.md").write_text(render_markdown(matrix), encoding="utf-8")
    (out_dir / "CAPABILITY_MATRIX.json").write_text(
        json.dumps(matrix, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    summary = ", ".join(f"{status}={count}" for status, count in matrix["summary"].items())
    print(f"capability matrix written to {out_dir} ({summary})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
