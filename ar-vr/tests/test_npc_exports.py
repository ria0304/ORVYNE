"""Every NPC module's __all__ must export names that actually exist."""

from __future__ import annotations

import importlib
import pkgutil

import pytest

from app.npc import __path__ as npc_paths


@pytest.mark.parametrize(
    "module_name",
    sorted(module.name for module in pkgutil.iter_modules(npc_paths) if not module.name.startswith("_")),
)
def test_npc_exports_are_defined(module_name: str):
    module = importlib.import_module(f"app.npc.{module_name}")
    exports = getattr(module, "__all__", None)
    if exports is None:
        return
    missing = [name for name in exports if not hasattr(module, name)]
    assert not missing, f"app.npc.{module_name}.__all__ lists undefined names: {missing}"
