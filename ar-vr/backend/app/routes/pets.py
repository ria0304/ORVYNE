"""Pet adoption/care endpoints (extracted from main.py)."""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException

from ...app import database
from ..services import pet_service
from ..auth import get_current_user
from ..gateway_helpers import _record_activity
from ..schemas import PetAdoptBody, PetCareBody, PetUpdateBody

router = APIRouter()


# ── Pets ──────────────────────────────────────────────────────────────────────

@router.get("/api/pets", tags=["pets"], summary="List the authenticated user's pets")
async def list_pets(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Return the caller's pets with server-computed needs and cooldowns."""
    db = database.get_db_session()
    try:
        return {"pets": pet_service.list_pets(db, auth_user_id), "max_pets": pet_service.MAX_PETS}
    finally:
        db.close()


@router.post("/api/pets/adopt", status_code=201, tags=["pets"], summary="Adopt a companion animal")
async def adopt_pet(body: PetAdoptBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        pet = pet_service.adopt(db, auth_user_id, body.species, body.name, body.coat_color)
        _record_activity(auth_user_id, "pet_adopted", {"species": pet["species"], "pet_id": pet["pet_id"]})
        return pet
    except pet_service.PetError as e:
        db.rollback()
        raise HTTPException(status_code=e.status_code, detail=e.detail) from e
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to adopt pet: {str(e)[:100]}") from e
    finally:
        db.close()


@router.put("/api/pets/{pet_id}", tags=["pets"], summary="Rename or customise a pet")
async def update_pet(pet_id: str, body: PetUpdateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return pet_service.update_pet(
            db, auth_user_id, pet_id,
            name=body.name, coat_color=body.coat_color, accessory=body.accessory,
        )
    except pet_service.PetError as e:
        db.rollback()
        raise HTTPException(status_code=e.status_code, detail=e.detail) from e
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to update pet: {str(e)[:100]}") from e
    finally:
        db.close()


@router.post("/api/pets/{pet_id}/care", tags=["pets"], summary="Feed, play with, groom, rest, walk or train a pet")
async def care_for_pet(pet_id: str, body: PetCareBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        pet = pet_service.care(db, auth_user_id, pet_id, body.action)
        _record_activity(auth_user_id, "pet_cared", {"action": body.action, "pet_id": pet_id})
        return pet
    except pet_service.PetError as e:
        db.rollback()
        raise HTTPException(status_code=e.status_code, detail=e.detail) from e
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to care for pet: {str(e)[:100]}") from e
    finally:
        db.close()


