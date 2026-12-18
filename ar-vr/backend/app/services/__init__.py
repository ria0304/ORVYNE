"""ar-vr Integration Layer — Service adapters for existing projects.

Each adapter mediates communication between the integration layer and its
respective independent project backend. Adapters:
- Translate shared schemas to project-specific API requests
- Handle authentication (project-specific JWTs, API keys)
- Handle error mapping and response normalization
- Never modify the target project's code or database
"""

from __future__ import annotations

from typing import Any, Dict, Optional

import httpx

from . import batisse_service, tryon_service, velaris_service, wya_service

__all__ = [
    "batisse_service",
    "tryon_service",
    "velaris_service",
    "wya_service",
]