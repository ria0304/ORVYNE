"""Typed environment parsing - every service reads configuration the same way."""
from __future__ import annotations

import os
from typing import Mapping, Optional


def env_str(name: str, default: str = "", env: Optional[Mapping[str, str]] = None) -> str:
    source = env if env is not None else os.environ
    return str(source.get(name, default) or default).strip()


def env_bool(name: str, default: bool = False, env: Optional[Mapping[str, str]] = None) -> bool:
    raw = env_str(name, "", env).lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def env_int(name: str, default: int = 0, env: Optional[Mapping[str, str]] = None) -> int:
    raw = env_str(name, "", env)
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def env_list(name: str, default: Optional[list[str]] = None, env: Optional[Mapping[str, str]] = None) -> list[str]:
    raw = env_str(name, "", env)
    if not raw:
        return list(default or [])
    return [item.strip() for item in raw.split(",") if item.strip()]
