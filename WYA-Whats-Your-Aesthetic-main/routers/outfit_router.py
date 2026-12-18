import json
import logging
import uuid
from datetime import datetime
from typing import Any, Dict

from auth_utils import UserProfile, get_current_user
from database import get_db
from fastapi import APIRouter, Depends, HTTPException
from schemas import OutfitCreate

router = APIRouter(prefix="/api/outfits", tags=["outfits"])
logger = logging.getLogger("uvicorn.error")


@router.get("")
async def get_outfits(user: UserProfile = Depends(get_current_user)):
    conn = get_db()
    outfits = conn.execute(
        "SELECT * FROM saved_outfits WHERE user_id = ? ORDER BY created_date DESC",
        (user.user_id,)
    ).fetchall()
    conn.close()

    result = []
    for outfit in outfits:
        try:
            items = json.loads(outfit['items_json']) if outfit['items_json'] else []
        except Exception:
            logger.warning("unexpected error in %s", "get_outfits", exc_info=True)
            items = []
        result.append({
            "id": outfit['outfit_id'], "name": outfit['name'],
            "vibe": outfit['vibe'], "items": items,
            "item_ids": [str(it.get("item_id")) for it in items if isinstance(it, dict) and it.get("item_id")],
            "is_daily": bool(outfit['is_daily']),
            "is_manual": not bool(outfit['is_daily']),
            "worn_at": outfit['last_worn'],
            "created_date": outfit['created_date'],
            "worn_count": outfit['worn_count'], "last_worn": outfit['last_worn']
        })
    return result


@router.post("")
async def save_outfit(data: OutfitCreate, user: UserProfile = Depends(get_current_user)):
    outfit_id = str(uuid.uuid4())
    conn = get_db()
    now = datetime.utcnow().isoformat()
    items = [item.dict() for item in data.items]
    # The client may send only wardrobe ids (Daily Drop) or raw images
    # (manual outfits); resolve them so the outfit round-trips.
    if not items and data.item_ids:
        placeholders = ",".join("?" for _ in data.item_ids)
        rows = conn.execute(
            f"SELECT item_id, name, category, color, image_url FROM wardrobe_items WHERE user_id = ? AND item_id IN ({placeholders})",  # noqa: S608 - values are parameterised; placeholders are "?" only
            (user.user_id, *data.item_ids),
        ).fetchall()
        by_id = {row["item_id"]: dict(row) for row in rows}
        # Keep ids even if the wardrobe row is gone, so nothing is silently dropped.
        items = [
            by_id.get(i) or {"item_id": i, "name": "", "category": "", "color": "", "image_url": None}
            for i in data.item_ids
        ]
    if not items and data.image_urls:
        items = [
            {"item_id": f"manual-{index}", "name": "Manual item", "category": "", "color": "", "image_url": url}
            for index, url in enumerate(data.image_urls)
        ]
    conn.execute(
        """INSERT INTO saved_outfits
           (outfit_id, user_id, name, vibe, items_json, is_daily, created_date)
           VALUES (?,?,?,?,?,?,?)""",
        (outfit_id, user.user_id, data.name, data.vibe,
         json.dumps(items), 1 if data.is_daily else 0,
         data.created_date or now)
    )
    conn.commit()
    conn.close()
    return {"success": True, "id": outfit_id}


@router.delete("/{outfit_id}")
async def delete_outfit(outfit_id: str, user: UserProfile = Depends(get_current_user)):
    conn = get_db()
    cursor = conn.execute(
        "DELETE FROM saved_outfits WHERE outfit_id = ? AND user_id = ?",
        (outfit_id, user.user_id)
    )
    if cursor.rowcount == 0:
        conn.rollback()
        conn.close()
        raise HTTPException(404, "Outfit not found")
    conn.commit()
    conn.close()
    return {"success": True}


@router.post("/{outfit_id}/worn")
async def log_outfit_wear(outfit_id: str, data: Dict[str, Any], user: UserProfile = Depends(get_current_user)):
    conn = get_db()
    worn_at = data.get('worn_at', datetime.utcnow().isoformat())

    outfit = conn.execute(
        "SELECT * FROM saved_outfits WHERE outfit_id = ? AND user_id = ?",
        (outfit_id, user.user_id)
    ).fetchone()

    if not outfit:
        conn.close()
        raise HTTPException(status_code=404, detail="Outfit not found")

    conn.execute(
        "INSERT INTO outfit_wear_history (outfit_id, user_id, worn_at) VALUES (?,?,?)",
        (outfit_id, user.user_id, worn_at)
    )
    conn.execute(
        "UPDATE saved_outfits SET worn_count = worn_count + 1, last_worn = ? WHERE outfit_id = ?",
        (worn_at, outfit_id)
    )
    conn.commit()
    conn.close()
    return {"success": True, "worn_at": worn_at}


@router.get("/{outfit_id}/wear-history")
async def get_outfit_wear_history(outfit_id: str, user: UserProfile = Depends(get_current_user)):
    conn = get_db()
    history = conn.execute(
        "SELECT worn_at FROM outfit_wear_history WHERE outfit_id = ? AND user_id = ? ORDER BY worn_at DESC",
        (outfit_id, user.user_id)
    ).fetchall()
    conn.close()
    return [dict(row) for row in history]
