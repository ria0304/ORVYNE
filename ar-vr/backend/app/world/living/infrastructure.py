"""Evolving city infrastructure: player-funded public buildings, community
projects, community voting and player action impact recording."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from ... import database, mall
from . import core

logger = logging.getLogger(__name__)

VOTE_WEIGHTS: Dict[str, int] = {
    "newcomer": 1,
    "neighbour": 2,
    "connector": 3,
    "patron": 5,
    "luminary": 8,
    "icon": 12,
}

CONSTRUCTION_MATERIALS = ("timber", "steel", "concrete", "glass", "brick", "insulation", "electrical", "plumbing")


def _voter_weight(db: Session, user_id: str) -> float:
    from ... import reputation

    try:
        payload = reputation.reputation_for(db, user_id)
        tier = (payload or {}).get("tier") or {}
        return float(VOTE_WEIGHTS.get(str(tier.get("key", "newcomer")), 1))
    except Exception:  # noqa: BLE001 - reputation lookup is best-effort
        return 1.0


def construct_public_building(
    db: Session,
    user_id: str,
    *,
    building_id: str,
    destination_id: str,
    cost: int = 100,
    description: Optional[str] = None,
) -> Dict[str, Any]:
    """Fund a public building: pay, record history, contribution and impact."""
    if db.query(database.BuildingHistory).filter_by(building_id=building_id).first() is not None:
        return {"building_id": building_id, "destination_id": destination_id, "cost": int(cost), "replayed": True}
    wallet = mall.get_wallet(db, user_id)
    if int(wallet.get("credits", 0)) < int(cost):
        raise LookupError("insufficient credits for public building")
    mall.apply_credit_delta(
        db, user_id, amount=-int(cost), kind="public_building",
        description=f"Public building {building_id} at {destination_id}",
        idempotency_key=f"public-building:{building_id}",
    )
    state = {
        "building_id": building_id,
        "destination_id": destination_id,
        "status": "built",
        "constructed_by": user_id,
    }
    core.record_building_history(db, building_id, user_id, "construct", state, description=description)
    core.record_player_contribution(
        db, user_id=user_id, contribution_type="object", contribution_id=building_id,
        target_location=destination_id, description=description,
    )
    core.record_player_impact(
        db, user_id=user_id, action_type="object_place", target_id=building_id,
        target_type="object", effect_on="destination",
        effect_description=f"placed public building {building_id} at {destination_id}",
    )
    core.record_timeline(
        db,
        event_id=f"timeline:{building_id}",
        event_type="construction",
        title=f"Public building built: {building_id}",
        day_index=0,
        destination_id=destination_id,
        actor_user_id=user_id,
        metadata={"source": "public_building", "building_id": building_id},
    )
    core.create_world_notification(
        db,
        title=f"Public building built: {building_id}",
        body=f"{building_id} was built at {destination_id}.",
        kind="construction",
        related_entity_type="object",
        related_entity_id=building_id,
    )
    milestone_id = f"milestone:destination-first-building:{destination_id}"
    if db.query(database.WorldMilestone).filter_by(milestone_id=milestone_id).first() is None:
        core.record_milestone(
            db,
            milestone_id=milestone_id,
            title=f"First public building at {destination_id}",
            category="construction",
            achieved_by=user_id,
            celebration_text=f"{building_id} is the first public building at {destination_id}.",
        )
    row = db.query(database.WorldStates).filter_by(user_id=user_id).first()
    if row is not None:
        row.total_player_contributions = int(row.total_player_contributions or 0) + 1
    from .. import city_development

    city_development.register_public_building(
        db,
        building_id=building_id,
        destination_id=destination_id,
        owner_user_id=user_id,
        description=description,
    )
    db.flush()
    return {"building_id": building_id, "destination_id": destination_id, "cost": int(cost), "replayed": False}


def create_community_project(
    db: Session,
    user_id: str,
    *,
    project_id: str,
    project_name: str,
    objective: Optional[str] = None,
    target_amount: int,
) -> database.CommunityProjectHistory:
    row = database.CommunityProjectHistory(
        project_id=project_id,
        project_name=project_name,
        objective=objective,
        target_amount=int(target_amount),
        current_amount=0,
        status="active",
    )
    db.add(row)
    db.flush()
    return row


def contribute_to_project(
    db: Session,
    user_id: str,
    *,
    project_id: str,
    amount: int,
) -> Dict[str, Any]:
    row = db.query(database.CommunityProjectHistory).filter_by(project_id=project_id).first()
    if row is None:
        raise LookupError(f"unknown community project: {project_id}")
    if amount <= 0:
        raise ValueError("amount must be positive")
    row.current_amount = int(row.current_amount or 0) + int(amount)
    core.record_player_contribution(
        db, user_id=user_id, contribution_type="project", contribution_id=project_id,
        description=f"Contributes {amount} to project {project_id}",
    )
    core.record_timeline(
        db,
        event_id=f"timeline:{project_id}",
        event_type="player",
        title=f"Project contribution: {row.project_name}",
        day_index=0,
        actor_user_id=user_id,
        metadata={"source": "community_project", "project_id": project_id},
    )
    db.flush()
    return {"project_id": project_id, "total": int(row.current_amount or 0), "target": int(row.target_amount)}


def cast_community_vote(
    db: Session,
    user_id: str,
    *,
    proposal_id: str,
    vote: str,
) -> Dict[str, Any]:
    """Cast a weighted vote on a governance proposal (idempotent)."""
    proposal = db.query(database.CommunityProposals).filter_by(proposal_id=proposal_id).first()
    if proposal is None:
        raise LookupError(f"unknown proposal: {proposal_id}")
    if str(proposal.status) != "open":
        raise LookupError("proposal is not open for voting")
    vote = str(vote).lower()
    if vote not in ("yes", "no", "abstain"):
        raise ValueError("vote must be yes, no or abstain")
    existing = (
        db.query(database.CommunityVote)
        .filter_by(proposal_id=proposal_id, user_id=user_id)
        .first()
    )
    if existing is not None:
        return {"voted": True, "replayed": True, "weight": float(existing.weight)}
    weight = _voter_weight(db, user_id)
    db.add(database.CommunityVote(proposal_id=proposal_id, user_id=user_id, vote=vote, weight=weight))
    if vote == "yes":
        proposal.yes_votes = int(proposal.yes_votes or 0) + 1
    elif vote == "no":
        proposal.no_votes = int(proposal.no_votes or 0) + 1
    db.flush()
    return {"voted": True, "replayed": False, "weight": weight}


def tally_proposal(db: Session, proposal_id: str) -> Dict[str, Any]:
    """Close a proposal using the weighted community votes."""
    proposal = db.query(database.CommunityProposals).filter_by(proposal_id=proposal_id).first()
    if proposal is None:
        raise LookupError(f"unknown proposal: {proposal_id}")
    yes = sum(float(v.weight or 0) for v in db.query(database.CommunityVote).filter_by(proposal_id=proposal_id, vote="yes"))
    no = sum(float(v.weight or 0) for v in db.query(database.CommunityVote).filter_by(proposal_id=proposal_id, vote="no"))
    proposal.status = "passed" if yes > no else "rejected"
    proposal.closed_at = datetime.now()
    db.flush()
    return {"proposal_id": proposal_id, "yes": round(yes, 2), "no": round(no, 2), "status": proposal.status}


def record_player_action(
    db: Session,
    user_id: str,
    action_type: str,
    target_id: str,
    target_type: str,
    effect_on: Optional[str] = None,
    effect_description: Optional[str] = None,
) -> database.PlayerImpactLog:
    return core.record_player_impact(
        db, user_id=user_id, action_type=action_type, target_id=target_id,
        target_type=target_type, effect_on=effect_on,
        effect_description=effect_description,
    )



def record_construction_materials(
    db: Session,
    *,
    building_id: str,
    materials: Dict[str, int],
    user_id: str,
) -> Dict[str, Any]:
    """Record construction material consumption for a building project."""
    total_material_value = 0
    for material, quantity in materials.items():
        if material not in CONSTRUCTION_MATERIALS:
            raise LookupError(f"unknown construction material: {material}")
        # Track material usage in world state
        core.record_player_impact(
            db, user_id=user_id, action_type="construction_material", target_id=building_id,
            target_type="building", effect_on="infrastructure",
            effect_description=f"used {quantity}x {material} for {building_id}",
        )
        # Material value scales with quantity
        material_values = {"timber": 50, "steel": 150, "concrete": 100, "glass": 80, "brick": 60,
                          "insulation": 70, "electrical": 120, "plumbing": 110}
        total_material_value += int(material_values.get(material, 50)) * int(quantity or 0)
    core.record_timeline(
        db,
        event_id=f"timeline:{building_id}:materials",
        event_type="construction",
        title=f"Construction materials used for {building_id}",
        day_index=0,
        actor_user_id=user_id,
        metadata={"source": "construction", "building_id": building_id, "materials": materials},
    )
    db.flush()
    return {"total_material_value": total_material_value, "materials_used": materials}


def estimate_construction_cost(building_type: str, level: int = 1, materials: Optional[Dict[str, int]] = None) -> int:
    """Estimate construction cost based on building type, level, and materials used."""
    base_costs = {
        "residential": 100, "commercial": 150, "civic": 200, "cultural": 180,
        "recreational": 120, "mixed": 170,
    }
    base = base_costs.get(building_type, 100)
    level_multiplier = 1.0 + (level - 1) * 0.3
    if materials:
        material_bonus = sum(materials.get(m, 0) * 10 for m in CONSTRUCTION_MATERIALS)
        base += material_bonus
    return int(base * level_multiplier)

__all__ = [
    "cast_community_vote",
    "construct_public_building",
    "contribute_to_project",
    "create_community_project",
    "record_player_action",
    "tally_proposal",
    "record_construction_materials",
    "estimate_construction_cost",
]