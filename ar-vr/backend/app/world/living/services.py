"""Public services: utilities, healthcare, education and community planning."""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ... import database, mall
from . import core

logger = logging.getLogger(__name__)

UTILITY_TYPES = ("water", "electricity", "gas", "internet", "sanitation")

HEALTH_INDICATORS = ("healthy", "sick", "recovering", "critical")

EDUCATION_PROGRAMMES = (
    "literacy", "numeracy", "secondary", "tertiary", "vocational", "apprenticeship",
)


def list_utilities(db: Session, user_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """List utility services for a user or globally."""
    query = db.query(database.UtilityService)  # type: ignore
    if user_id is not None:
        query = query.filter_by(user_id=user_id)
    return [
        {
            "service_id": row.service_id,
            "user_id": row.user_id,
            "utility_type": row.utility_type,
            "status": row.status,
            "installed_day": row.installed_day,
            "last_maintenance": row.last_maintenance,
            "efficiency": float(row.efficiency or 1.0),
        }
        for row in query.all()
    ]


def install_utility(
    db: Session,
    user_id: str,
    *,
    utility_type: str,
    destination_id: str,
    cost: int = 100,
) -> Dict[str, Any]:
    """Install a utility service at a destination."""
    if utility_type not in UTILITY_TYPES:
        raise LookupError(f"unknown utility type: {utility_type}")
    # Check if already installed
    existing = db.query(database.UtilityService).filter_by(  # type: ignore
        user_id=user_id, utility_type=utility_type, destination_id=destination_id
    ).first()
    if existing is not None:
        return {"service_id": existing.service_id, "utility_type": existing.utility_type, "replayed": True}
    wallet = mall.get_wallet(db, user_id)
    if int(wallet.get("credits", 0)) < cost:
        raise LookupError("insufficient credits for utility installation")
    mall.apply_credit_delta(
        db, user_id, amount=-cost, kind="utility_install",
        description=f"Installed {utility_type} utility at {destination_id}",
        idempotency_key=f"utility:{utility_type}:{destination_id}",
        commit=False,
    )
    row = database.UtilityService(  # type: ignore
        service_id=f"utility:{utility_type}:{destination_id}:{user_id}",
        user_id=user_id,
        utility_type=utility_type,
        destination_id=destination_id,
        status="operational",
        installed_day=0,
        last_maintenance=0,
        efficiency=1.0,
    )
    db.add(row)
    db.flush()
    core.record_player_impact(
        db, user_id=user_id, action_type="utility_install", target_id=row.service_id,
        target_type="utility", effect_on="infrastructure",
        effect_description=f"installed {utility_type} utility at {destination_id}",
    )
    core.record_timeline(
        db,
        event_id=f"timeline:{row.service_id}",
        event_type="infrastructure",
        title=f"Utility installed: {utility_type}",
        day_index=0,
        actor_user_id=user_id,
        metadata={"source": "utility", "utility_type": utility_type, "destination_id": destination_id},
    )
    db.flush()
    return {"service_id": row.service_id, "utility_type": utility_type, "cost": cost, "replayed": False}


def provide_healthcare(
    db: Session,
    user_id: str,
    *,
    destination_id: str,
    service_type: str = "general",
    cost: int = 50,
) -> Dict[str, Any]:
    """Provide healthcare service at a destination."""
    if service_type not in ("general", "specialist", "emergency"):
        raise LookupError(f"unknown healthcare service type: {service_type}")
    wallet = mall.get_wallet(db, user_id)
    if int(wallet.get("credits", 0)) < cost:
        raise LookupError("insufficient credits for healthcare")
    mall.apply_credit_delta(
        db, user_id, amount=-cost, kind="healthcare_provide",
        description=f"Healthcare {service_type} at {destination_id}",
        idempotency_key=f"healthcare:{service_type}:{destination_id}:{user_id}",
    )
    core.record_player_impact(
        db, user_id=user_id, action_type="healthcare_provide", target_id=destination_id,
        target_type="destination", effect_on="wellbeing",
        effect_description=f"provided {service_type} healthcare at {destination_id}",
    )
    core.record_timeline(
        db,
        event_id=f"timeline:healthcare:{destination_id}",
        event_type="healthcare",
        title=f"Healthcare provided: {service_type}",
        day_index=0,
        actor_user_id=user_id,
        metadata={"source": "healthcare", "service_type": service_type, "destination_id": destination_id},
    )
    db.flush()
    return {"service_id": f"healthcare:{service_type}:{destination_id}", "cost": cost, "message": f"Healthcare {service_type} provided"}


def enroll_education(
    db: Session,
    user_id: str,
    *,
    destination_id: str,
    program: str,
    cost: int = 80,
) -> Dict[str, Any]:
    """Enroll in an education programme at a destination."""
    if program not in EDUCATION_PROGRAMMES:
        raise LookupError(f"unknown education programme: {program}")
    wallet = mall.get_wallet(db, user_id)
    if int(wallet.get("credits", 0)) < cost:
        raise LookupError("insufficient credits for education")
    mall.apply_credit_delta(
        db, user_id, amount=-cost, kind="education_enrol",
        description=f"Enrolled in {program} at {destination_id}",
        idempotency_key=f"education:{program}:{destination_id}:{user_id}",
    )
    core.record_player_impact(
        db, user_id=user_id, action_type="education_enrol", target_id=destination_id,
        target_type="destination", effect_on="wellbeing",
        effect_description=f"enrolled in {program} education at {destination_id}",
    )
    core.record_timeline(
        db,
        event_id=f"timeline:education:{destination_id}",
        event_type="education",
        title=f"Education enrolled: {program}",
        day_index=0,
        actor_user_id=user_id,
        metadata={"source": "education", "program": program, "destination_id": destination_id},
    )
    db.flush()
    return {"service_id": f"education:{program}:{destination_id}", "cost": cost, "program": program, "message": f"Enrolled in {program}"}


def city_governance_overview(db: Session) -> Dict[str, Any]:
    """Get city governance overview: districts, projects, services."""
    from .. import city_development
    districts = city_development.list_districts(db)
    projects = city_development.list_projects(db)
    utilities = list_utilities(db)
    return {
        "districts": districts,
        "active_projects": [p for p in projects if p["status"] == "active"],
        "completed_projects": [p for p in projects if p["status"] == "completed"],
        "utilities": utilities,
        "total_districts": len(districts),
        "total_projects": len(projects),
    }


__all__ = [
    "EDUCATION_PROGRAMMES",
    "HEALTH_INDICATORS",
    "UTILITY_TYPES",
    "city_governance_overview",
    "enroll_education",
    "install_utility",
    "list_utilities",
    "provide_healthcare",
]
