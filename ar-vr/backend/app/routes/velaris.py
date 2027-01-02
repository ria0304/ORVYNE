"""VELARIS jewellery endpoints: boutique, 3D mesh generation, classification, similar search, advisor (extracted from main.py)."""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import logging
import re
from typing import Any, Dict
from urllib.parse import quote

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import Response

from .. import config, database, mall, velaris_catalogue, velaris_image_classifier
from ..auth import get_current_user
from ..gateway_helpers import _activity_dedupe, _raise_mall_error, _record_activity, downstream_error
from ..services.velaris_service import get_velaris_service

router = APIRouter()

logger = logging.getLogger(__name__)

# ── VELARIS — Jewellery boutique ──────────────────────────────────────────────

def _persist_design_save(db: Any, user_id: str, design: Dict[str, Any], req: Dict[str, Any]) -> None:
    """Mirror a generated VELARIS design into the gateway's per-user design saves."""
    spec = design.get("spec") if isinstance(design.get("spec"), dict) else {}
    design_id = str(design.get("id") or "").strip()[:255]
    if not design_id:
        return
    row = db.query(database.DesignSaves).filter_by(user_id=user_id, design_id=design_id).first()
    if row is None:
        row = database.DesignSaves(user_id=user_id, design_id=design_id, times_generated=0)
        db.add(row)
    try:
        carat = float(spec.get("carat") or req.get("carat") or 0) or None
    except (TypeError, ValueError):
        carat = None
    row.jewelry_type = str(spec.get("type") or req.get("jewelry_type") or "")[:50] or None
    row.gemstone = str(spec.get("stone") or req.get("gemstone") or "")[:50] or None
    row.metal = str(spec.get("metal") or req.get("metal") or "")[:50] or None
    row.shape = str(spec.get("shape") or req.get("shape") or "")[:50] or None
    row.carat = carat
    row.times_generated = int(row.times_generated or 0) + 1

    # ─── also mirror the design into the unified owned_items table ──────────────
    # so the user can wear the designed jewellery on their shared avatar
    from ..services.inventory_service import record_velaris_design_purchase  # type: ignore
    try:
        record_velaris_design_purchase(db, user_id, design, req)
    except Exception as exc:
        db.rollback()
        logger.warning("Failed to mirror VELARIS design to owned_items: %s", exc, exc_info=True)
        raise

    # Commit both the design save and the ownership mirror as one atomic transaction
    db.commit()


@router.post("/api/jewellery/generate-design", tags=["jewellery"], summary="Generate a jewellery design via VELARIS AI")
async def jewellery_generate_design(req: dict, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    try:
        design = await get_velaris_service().generate_design(req)
        if not isinstance(design, dict) or not design:
            raise HTTPException(status_code=502, detail="VELARIS returned an invalid design response")
        db = database.get_db_session()
        try:
            _persist_design_save(db, auth_user_id, design, req)
        except Exception as exc:
            db.rollback()
            logger.warning("Failed to persist jewellery design save: %s", exc, exc_info=True)
        finally:
            db.close()
        _design_id = str(design.get("id") or "").strip()
        _dedupe = (
            f"velaris_design_generated:{_design_id}" if _design_id
            else _activity_dedupe("velaris_design_generated", {
                "type": req.get("jewelry_type"), "gemstone": req.get("gemstone"),
                "metal": req.get("metal"), "shape": req.get("shape"), "carat": req.get("carat"),
            })
        )
        _record_activity(auth_user_id, "velaris_design_generated", {"source": "velaris", "design_id": _design_id},
                         dedupe_key=_dedupe)
        return design
    except HTTPException:
        raise
    except Exception as e:
        raise downstream_error("VELARIS", e) from e


@router.get("/api/jewellery/saved-designs", tags=["jewellery"], summary="List the signed-in user's saved jewellery designs")
def jewellery_saved_designs(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = (
            db.query(database.DesignSaves)
            .filter_by(user_id=auth_user_id)
            .order_by(database.DesignSaves.generated_at.desc())
            .limit(100)
            .all()
        )
        return {"designs": [{
            "design_id": r.design_id,
            "jewelry_type": r.jewelry_type,
            "gemstone": r.gemstone,
            "metal": r.metal,
            "carat": r.carat,
            "shape": r.shape,
            "generated_at": r.generated_at.isoformat() if r.generated_at else None,
            "times_generated": int(r.times_generated or 0),
        } for r in rows]}
    finally:
        db.close()


@router.get("/api/velaris/catalogue", tags=["velaris"], summary="Authored VELARIS jewellery catalogue (priced pieces)")
def velaris_catalogue_list(
    slot: str | None = Query(default=None, max_length=24),
    q: str | None = Query(default=None, max_length=80),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """The real VELARIS catalogue: authored pieces with prices, stock and the
    signed-in user's ownership. Distinct from trends, which are inspiration
    only and carry no price/stock/ownership."""
    db = database.get_db_session()
    try:
        return velaris_catalogue.catalogue_payload(db, auth_user_id, slot=slot, query=q)
    finally:
        db.close()


@router.post("/api/velaris/catalogue/{product_id}/purchase", tags=["velaris"], summary="Buy one VELARIS catalogue piece (idempotent)")
def velaris_catalogue_purchase(
    product_id: str,
    idempotency_header: str | None = Header(default=None, alias="Idempotency-Key"),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Purchase via the server-authoritative wallet; the piece lands in the
    user's wardrobe/inventory projection and can then be worn on the shared
    avatar. Replays with the same key charge nothing twice."""
    db = database.get_db_session()
    try:
        result = velaris_catalogue.purchase_piece(db, auth_user_id, product_id, idempotency_header)
        _record_activity(auth_user_id, "velaris_piece_purchased", {"product_id": product_id}, db=db)
        return result
    except mall.MallError as error:
        db.rollback()
        _raise_mall_error(error)
    finally:
        db.close()


@router.get("/api/jewellery/designs", tags=["jewellery"], summary="VELARIS design trends (inspiration, not a catalogue)")
async def jewellery_list_designs(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    try:
        designs = await get_velaris_service().list_designs()
        if not isinstance(designs, dict):
            raise HTTPException(status_code=502, detail="VELARIS returned an invalid design list")
        return designs
    except HTTPException:
        raise
    except Exception as e:
        raise downstream_error("VELARIS", e) from e


# ── VELARIS — 3D jewellery mesh generation ──────────────────────────────────

def _velaris_mesh_signature(design_id: str) -> str:
    return hmac.new(
        config.INTEGRATION_JWT_SECRET.encode("utf-8"),
        f"velaris-mesh:{design_id}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _velaris_mesh_file_url(request: Request, design_id: str) -> str:
    base = str(request.base_url).rstrip("/")
    return (
        f"{base}/api/velaris/mesh-files/{quote(design_id, safe='')}"
        f"?key={_velaris_mesh_signature(design_id)}"
    )


@router.post(
    "/api/velaris/mesh",
    tags=["velaris"],
    summary="Generate 3D jewellery mesh",
)
async def velaris_generate_3d_mesh(req: dict, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Generate a 3D jewellery mesh via VELARIS rendering pipeline.

    Uses trimesh + PBR-inspired material parameters to produce a watertight
    triangle mesh exported as a GLTF data URI. This enables web-based 3D
    viewing of VELARIS designs in three.js, React Three Fiber, or any GLTF
    viewer.

    Design parameters (gemstone, metal, carat, shape, jewelry type) may be
    supplied in the request body; if omitted, the method will first call
    /api/generate-design to infer them.
    """
    from app.services.velaris_service import get_velaris_service
    svc = get_velaris_service()
    result = await svc.generate_3d_mesh(req)
    if "error" in result:
        # Never report a failed generation as HTTP 200.
        raise HTTPException(status_code=result.get("status_code", 502), detail=result["error"])
    _record_activity(auth_user_id, "velaris_mesh_generated", {"jewelry_type": str(req.get("jewelry_type") or "")[:40]},
                     dedupe_key=_activity_dedupe("velaris_mesh_generated", req))
    # Workshop designs persist (deterministic id from the parameters), so the
    # atelier can list "my designs" and regenerate/wear them later. Inferred
    # designs without explicit parameters are not saved — they cannot be
    # reproduced faithfully.
    jewelry_type = str(req.get("jewelry_type") or "").strip().lower()
    if jewelry_type:
        import hashlib
        gemstone = str(req.get("gemstone") or "diamond").strip().lower()
        metal = str(req.get("metal") or "yellow gold").strip().lower()
        shape = str(req.get("shape") or "round").strip().lower()
        try:
            carat = float(req.get("carat") or 1.0)
        except (TypeError, ValueError):
            carat = 1.0
        design_id = "velaris-" + hashlib.sha1(
            f"{jewelry_type}|{metal}|{gemstone}|{shape}|{carat:.2f}".encode("utf-8"),
            usedforsecurity=False,
        ).hexdigest()[:16]
        db = database.get_db_session()
        try:
            _persist_design_save(db, auth_user_id, {
                "id": design_id,
                "spec": {
                    "type": jewelry_type, "stone": gemstone, "metal": metal,
                    "shape": shape, "carat": carat,
                },
            }, req)
            result["design_id"] = design_id
            result["saved"] = True
            result["mesh_asset_url"] = _velaris_mesh_file_url(request, design_id)
        except Exception as exc:  # best-effort mirror; the mesh itself succeeded
            db.rollback()
            logger.warning("Failed to persist velaris mesh design save: %s", exc, exc_info=True)
        finally:
            db.close()
    return result


@router.get(
    "/api/velaris/mesh-files/{design_id}",
    tags=["velaris"],
    summary="Reload a generated VELARIS mesh as GLB by signed reference",
)
async def velaris_mesh_file(design_id: str, key: str = Query(default="")) -> Response:
    """Serve a deterministic generated mesh for a saved design.

    The signed URL (returned as ``mesh_asset_url``) lets the avatar GLTF loader
    wear the real piece across reloads and sessions without storing raw GLB
    data URIs in outfit records. The design id encodes the parameters, and
    the saved row supplies them for regeneration; no private account data is
    exposed by the mesh itself.
    """
    if not re.fullmatch(r"velaris-[0-9a-f]{16}", design_id or ""):
        raise HTTPException(status_code=404, detail="VELARIS mesh not found")
    expected = _velaris_mesh_signature(design_id)
    if not hmac.compare_digest(str(key or ""), expected):
        raise HTTPException(status_code=403, detail="Invalid VELARIS mesh reference")
    db = database.get_db_session()
    try:
        row = db.query(database.DesignSaves).filter_by(design_id=design_id).first()
        if row is None:
            raise HTTPException(status_code=404, detail="VELARIS design not found")
        payload = {
            "jewelry_type": row.jewelry_type or "ring",
            "gemstone": row.gemstone or "diamond",
            "metal": row.metal or "yellow gold",
            "shape": row.shape or "round",
            "carat": float(row.carat or 1.0),
        }
    finally:
        db.close()
    result = await get_velaris_service().generate_3d_mesh(payload)
    mesh_url = str(result.get("mesh_url") or "")
    prefix = "data:model/gltf-binary;base64,"
    if "error" in result or not mesh_url.startswith(prefix):
        raise HTTPException(status_code=502, detail="VELARIS mesh could not be rendered")
    try:
        glb = base64.b64decode(mesh_url[len(prefix):], validate=True)
    except (ValueError, binascii.Error) as __exc_1:
        raise HTTPException(status_code=502, detail="VELARIS mesh encoding was invalid") from __exc_1
    if not glb.startswith(b"glTF"):
        raise HTTPException(status_code=502, detail="VELARIS mesh was not a valid GLB")
    return Response(
        content=glb,
        media_type="model/gltf-binary",
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )


# ── VELARIS — Jewellery type classification (with local fallback) ───────────

_JEWELRY_TYPE_KEYWORDS = {
    "watch": ["watch", "timepiece", "wristwatch", "dial"],
    "ring": ["ring", "band", "wedding", "engagement"],
    "necklace": ["necklace", "chain", "pendant", "choker"],
    "bracelet": ["bracelet", "bangle", "cuff"],
    "earrings": ["earring", "stud", "hoop", "drop"],
}


def _classify_type_from_text(text: str) -> str:
    """Keyword-based jewelry type classification fallback."""
    lowered = (text or "").lower()
    for jtype, keywords in _JEWELRY_TYPE_KEYWORDS.items():
        if any(kw in lowered for kw in keywords):
            return jtype
    return "ring"


@router.post("/api/velaris/classify-type", tags=["velaris"], summary="Classify jewellery type (with local fallback)")
async def velaris_classify_type(req: dict, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Classify a jewellery design type from sketch/photo.

    Tries the VELARIS backend first (uses trained type classifier if available).
    Falls back to keyword-based classification from the image description or
    filename when the backend classifier is unavailable.
    """
    image_desc = req.get("image_description") or req.get("filename") or req.get("name") or ""
    try:
        result = await get_velaris_service().classify_type(req)
        # VELARIS answers 200 with available=false when its checkpoint is missing;
        # that is not a classification and must fall through to the local path.
        if isinstance(result, dict) and "error" not in result and result.get("available") is not False and result.get("type"):
            _record_activity(auth_user_id, "velaris_classify_type", {"source": "velaris", "type": str(result.get("type", ""))[:40]})
            # The standalone CNN temperature-scales confidences down (~0.3 is
            # typical even when right), so never discard its top-1 — but when
            # it is unsure, attach the local CV reading for transparency.
            confidence = result.get("confidence")
            if isinstance(confidence, (int, float)) and confidence < 0.45:
                local_cv = velaris_image_classifier.classify_type_from_image(_velaris_image_from(req))
                if local_cv is not None:
                    return {
                        **result,
                        "local_cv": {"type": local_cv["type"], "confidence": local_cv["confidence"]},
                        "note": "Trained CNN top-1 kept; low CNN confidence, so the local CV reading is attached for comparison.",
                    }
            return result
    except (KeyError, TypeError):
        pass  # fall through to local fallback
    # Real image-feature classification when an image was supplied — this
    # reads pixels (shape/hole/components), it does not guess from keywords.
    local_cv = velaris_image_classifier.classify_type_from_image(_velaris_image_from(req))
    if local_cv is not None:
        _record_activity(auth_user_id, "velaris_classify_type", {"source": "local-cv", "type": local_cv["type"]})
        return {**local_cv, "available": True}
    predicted = _classify_type_from_text(image_desc)
    _record_activity(auth_user_id, "velaris_classify_type", {"source": "local", "type": predicted})
    return {
        "type": predicted,
        "confidence": 0.5,
        "method": "keyword_fallback",
        "note": "No image supplied and trained classifier unavailable; classified from text keywords.",
    }


def _velaris_image_from(req: dict) -> Any:
    for key in ("image", "image_data", "sketch", "photo", "image_url"):
        value = req.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return None


@router.post("/api/velaris/classify-style", tags=["velaris"], summary="Classify jewellery style (CNN, else local CV features)")
async def velaris_classify_style(req: dict, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Traditional vs Modern: standalone style CNN first, then local image
    features (warm gold / ornateness vs cool minimal metal)."""
    try:
        result = await get_velaris_service().classify_style(req)
        if isinstance(result, dict) and "error" not in result and result.get("available") is not False and result.get("style"):
            _record_activity(auth_user_id, "velaris_classify_style", {"source": "velaris", "style": str(result.get("style", ""))[:40]})
            return {**result, "source": "velaris-cnn", "method": "trained_cnn"}
    except Exception:
        logger.warning("unexpected error in %s", "velaris_classify_style", exc_info=True)
        pass
    local = velaris_image_classifier.classify_style_from_image(_velaris_image_from(req))
    if local is not None:
        _record_activity(auth_user_id, "velaris_classify_style", {"source": "local-cv", "style": local["style"]})
        return {**local, "available": True}
    raise HTTPException(status_code=422, detail="A jewellery image is needed for style classification. Nothing was classified.")


@router.post("/api/velaris/detect-gemstones", tags=["velaris"], summary="Detect gemstones in an image (detector, else local colour CV)")
async def velaris_detect_gemstones(req: dict, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Gemstone boxes: standalone detector (YOLO/OWL-ViT) first, then local
    colour-blob CV (saturated hue clusters + bright sparkle)."""
    standalone_empty: Dict[str, Any] | None = None
    try:
        result = await get_velaris_service().detect_gemstones(req)
        if isinstance(result, dict) and "error" not in result and result.get("available") is not False:
            if result.get("detections"):
                _record_activity(auth_user_id, "velaris_detect_gemstones", {"source": "velaris", "count": len(result.get("detections") or [])})
                return result
            standalone_empty = result  # detector ran but found nothing: let CV try
    except Exception:
        logger.warning("unexpected error in %s", "velaris_detect_gemstones", exc_info=True)
        pass
    local = velaris_image_classifier.detect_gemstones_from_image(_velaris_image_from(req))
    if local is not None and local["detections"]:
        _record_activity(auth_user_id, "velaris_detect_gemstones", {"source": "local-cv", "count": len(local["detections"])})
        return local
    if standalone_empty is not None:
        return standalone_empty
    if local is not None:
        return local
    raise HTTPException(status_code=422, detail="A jewellery image is needed for gemstone detection. Nothing was detected.")


# ── VELARIS — Similar design search (with local fallback) ───────────────────

@router.post("/api/velaris/find-similar", tags=["velaris"], summary="Find similar jewellery designs (with local fallback)")
async def velaris_find_similar(req: dict, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Find similar jewellery designs.

    Tries the VELARIS backend first (uses trained similarity index if available).
    Falls back to returning the user's own saved designs when the backend
    similarity search is unavailable.
    """
    try:
        result = await get_velaris_service().find_similar(req)
        # available=false (similarity index not built) is not a result — fall
        # through to the user's own saved designs like the classify cascade.
        if isinstance(result, dict) and "error" not in result and result.get("available") is not False and (result.get("matches") or result.get("similar")):
            _record_activity(auth_user_id, "velaris_find_similar", {"source": "velaris"})
            return result
    except Exception:
        logger.warning("unexpected error in %s", "velaris_find_similar", exc_info=True)
        pass  # fall through to local fallback

    # Local fallback: return user's own saved designs as "similar"
    db = database.get_db_session()
    try:
        designs = db.query(database.DesignSaves).filter_by(user_id=auth_user_id).order_by(
            database.DesignSaves.generated_at.desc()
        ).limit(5).all()
        similar = [
            {
                "design_id": d.design_id,
                "jewelry_type": d.jewelry_type,
                "gemstone": d.gemstone,
                "metal": d.metal,
                "carat": d.carat,
                "shape": d.shape,
                "similarity": 1.0,
                "source": "local_fallback",
            }
            for d in designs
        ]
        _record_activity(auth_user_id, "velaris_find_similar", {"source": "local", "count": len(similar)})
        return {"similar": similar, "method": "local_fallback", "note": "Trained similarity index unavailable; returning your own saved designs."}
    finally:
        db.close()


# ── VELARIS — Jewellery advisor (with local fallback) ───────────────────────

@router.post("/api/jewellery-advisor", tags=["jewellery"], summary="Jewellery advice (with local fallback)")
async def jewellery_advisor(req: dict, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Get gemstone recommendations and gifting advice.

    Tries the VELARIS backend first. Falls back to local advice based on
    gemstone/metal preferences when the backend advisor is unavailable.
    """
    try:
        result = await get_velaris_service().jewellery_advisor(req)
        if isinstance(result, dict) and "error" not in result:
            _record_activity(auth_user_id, "velaris_advisor", {"source": "velaris"})
            return result
    except Exception:
        logger.warning("unexpected error in %s", "jewellery_advisor", exc_info=True)
        pass  # fall through to local fallback

    gemstone = (req.get("gemstone") or "diamond").lower()
    metal = (req.get("metal") or "yellow gold").lower()
    occasion = (req.get("occasion") or "general").lower()

    local_advice = {
        "diamond": "Timeless and versatile — suitable for any occasion.",
        "ruby": "Passionate and bold — ideal for anniversaries and romantic gifts.",
        "sapphire": "Wise and loyal — perfect for September birthdays and engagements.",
        "emerald": "Rich and vibrant — a classic choice for May birthdays.",
        "pearl": "Elegant and understated — wonderful for weddings and formal events.",
        "moissanite": "Brilliant and durable — an excellent diamond alternative.",
    }.get(gemstone, "A beautiful choice for any jewellery collection.")

    metal_advice = {
        "yellow gold": "Warm and traditional — pairs well with most gemstones.",
        "white gold": "Modern and sleek — enhances the brilliance of clear stones.",
        "rose gold": "Romantic and trendy — complements all skin tones.",
        "platinum": "Luxurious and durable — the premium choice for heirloom pieces.",
        "sterling silver": "Accessible and versatile — great for everyday wear.",
    }.get(metal, "A fine metal choice for jewellery.")

    _record_activity(auth_user_id, "velaris_advisor", {"source": "local", "gemstone": gemstone, "metal": metal})
    return {
        "advice": f"{local_advice} {metal_advice} Consider this {gemstone} in {metal} for a {occasion} piece.",
        "gemstone": gemstone,
        "metal": metal,
        "occasion": occasion,
        "method": "local_fallback",
        "note": "VELARIS advisor unavailable; providing local recommendations.",
    }


