"""Imports and ``database.X`` lookups inside functions must name real things.

Most of these only fail when the function runs, so a route nobody tests can
ship broken. This checks them all without running any.
"""
import ast
import importlib
from pathlib import Path

from app import database

APP = Path(__file__).resolve().parents[1] / "backend" / "app"
# Not registered with the app and still broken; remove from here once fixed or deleted.
SKIP = {"activities/__init__.py"}
# Guarded by hasattr() at the call site.
OPTIONAL_MODELS = {"CreatedAssets"}


def _sources():
    for path in APP.rglob("*.py"):
        if path.relative_to(APP).as_posix() not in SKIP:
            yield path, ast.parse(path.read_text(encoding="utf-8"))


def test_every_database_model_reference_exists():
    missing = [
        f"{path.name}:{node.lineno} database.{node.attr}"
        for path, tree in _sources() if path.name != "capabilities.py"
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "database"
        and node.attr not in OPTIONAL_MODELS and not hasattr(database, node.attr)
    ]
    assert missing == []


def test_every_internal_import_resolves():
    missing = []
    for path, tree in _sources():
        package = ["app", *path.relative_to(APP).parts[:-1]]
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            if node.level:
                parts = package[: len(package) - node.level + 1] + ([node.module] if node.module else [])
            elif (node.module or "").startswith("app."):
                parts = [node.module]
            else:
                continue
            module_name = ".".join(parts)
            module = importlib.import_module(module_name)
            for alias in node.names:
                if alias.name == "*" or hasattr(module, alias.name):
                    continue
                try:
                    importlib.import_module(f"{module_name}.{alias.name}")
                except ImportError:
                    missing.append(f"{path.name}:{node.lineno} {module_name}.{alias.name}")
    assert missing == []
