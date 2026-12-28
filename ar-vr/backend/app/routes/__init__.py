"""ORVYNE API route modules.

Importing this package must not eagerly import every route module (several
feature modules were consolidated and old names are no longer present; eager
imports also triggered circular imports between route packages).
"""
from __future__ import annotations

__all__: list[str] = []
