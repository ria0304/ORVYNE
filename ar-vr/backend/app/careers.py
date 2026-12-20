"""Careers, skills and activity-validated projects.

A career is not a badge: each project snapshots real counters from the systems
that own the activity (saved looks, captures, placed furniture, jewellery
designs, neighbour conversations, mall purchases, crafts, pet care, completed
reminders, community posts) and only completes when the user performs *new*
activity after starting it.

Rewards are paid through the existing audited mall wallet ledger with a
per-user, per-project idempotency key, and through the existing progression XP
ledger with the same style of key, so a retried claim can never double-pay.
"""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..app import database, mall
from .services import progression_service

MAX_ACTIVE_PROJECTS = 3

SKILLS: Dict[str, str] = {
    "fashion": "Fashion & styling",
    "photography": "Photography",
    "architecture": "Architecture & interiors",
    "jewellery": "Jewellery design",
    "community": "Community & hosting",
    "business": "Business management",
}

CAREERS: Dict[str, Dict[str, Any]] = {
    "stylist": {
        "title": "Personal stylist",
        "skill": "fashion",
        "pillar": "stylist",
        "description": "Curate looks and help residents find their style.",
        "projects": [
            {"key": "first_lookbook", "title": "Save your first look", "kind": "saved_looks", "target": 1, "xp": 30, "credits": 20, "reputation": 1},
            {"key": "curated_three", "title": "Curate three looks", "kind": "saved_looks", "target": 3, "xp": 60, "credits": 40, "reputation": 2},
        ],
    },
    "photographer": {
        "title": "Photographer",
        "skill": "photography",
        "pillar": "artisan",
        "description": "Capture the world and build a portfolio of memories.",
        "projects": [
            {"key": "first_frame", "title": "Take your first photograph", "kind": "captures", "target": 1, "xp": 30, "credits": 20, "reputation": 1},
            {"key": "gallery_three", "title": "Build a three-photo gallery", "kind": "captures", "target": 3, "xp": 60, "credits": 40, "reputation": 2},
        ],
    },
    "interior_designer": {
        "title": "Interior designer",
        "skill": "architecture",
        "pillar": "architect",
        "description": "Shape rooms with furniture, function and flow.",
        "projects": [
            {"key": "first_piece", "title": "Place your first furniture piece", "kind": "furniture_placed", "target": 1, "xp": 30, "credits": 20, "reputation": 1},
            {"key": "styled_room", "title": "Place three furniture pieces", "kind": "furniture_placed", "target": 3, "xp": 60, "credits": 40, "reputation": 2},
        ],
    },
    "jewellery_designer": {
        "title": "Jewellery designer",
        "skill": "jewellery",
        "pillar": "jeweller",
        "description": "Design pieces in the VELARIS studio and keep a portfolio.",
        "projects": [
            {"key": "first_design", "title": "Save your first design", "kind": "jewellery_designs", "target": 1, "xp": 30, "credits": 20, "reputation": 1},
            {"key": "design_pair", "title": "Complete two designs", "kind": "jewellery_designs", "target": 2, "xp": 60, "credits": 40, "reputation": 2},
        ],
    },
    "community_host": {
        "title": "Community host",
        "skill": "community",
        "pillar": "companion",
        "description": "Bring residents together and keep the conversation warm.",
        "projects": [
            {"key": "two_chats", "title": "Talk with neighbours twice", "kind": "npc_conversations", "target": 2, "xp": 30, "credits": 20, "reputation": 1},
            {"key": "wall_posts", "title": "Post three times on a community wall", "kind": "community_posts", "target": 3, "xp": 60, "credits": 40, "reputation": 2},
        ],
    },
    "boutique_manager": {
        "title": "Boutique manager",
        "skill": "business",
        "pillar": "artisan",
        "description": "Learn the Galleria trade by shopping the collections.",
        "projects": [
            {"key": "first_purchase", "title": "Make your first Galleria purchase", "kind": "mall_purchases", "target": 1, "xp": 30, "credits": 20, "reputation": 1},
            {"key": "three_purchases", "title": "Complete three Galleria purchases", "kind": "mall_purchases", "target": 3, "xp": 60, "credits": 40, "reputation": 2},
        ],
    },
}

REQUIREMENT_LABELS: Dict[str, str] = {
    "saved_looks": "saved looks",
    "captures": "gallery captures",
    "furniture_placed": "furniture placed",
    "jewellery_designs": "jewellery designs saved",
    "npc_conversations": "conversations with neighbours",
    "mall_purchases": "Galleria purchases",
    "crafted_items": "items crafted",
    "pets_cared": "pet care actions",
    "reminders_completed": "completed reminders",
    "community_posts": "community posts",
}

_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


class CareerError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _user_lock(user_id: str) -> threading.RLock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(user_id, threading.RLock())


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _career(key: str) -> Dict[str, Any]:
    career = CAREERS.get((key or "").strip().lower())
    if career is None:
        raise CareerError(404, f"Unknown career: {key}")
    return career


def _template(career: Dict[str, Any], template_key: str) -> Dict[str, Any]:
    template = next((item for item in career["projects"] if item["key"] == template_key), None)
    if template is None:
        raise CareerError(404, f"Unknown project template: {template_key}")
    return template


def _json_list(value: Any) -> List[Any]:
    return list(value) if isinstance(value, list) else []


def _json_dict(value: Any) -> Dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def count_requirement(db: Session, user_id: str, kind: str) -> int:
    """Count a real activity from the system that owns it, for one user only."""
    if kind == "saved_looks":
        return db.query(database.OutfitSaves).filter_by(user_id=user_id).count()
    if kind == "captures":
        return db.query(database.Captures).filter_by(user_id=user_id).count()
    if kind == "furniture_placed":
        legacy = db.query(database.FurnitureSaves).filter_by(user_id=user_id).count()
        # Priority 6: the game home build (Build drawer + creations imported
        # from the marketplace) is where furniture is actually placed now,
        # so count it too — the greater of the two studios' tallies.
        row = db.query(database.HomeBuildState).filter_by(user_id=user_id).first()
        game_home = len(row.furniture or []) if row else 0
        return max(legacy, game_home)
    if kind == "jewellery_designs":
        return db.query(database.DesignSaves).filter_by(user_id=user_id).count()
    if kind == "npc_conversations":
        return int(
            db.query(func.coalesce(func.sum(database.NpcStates.interaction_count), 0))
            .filter(database.NpcStates.user_id == user_id)
            .scalar() or 0
        )
    if kind == "mall_purchases":
        return db.query(database.MallOrders).filter_by(user_id=user_id).count()
    if kind == "crafted_items":
        return db.query(database.CraftingJob).filter_by(user_id=user_id, status="completed").count()
    if kind == "pets_cared":
        return db.query(database.PetEvents).filter(
            database.PetEvents.user_id == user_id, database.PetEvents.action != "adopt",
        ).count()
    if kind == "reminders_completed":
        return db.query(database.LunaReminders).filter(
            database.LunaReminders.user_id == user_id, database.LunaReminders.completed_at.isnot(None),
        ).count()
    if kind == "community_posts":
        return db.query(database.CommunityPosts).filter(
            database.CommunityPosts.user_id == user_id, database.CommunityPosts.deleted_at.is_(None),
        ).count()
    return 0


def _get_or_create_profile(db: Session, user_id: str, career_key: str) -> database.CareerProfiles:
    row = db.query(database.CareerProfiles).filter_by(user_id=user_id, career_key=career_key).first()
    if row is None:
        row = database.CareerProfiles(user_id=user_id, career_key=career_key)
        db.add(row)
        db.flush()
    return row


def _progress_for(db: Session, user_id: str, project: database.CareerProjects) -> Dict[str, Any]:
    baseline = _json_dict(project.baseline)
    progress: Dict[str, Dict[str, Any]] = {}
    complete = True
    for requirement in _json_list(project.requirements):
        if not isinstance(requirement, dict):
            continue
        kind = str(requirement.get("kind") or "")
        target = max(1, int(requirement.get("target") or 1))
        base = int(baseline.get(kind, 0))
        done = max(0, min(target, count_requirement(db, user_id, kind) - base))
        progress[kind] = {"current": done, "target": target, "met": done >= target}
        complete = complete and done >= target
    return {"requirements": progress, "complete": complete}


def _serialize_project(db: Session, user_id: str, project: database.CareerProjects) -> Dict[str, Any]:
    computed = _progress_for(db, user_id, project) if project.status == "active" else {
        "requirements": {
            str(item.get("kind")): {"current": int(_json_dict(project.progress).get(str(item.get("kind")), 0)), "target": int(item.get("target") or 1), "met": True}
            for item in _json_list(project.requirements) if isinstance(item, dict)
        },
        "complete": project.status == "claimed",
    }
    return {
        "project_id": project.project_id,
        "career_key": project.career_key,
        "template_key": project.template_key,
        "title": project.title,
        "status": project.status,
        "requirements": [
            {"kind": item.get("kind"), "target": item.get("target"), "label": REQUIREMENT_LABELS.get(str(item.get("kind")), str(item.get("kind")))}
            for item in _json_list(project.requirements) if isinstance(item, dict)
        ],
        "progress": computed["requirements"],
        "complete": computed["complete"],
        "reward_xp": project.reward_xp,
        "reward_credits": project.reward_credits,
        "reward_reputation": project.reward_reputation,
        "created_at": project.created_at.isoformat() if project.created_at else None,
        "claimed_at": project.claimed_at.isoformat() if project.claimed_at else None,
    }


def _profile_payload(career_key: str, row: Optional[database.CareerProfiles]) -> Dict[str, Any]:
    career = CAREERS[career_key]
    xp = int(row.xp or 0) if row else 0
    return {
        "career_key": career_key,
        "title": career["title"],
        "skill": career["skill"],
        "pillar": career["pillar"],
        "description": career["description"],
        "xp": xp,
        "level": progression_service.level_for_xp(xp),
        "reputation": int(row.reputation or 0) if row else 0,
        "credits_earned": int(row.credits_earned or 0) if row else 0,
        "projects_completed": int(row.projects_completed or 0) if row else 0,
        "templates": [
            {
                "key": template["key"], "title": template["title"], "kind": template["kind"],
                "label": REQUIREMENT_LABELS.get(template["kind"], template["kind"]), "target": template["target"],
                "reward_xp": template["xp"], "reward_credits": template["credits"], "reward_reputation": template["reputation"],
            }
            for template in career["projects"]
        ],
    }


def _skills_payload(profiles: List[database.CareerProfiles]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for skill, label in SKILLS.items():
        xp = sum(int(row.xp or 0) for row in profiles if row.career_key in CAREERS and CAREERS[row.career_key]["skill"] == skill)
        careers = [key for key, career in CAREERS.items() if career["skill"] == skill]
        out.append({"skill": skill, "label": label, "xp": xp, "level": progression_service.level_for_xp(xp), "careers": careers})
    return out


def payload(db: Session, user_id: str) -> Dict[str, Any]:
    profiles = db.query(database.CareerProfiles).filter_by(user_id=user_id).all()
    by_career = {row.career_key: row for row in profiles}
    projects = (
        db.query(database.CareerProjects)
        .filter_by(user_id=user_id, status="active")
        .order_by(database.CareerProjects.id.desc())
        .all()
    )
    return {
        "careers": [_profile_payload(key, by_career.get(key)) for key in CAREERS],
        "skills": _skills_payload(profiles),
        "projects": [_serialize_project(db, user_id, project) for project in projects],
        "max_active_projects": MAX_ACTIVE_PROJECTS,
    }


def start_project(db: Session, user_id: str, career_key: str, template_key: str) -> Dict[str, Any]:
    career = _career(career_key)
    template = _template(career, template_key)
    with _user_lock(user_id):
        active = db.query(database.CareerProjects).filter_by(user_id=user_id, status="active").count()
        if active >= MAX_ACTIVE_PROJECTS:
            raise CareerError(409, f"You can have at most {MAX_ACTIVE_PROJECTS} active career projects")
        duplicate = db.query(database.CareerProjects).filter_by(
            user_id=user_id, template_key=template_key, status="active",
        ).first()
        if duplicate is not None:
            raise CareerError(409, "That project is already active")
        baseline = {template["kind"]: count_requirement(db, user_id, template["kind"])}
        project = database.CareerProjects(
            user_id=user_id,
            project_id=f"proj_{uuid.uuid4().hex[:16]}",
            career_key=career_key,
            template_key=template_key,
            title=template["title"],
            status="active",
            requirements=[{"kind": template["kind"], "target": template["target"]}],
            baseline=baseline,
            progress={},
            reward_xp=template["xp"],
            reward_credits=template["credits"],
            reward_reputation=template["reputation"],
        )
        db.add(project)
        db.add(database.CareerEvents(user_id=user_id, career_key=career_key, kind="project_started", detail={"project_id": project.project_id, "template": template_key}))
        db.commit()
        db.refresh(project)
        return _serialize_project(db, user_id, project)


def abandon_project(db: Session, user_id: str, project_id: str) -> Dict[str, Any]:
    with _user_lock(user_id):
        project = db.query(database.CareerProjects).filter_by(user_id=user_id, project_id=project_id).first()
        if project is None:
            raise CareerError(404, "Project not found")
        if project.status != "active":
            raise CareerError(409, "Only an active project can be abandoned")
        project.status = "abandoned"
        db.add(database.CareerEvents(user_id=user_id, career_key=project.career_key, kind="project_abandoned", detail={"project_id": project_id}))
        db.commit()
        return {"success": True, "project_id": project_id}


def claim_project(db: Session, user_id: str, project_id: str) -> Dict[str, Any]:
    with _user_lock(user_id):
        project = db.query(database.CareerProjects).filter_by(user_id=user_id, project_id=project_id).first()
        if project is None:
            raise CareerError(404, "Project not found")
        if project.status == "claimed":
            profile = db.query(database.CareerProfiles).filter_by(user_id=user_id, career_key=project.career_key).first()
            return {
                "success": True, "replayed": True,
                "project": _serialize_project(db, user_id, project),
                "career": _profile_payload(project.career_key, profile),
            }
        if project.status != "active":
            raise CareerError(409, "This project is no longer active")

        computed = _progress_for(db, user_id, project)
        if not computed["complete"]:
            raise CareerError(409, "The project requirements are not met yet")
        project.progress = {kind: entry["current"] for kind, entry in computed["requirements"].items()}

        career = _career(project.career_key)
        if project.reward_credits > 0:
            try:
                mall.apply_credit_delta(
                    db, user_id,
                    amount=int(project.reward_credits),
                    kind="career_reward",
                    description=f"Career reward: {project.title}"[:255],
                    idempotency_key=f"career-credits:{user_id}:{project_id}",
                    details={"career": project.career_key, "project_id": project_id},
                )
            except mall.MallError as exc:
                db.rollback()
                raise CareerError(409, f"Reward could not be paid yet: {exc.detail}") from exc

        progression_service.award_xp(
            db, user_id, career["pillar"], int(project.reward_xp),
            source_kind="career_project",
            detail={"career": project.career_key, "project_id": project_id},
            dedupe_key=f"career-xp:{user_id}:{project_id}",
        )

        profile = _get_or_create_profile(db, user_id, project.career_key)
        profile.xp = int(profile.xp or 0) + int(project.reward_xp)
        profile.level = progression_service.level_for_xp(profile.xp)
        profile.reputation = int(profile.reputation or 0) + int(project.reward_reputation)
        profile.credits_earned = int(profile.credits_earned or 0) + int(project.reward_credits)
        profile.projects_completed = int(profile.projects_completed or 0) + 1

        project.status = "claimed"
        project.completed_at = _now()
        project.claimed_at = _now()
        db.add(database.CareerEvents(user_id=user_id, career_key=project.career_key, kind="project_claimed", detail={"project_id": project_id, "xp": project.reward_xp, "credits": project.reward_credits}))
        db.commit()
        db.refresh(project)
        db.refresh(profile)
        return {
            "success": True, "replayed": False,
            "project": _serialize_project(db, user_id, project),
            "career": _profile_payload(project.career_key, profile),
        }


def history(db: Session, user_id: str, limit: int = 30) -> Dict[str, Any]:
    rows = db.query(database.CareerEvents).filter_by(user_id=user_id).order_by(database.CareerEvents.id.desc()).limit(max(1, min(limit, 100))).all()
    return {
        "events": [
            {
                "career_key": row.career_key,
                "kind": row.kind,
                "detail": row.detail or {},
                "at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in rows
        ],
    }
