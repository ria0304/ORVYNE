"""Versioned garment customisation designs."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ... import database
from ...services import inventory_service
from ..common import MAX_DESIGN_VERSIONS, MAX_DESIGNS, FashionSystemError, clean_text, colour_list, hex_colour
from .outfits import _GATEWAY_PREFIXES
from .support import _iso, _new_id

_DESIGN_TEXT_FIELDS: Dict[str, int] = {
    "material": 40, "texture": 40, "pattern": 40, "finish": 40, "print": 60,
    "embroidery": 60, "patch": 60, "logo": 40, "decal": 60,
    "graphic_placement": 40, "sleeve": 24, "collar": 24, "neckline": 24,
    "length": 24, "fit": 24, "trouser_length": 24, "skirt_length": 24,
    "accessory_placement": 40, "layering": 24, "stitching": 32,
    "buttons": 32, "distressing": 24, "wear": 24, "name": 80,
}


_DESIGN_COLOUR_FIELDS = ("color", "palette")


_FIELD_COST = {
    "color": 5, "palette": 5, "material": 15, "texture": 10, "pattern": 10,
    "finish": 8, "print": 12, "embroidery": 14, "patch": 10, "logo": 8,
    "decal": 10, "graphic_placement": 6, "sleeve": 8, "collar": 8,
    "neckline": 8, "length": 6, "fit": 6, "trouser_length": 6,
    "skirt_length": 6, "accessory_placement": 4, "layering": 4,
    "stitching": 6, "buttons": 4, "distressing": 6, "wear": 4, "name": 0,
}


def _clean_design_fields(raw: Any) -> Dict[str, Any]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise FashionSystemError(422, "customisation fields must be an object")
    cleaned: Dict[str, Any] = {}
    for key, value in raw.items():
        if key in _DESIGN_COLOUR_FIELDS:
            cleaned[key] = colour_list(value, key) if key == "palette" else hex_colour(value, key)
        elif key in _DESIGN_TEXT_FIELDS:
            text = clean_text(value, _DESIGN_TEXT_FIELDS[key])
            if text:
                cleaned[key] = text
        else:
            raise FashionSystemError(422, f"Unknown customisation field: {clean_text(key, 40)}")
    return cleaned


def _design_payload(row: database.FashionDesign) -> Dict[str, Any]:
    return {
        "design_id": row.design_id,
        "item_id": row.item_id,
        "name": row.name,
        "fields": dict(row.fields or {}),
        "status": row.status,
        "version": int(row.version or 1),
        "parent_design_id": row.parent_design_id,
        "shared": bool(row.shared),
        "cost": int(row.cost or 0),
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


def _design_row(db: Session, user_id: str, design_id: str) -> database.FashionDesign:
    row = db.query(database.FashionDesign).filter_by(user_id=user_id, design_id=design_id).first()
    if row is None:
        raise FashionSystemError(404, "Design not found")
    return row


def customisation_cost(fields: Dict[str, Any]) -> int:
    total = 20
    for key in fields:
        total += _FIELD_COST.get(key, 6)
    return min(total, 500)


def validate_customisation(
    db: Session,
    user_id: str,
    item_id: str,
    fields: Any,
) -> Dict[str, Any]:
    item = clean_text(item_id, 255)
    if not item:
        raise FashionSystemError(422, "Choose a garment to customise.")
    cleaned = _clean_design_fields(fields)
    owned = inventory_service.owns(db, user_id, item)
    unverified = not item.startswith(_GATEWAY_PREFIXES)
    errors: List[str] = []
    warnings: List[str] = []
    if not owned and not unverified:
        errors.append("You do not own that item yet.")
    if unverified:
        warnings.append("Ownership is verified by the wardrobe service for this item source.")
    if "print" in cleaned and "embroidery" in cleaned:
        warnings.append("A print and embroidery on the same panel can compete; check the preview.")
    if "logo" in cleaned:
        warnings.append("Logos are only allowed where licensing permits.")
    if cleaned.get("fit") and cleaned.get("layering"):
        warnings.append("Changing both fit and layering may affect garment collision.")
    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "owned": owned,
        "fields": cleaned,
        "cost": customisation_cost(cleaned),
    }


def save_design(
    db: Session,
    user_id: str,
    *,
    item_id: Any,
    fields: Any,
    name: Any = "",
    design_id: Optional[str] = None,
) -> Dict[str, Any]:
    report = validate_customisation(db, user_id, str(item_id or ""), fields)
    if not report["valid"]:
        raise FashionSystemError(409, " ".join(report["errors"]))
    if design_id:
        row = _design_row(db, user_id, design_id)
        if row.item_id != clean_text(item_id, 255):
            raise FashionSystemError(409, "A design cannot move to a different garment.")
        row.fields = report["fields"]
        row.name = clean_text(name, 80) or row.name
        row.version = int(row.version or 1) + 1
        row.cost = report["cost"]
    else:
        count = db.query(database.FashionDesign).filter_by(user_id=user_id).count()
        if count >= MAX_DESIGNS:
            raise FashionSystemError(409, f"You can keep at most {MAX_DESIGNS} designs.")
        row = database.FashionDesign(
            design_id=_new_id("dsg"),
            user_id=user_id,
            item_id=clean_text(item_id, 255),
            name=clean_text(name, 80) or "Untitled design",
            fields=report["fields"],
            cost=report["cost"],
        )
        db.add(row)
        db.flush()
    db.add(database.FashionDesignVersion(
        design_id=row.design_id,
        version=int(row.version),
        name=row.name,
        fields=dict(row.fields or {}),
    ))
    _trim_design_versions(db, row.design_id)
    db.commit()
    db.refresh(row)
    return _design_payload(row)


def _trim_design_versions(db: Session, design_id: str) -> None:
    rows = (
        db.query(database.FashionDesignVersion)
        .filter_by(design_id=design_id)
        .order_by(database.FashionDesignVersion.version.desc())
        .all()
    )
    for row in rows[MAX_DESIGN_VERSIONS:]:
        db.delete(row)


def list_designs(db: Session, user_id: str, item_id: Optional[str] = None) -> List[Dict[str, Any]]:
    q = db.query(database.FashionDesign).filter_by(user_id=user_id)
    if item_id:
        q = q.filter_by(item_id=clean_text(item_id, 255))
    rows = q.order_by(database.FashionDesign.updated_at.desc()).all()
    return [_design_payload(row) for row in rows]


def get_design(db: Session, user_id: str, design_id: str) -> Dict[str, Any]:
    return _design_payload(_design_row(db, user_id, design_id))


def design_versions(db: Session, user_id: str, design_id: str) -> List[Dict[str, Any]]:
    _design_row(db, user_id, design_id)
    rows = (
        db.query(database.FashionDesignVersion)
        .filter_by(design_id=design_id)
        .order_by(database.FashionDesignVersion.version.desc())
        .all()
    )
    return [
        {
            "version": int(row.version), "name": row.name,
            "fields": dict(row.fields or {}), "created_at": _iso(row.created_at),
        }
        for row in rows
    ]


def restore_design_version(db: Session, user_id: str, design_id: str, version: int) -> Dict[str, Any]:
    row = _design_row(db, user_id, design_id)
    snapshot = (
        db.query(database.FashionDesignVersion)
        .filter_by(design_id=design_id, version=int(version))
        .first()
    )
    if snapshot is None:
        raise FashionSystemError(404, "That design version does not exist.")
    row.fields = dict(snapshot.fields or {})
    row.name = snapshot.name
    row.version = int(row.version or 1) + 1
    row.cost = customisation_cost(row.fields)
    db.add(database.FashionDesignVersion(
        design_id=design_id, version=int(row.version), name=row.name, fields=dict(row.fields or {}),
    ))
    _trim_design_versions(db, design_id)
    db.commit()
    db.refresh(row)
    return _design_payload(row)


def duplicate_design(db: Session, user_id: str, design_id: str, name: Any = None) -> Dict[str, Any]:
    source = _design_row(db, user_id, design_id)
    count = db.query(database.FashionDesign).filter_by(user_id=user_id).count()
    if count >= MAX_DESIGNS:
        raise FashionSystemError(409, f"You can keep at most {MAX_DESIGNS} designs.")
    copy = database.FashionDesign(
        design_id=_new_id("dsg"),
        user_id=user_id,
        item_id=source.item_id,
        name=clean_text(name, 80) or f"Copy of {source.name}"[:80],
        fields=dict(source.fields or {}),
        parent_design_id=source.design_id,
        cost=int(source.cost or 0),
    )
    db.add(copy)
    db.flush()
    db.add(database.FashionDesignVersion(
        design_id=copy.design_id, version=1, name=copy.name, fields=dict(copy.fields or {}),
    ))
    db.commit()
    db.refresh(copy)
    return _design_payload(copy)


def share_design(db: Session, user_id: str, design_id: str, recipient_id: str) -> Dict[str, Any]:
    source = _design_row(db, user_id, design_id)
    recipient = clean_text(recipient_id, 64)
    if not recipient or recipient == user_id:
        raise FashionSystemError(422, "Choose a friend to share with.")
    if db.query(database.Account).filter_by(id=recipient).first() is None:
        raise FashionSystemError(404, "That player does not exist.")
    count = db.query(database.FashionDesign).filter_by(user_id=recipient).count()
    if count >= MAX_DESIGNS:
        raise FashionSystemError(409, "That player's design book is full.")
    copy = database.FashionDesign(
        design_id=_new_id("dsg"),
        user_id=recipient,
        item_id=source.item_id,
        name=source.name,
        fields=dict(source.fields or {}),
        parent_design_id=source.design_id,
        shared=True,
        cost=int(source.cost or 0),
    )
    source.shared = True
    db.add(copy)
    db.flush()
    db.add(database.FashionDesignVersion(
        design_id=copy.design_id, version=1, name=copy.name, fields=dict(copy.fields or {}),
    ))
    db.commit()
    db.refresh(copy)
    return {"shared_by": user_id, "design": _design_payload(copy)}
