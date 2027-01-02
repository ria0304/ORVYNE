"""Society layer: organizations, governance, and community reputation."""
from __future__ import annotations

import hashlib
import logging
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from .. import database
from .living import core

logger = logging.getLogger(__name__)

SOCIETY_LAYER_DAY_JOB = "world_society_layer_day"

ORG_KIND_COUNCIL = "council"
ORG_KIND_EDUCATION = "education"
ORG_KIND_HEALTHCARE = "healthcare"
ORG_KIND_CULTURAL = "cultural"
ORG_KIND_BUSINESS = "business"

ORG_KINDS = (ORG_KIND_COUNCIL, ORG_KIND_EDUCATION, ORG_KIND_HEALTHCARE, ORG_KIND_CULTURAL, ORG_KIND_BUSINESS)

INSTITUTION_BASE_TREASURY: Dict[str, float] = {
    ORG_KIND_COUNCIL: 100.0,
    ORG_KIND_EDUCATION: 50.0,
    ORG_KIND_HEALTHCARE: 80.0,
    ORG_KIND_CULTURAL: 30.0,
    ORG_KIND_BUSINESS: 200.0,
}

INSTITUTION_MEMBER_RATE: Dict[str, float] = {
    ORG_KIND_COUNCIL: 0.02,
    ORG_KIND_EDUCATION: 0.05,
    ORG_KIND_HEALTHCARE: 0.03,
    ORG_KIND_CULTURAL: 0.04,
    ORG_KIND_BUSINESS: 0.10,
}


def _id(prefix: str, *parts: Any) -> str:
    raw = "|".join(str(p) for p in parts)
    return f"{prefix}:{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:12]}"


def _org_payload(row: database.SocietyOrganization) -> Dict[str, Any]:
    return {
        "organization_id": row.organization_id,
        "name": row.name,
        "kind": row.kind,
        "district_id": row.district_id,
        "destination_id": row.destination_id,
        "leader_npc_id": row.leader_npc_id,
        "influence": round(float(row.influence or 0.0), 4),
        "treasury": round(float(row.treasury or 0.0), 2),
        "member_count": int(row.member_count or 0),
        "status": row.status,
        "metadata": dict(row.org_metadata or {}),
        "created_day": int(row.created_day or 0),
    }


def _proposal_payload(row: database.GovernanceProposal) -> Dict[str, Any]:
    return {
        "proposal_id": row.proposal_id,
        "organization_id": row.organization_id,
        "district_id": row.district_id,
        "title": row.title,
        "description": row.description or "",
        "status": row.status,
        "votes_for": int(row.votes_for or 0),
        "votes_against": int(row.votes_against or 0),
        "created_day": int(row.created_day or 0),
        "resolved_day": row.resolved_day,
        "metadata": dict(row.proposal_metadata or {}),
    }


def _institution_treasury_cap(org_kind: str) -> float:
    return INSTITUTION_BASE_TREASURY.get(org_kind, 50.0)


def _institution_member_rate(org_kind: str) -> float:
    return INSTITUTION_MEMBER_RATE.get(org_kind, 0.02)


def ensure_default_organizations(db: Session, *, day: int = 0) -> List[str]:
    from . import city_development
    city_development.ensure_city(db)
    created: List[str] = []
    for district in db.query(database.CityDistrict).order_by(database.CityDistrict.district_id.asc()).all():
        # Create council organization
        council_id = f"org:council:{district.district_id}"
        row = db.query(database.SocietyOrganization).filter_by(organization_id=council_id).first()
        if row is None:
            row = database.SocietyOrganization(
                organization_id=council_id,
                name=f"{district.name} Council",
                kind=ORG_KIND_COUNCIL,
                district_id=district.district_id,
                destination_id=district.destination_id,
                influence=0.3,
                treasury=INSTITUTION_BASE_TREASURY[ORG_KIND_COUNCIL],
                status="active",
                created_day=int(day),
                org_metadata={"auto_created": True},
            )
            db.add(row)
            db.flush()
            created.append(council_id)

        # Create institution organizations if not present
        for org_kind in (ORG_KIND_EDUCATION, ORG_KIND_HEALTHCARE, ORG_KIND_CULTURAL):
            org_id = f"org:institution:{org_kind}:{district.district_id}"
            existing = db.query(database.SocietyOrganization).filter_by(organization_id=org_id).first()
            if existing is None:
                org_name_map = {
                    ORG_KIND_EDUCATION: f"{district.name} University",
                    ORG_KIND_HEALTHCARE: f"{district.name} Clinic",
                    ORG_KIND_CULTURAL: f"{district.name} Arts Center",
                }
                row = database.SocietyOrganization(
                    organization_id=org_id,
                    name=org_name_map[org_kind],
                    kind=org_kind,
                    district_id=district.district_id,
                    destination_id=district.destination_id,
                    influence=0.1,
                    treasury=INSTITUTION_BASE_TREASURY[org_kind],
                    status="active",
                    created_day=int(day),
                    org_metadata={"auto_created": True},
                )
                db.add(row)
                db.flush()
                created.append(org_id)
    return created


def list_organizations(db: Session) -> List[Dict[str, Any]]:
    rows = db.query(database.SocietyOrganization).order_by(database.SocietyOrganization.organization_id.asc()).all()
    return [_org_payload(row) for row in rows]


def list_proposals(db: Session, status: Optional[str] = None) -> List[Dict[str, Any]]:
    q = db.query(database.GovernanceProposal)
    if status:
        q = q.filter_by(status=status)
    rows = q.order_by(database.GovernanceProposal.created_day.desc(), database.GovernanceProposal.id.desc()).all()
    return [_proposal_payload(row) for row in rows]


def _community_for_destination(destination_id: Optional[str]) -> str:
    if not destination_id:
        return "lane"
    text = str(destination_id).lower()
    for key in ("market", "studio", "cafe", "plaza", "garden", "lane"):
        if key in text:
            return key
    return "lane"


def adjust_community_reputation(
    db: Session,
    *,
    subject_type: str,
    subject_id: str,
    community: str,
    delta: float,
    day: int,
    reason: str,
) -> Dict[str, Any]:
    row = db.query(database.CommunityReputation).filter_by(
        subject_type=subject_type, subject_id=subject_id, community=community
    ).first()
    if row is None:
        row = database.CommunityReputation(
            subject_type=subject_type,
            subject_id=subject_id,
            community=community,
            score=0.5,
            history=[],
            updated_day=int(day),
        )
        db.add(row)
        db.flush()
    history = list(row.history or [])
    new_score = max(0.0, min(1.0, float(row.score or 0.5) + float(delta)))
    row.score = round(new_score, 4)
    history.append({"day": int(day), "delta": round(float(delta), 4), "reason": reason[:160], "score": row.score})
    row.history = history[-50:]
    row.updated_day = int(day)
    db.flush()
    return {"subject_type": subject_type, "subject_id": subject_id, "community": community, "score": row.score}


def advance_society_layer(db: Session, day: int) -> Dict[str, Any]:
    day = max(0, int(day))
    created = ensure_default_organizations(db, day=day)

    # Assign NPCs to local councils by family district and update member counts.
    members = (
        db.query(database.NpcFamilyMember, database.NpcFamily)
        .join(database.NpcFamily, database.NpcFamily.family_id == database.NpcFamilyMember.family_id)
        .filter(database.NpcFamilyMember.status == "active")
        .all()
    )
    by_org: Dict[str, List[str]] = {}
    for member, family in members:
        org_id = f"org:council:{family.district_id}"
        by_org.setdefault(org_id, []).append(str(member.npc_id))
        existing = db.query(database.SocietyOrganizationMember).filter_by(
            organization_id=org_id, npc_id=str(member.npc_id)
        ).first()
        if existing is None:
            db.add(database.SocietyOrganizationMember(
                organization_id=org_id, npc_id=str(member.npc_id), role="member", standing=0.5, joined_day=day,
            ))
    for org in db.query(database.SocietyOrganization).all():
        npc_ids = by_org.get(org.organization_id, [])
        org.member_count = len(npc_ids)
        if npc_ids and not org.leader_npc_id:
            org.leader_npc_id = sorted(npc_ids)[0]
        org.influence = round(min(1.0, 0.2 + len(npc_ids) * 0.01), 4)

    # Resource distribution from institutions to member NPCs.
    for org in db.query(database.SocietyOrganization).all():
        npc_ids = by_org.get(org.organization_id, [])
        rate = _institution_member_rate(org.kind)
        treasury_contribution = round(org.treasury * rate, 2)
        if treasury_contribution > 0 and len(npc_ids) > 0:
            per_member = treasury_contribution / len(npc_ids)
            for npc_id in npc_ids:
                member_row = db.query(database.SocietyOrganizationMember).filter_by(
                    organization_id=org.organization_id, npc_id=str(npc_id)
                ).first()
                if member_row is not None:
                    member_row.standing = round(min(1.0, member_row.standing + 0.01), 4)
                    member_fin = dict(getattr(member_row, "finances") or {})
                    member_fin["capital"] = int(member_fin.get("capital", 0)) + int(per_member)
                    member_row.finances = member_fin
        org.treasury = round(max(0.0, org.treasury - treasury_contribution), 2)

    # Collective governance proposals from city pressure and institutional priorities.
    proposals_created = []
    for district in db.query(database.CityDistrict).order_by(database.CityDistrict.district_id.asc()).all():
        housing_gap = max(0, int(district.population or 0) - int(district.residential_capacity or 0))
        jobs_gap = max(0, int(district.population or 0) - int(district.commercial_capacity or 0) * 2)
        if housing_gap < 5 and jobs_gap < 5:
            continue
        kind = "housing" if housing_gap >= jobs_gap else "jobs"
        proposal_id = _id("proposal", district.district_id, day, kind)
        if db.query(database.GovernanceProposal).filter_by(proposal_id=proposal_id).first() is not None:
            continue
        title = f"Expand {'housing' if kind=='housing' else 'jobs'} in {district.name}"
        row = database.GovernanceProposal(
            proposal_id=proposal_id,
            organization_id=f"org:council:{district.district_id}",
            district_id=district.district_id,
            title=title,
            description=f"Autonomous proposal to address {kind} pressure.",
            status="open",
            votes_for=1,
            votes_against=0,
            created_day=day,
            proposal_metadata={"kind": kind, "housing_gap": housing_gap, "jobs_gap": jobs_gap},
        )
        db.add(row)
        proposals_created.append(proposal_id)
        # Consequence: governance pressure creates/queues a city development project.
        try:
            from . import city_development
            existing_project = db.query(database.CityDevelopmentProject).filter_by(
                district_id=district.district_id, project_type="housing" if kind == "housing" else "service", status="active"
            ).first()
            if existing_project is None:
                city_development._start_project(
                    db,
                    district=district,
                    project_type="housing" if kind == "housing" else "service",
                    day=day,
                    score=1.0,
                    auto_generated=True,
                    project_id=f"city-project:{proposal_id}",
                    name=("Housing expansion" if kind == "housing" else "Civic jobs expansion") + f" ({district.name})",
                    description=f"Spawned by governance proposal {proposal_id}.",
                    metadata={"source": "governance", "proposal_id": proposal_id},
                )
        except Exception as e:  # noqa: BLE001 - one bad proposal must not stop governance
            logger.warning(f"Failed governance operation: {e}")
        core.record_timeline(
            db,
            event_id=f"gov:{proposal_id}",
            event_type="governance",
            title=title,
            description=row.description,
            day_index=day,
            destination_id=district.destination_id,
            metadata={"proposal_id": proposal_id, "district_id": district.district_id, "kind": kind},
        )

    # Institutional proposals: education, healthcare, cultural investments.
    institution_kinds = [ORG_KIND_EDUCATION, ORG_KIND_HEALTHCARE, ORG_KIND_CULTURAL]
    for inst_kind in institution_kinds:
        for district in db.query(database.CityDistrict).order_by(database.CityDistrict.district_id.asc()).all():
            inst_org_id = f"org:institution:{inst_kind}:{district.district_id}"
            inst_org = db.query(database.SocietyOrganization).filter_by(organization_id=inst_org_id).first()
            if inst_org is None:
                continue
            # Proposals based on institutional pressure (student population, patient gaps, cultural demand)
            proposal_id = _id("institution-proposal", inst_org_id, day, inst_kind)
            if db.query(database.GovernanceProposal).filter_by(proposal_id=proposal_id).first() is not None:
                continue
            if inst_kind == ORG_KIND_EDUCATION:
                gap = max(0, int(district.population or 0) - 30)  # arbitrary student capacity
            elif inst_kind == ORG_KIND_HEALTHCARE:
                gap = max(0, int(district.population or 0) - 20)  # arbitrary patient capacity
            else:
                gap = max(0, int(district.population or 0) - 10)  # arbitrary cultural capacity
            if gap < 3:
                continue
            kind = "education" if inst_kind == ORG_KIND_EDUCATION else ("healthcare" if inst_kind == ORG_KIND_HEALTHCARE else "cultural")
            title = f"Expand {kind} in {district.name}"
            row = database.GovernanceProposal(
                proposal_id=proposal_id,
                organization_id=inst_org_id,
                district_id=district.district_id,
                title=title,
                description=f"Autonomous proposal to address {kind} pressure.",
                status="open",
                votes_for=1,
                votes_against=0,
                created_day=day,
                proposal_metadata={"kind": kind, "gap": gap},
            )
            db.add(row)
            proposals_created.append(proposal_id)
            # Consequence: institutional funding allocated if proposal passes.
            try:
                inst_org.treasury = round(inst_org.treasury - max(5.0, gap * 2.0), 2)
                db.flush()
            except Exception as e:
                logger.warning(f"Institutional treasury update failed: {e}")

    # Resolve old proposals deterministically with quorum checking.
    resolved = []
    for row in db.query(database.GovernanceProposal).filter_by(status="open").all():
        if day - int(row.created_day or 0) < 3:
            continue
        total_votes = int(row.votes_for or 0) + int(row.votes_against or 0)
        quorum_met = total_votes >= 3
        majority = int(row.votes_for or 0) >= int(row.votes_against or 0)
        if not quorum_met:
            row.status = "pending"
        elif majority:
            row.status = "accepted"
        else:
            row.status = "rejected"
        row.resolved_day = day
        resolved.append(row.proposal_id)

    db.flush()
    return {
        "day": day,
        "organizations_created": created,
        "organization_count": db.query(database.SocietyOrganization).count(),
        "proposal_count": db.query(database.GovernanceProposal).count(),
        "proposals_created": proposals_created,
        "proposals_resolved": resolved,
    }


def society_layer_overview(db: Session) -> Dict[str, Any]:
    ensure_default_organizations(db, day=0)
    return {
        "organizations": list_organizations(db),
        "proposals": list_proposals(db)[:50],
        "reputation_count": db.query(database.CommunityReputation).count(),
    }


__all__ = [
    "SOCIETY_LAYER_DAY_JOB",
    "adjust_community_reputation",
    "advance_society_layer",
    "ensure_default_organizations",
    "list_organizations",
    "list_proposals",
    "society_layer_overview",
]
