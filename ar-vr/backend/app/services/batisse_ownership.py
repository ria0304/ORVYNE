"""Authenticated ownership resolution for linked BATISSE projects.

A user may own several BATISSE projects. ``IntegrationMetadata.batisse_project_id``
remains the active/legacy link, while ``batisse_project_ids`` lists every project
the gateway has verified as belonging to that user. Callers must resolve a
project through these helpers instead of assuming a fixed project id.
"""

from __future__ import annotations

from typing import Any, List, Optional

from sqlalchemy.orm import Session

from .. import database


def _coerce_id(value: Any) -> Optional[int]:
    if isinstance(value, bool):
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _meta(db: Session, user_id: str, create: bool = False) -> Optional[Any]:
    meta = db.query(database.IntegrationMetadata).filter_by(user_id=user_id).first()
    if meta is None and create:
        meta = database.IntegrationMetadata(user_id=user_id, room_assignments={})
        db.add(meta)
    return meta


def _ids_from_meta(meta: Any) -> List[int]:
    ids: List[int] = []
    raw = getattr(meta, "batisse_project_ids", None)
    if isinstance(raw, list):
        for item in raw:
            coerced = _coerce_id(item)
            if coerced is not None and coerced not in ids:
                ids.append(coerced)
    legacy = _coerce_id(getattr(meta, "batisse_project_id", None))
    if legacy is not None and legacy not in ids:
        ids.append(legacy)
    return ids


def linked_project_ids(db: Session, user_id: str) -> List[int]:
    """All BATISSE project ids currently linked to this authenticated user."""
    meta = _meta(db, user_id)
    return _ids_from_meta(meta) if meta is not None else []


def owns_project(db: Session, user_id: str, project_id: Any) -> bool:
    coerced = _coerce_id(project_id)
    return coerced is not None and coerced in linked_project_ids(db, user_id)


def resolve_project_id(
    db: Session,
    user_id: str,
    requested_project_id: Any = None,
) -> Optional[int]:
    """Resolve the relevant owned project, or None when authorization fails.

    An explicit ``requested_project_id`` is only accepted when it is linked to
    ``user_id``. Otherwise the user's active project is used, falling back to
    the legacy link and finally the most recently linked project.
    """
    meta = _meta(db, user_id)
    if meta is None:
        return None
    ids = _ids_from_meta(meta)
    if not ids:
        return None
    if requested_project_id is not None:
        requested = _coerce_id(requested_project_id)
        return requested if requested in ids else None
    active = _coerce_id(getattr(meta, "active_batisse_project_id", None))
    if active is not None and active in ids:
        return active
    legacy = _coerce_id(getattr(meta, "batisse_project_id", None))
    if legacy is not None and legacy in ids:
        return legacy
    return ids[0]


def link_project(db: Session, user_id: str, project_id: Any, *, activate: bool = True) -> List[int]:
    """Link a project to the user (idempotent) and optionally make it active."""
    coerced = _coerce_id(project_id)
    if coerced is None:
        raise ValueError("project_id must be a positive integer")
    meta = _meta(db, user_id, create=True)
    assert meta is not None
    ids = _ids_from_meta(meta)
    if coerced not in ids:
        ids.append(coerced)
    meta.batisse_project_ids = ids
    if activate or not _coerce_id(getattr(meta, "batisse_project_id", None)):
        meta.batisse_project_id = coerced
        meta.active_batisse_project_id = coerced
    db.commit()
    return ids


def select_project(db: Session, user_id: str, project_id: Any) -> bool:
    """Make an already-linked project the user's active BATISSE project."""
    coerced = _coerce_id(project_id)
    meta = _meta(db, user_id)
    if coerced is None or meta is None or coerced not in _ids_from_meta(meta):
        return False
    meta.active_batisse_project_id = coerced
    meta.batisse_project_id = coerced
    db.commit()
    return True
