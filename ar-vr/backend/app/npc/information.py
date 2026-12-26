"""NPC 2.0 knowledge verification, misinformation and information requests.

Split out of npc_conversation to keep modules focused; knowledge stays
per-NPC and every claim keeps its source.
"""
from __future__ import annotations

from typing import Any, Dict, List, Sequence

from . import conversation as npc_conversation
from . import life as npc_life


def _words(text: Any) -> set:
    return {word for word in "".join(ch if ch.isalnum() else " " for ch in str(text).lower()).split() if len(word) > 2}


def verify_knowledge(
    state: Any,
    memory_id: str,
    *,
    witnesses: Sequence[Any] = (),
    now: float,
) -> Dict[str, Any]:
    """Check a memory against this NPC's other memories and outside witnesses."""
    memories = [memory for memory in (state.memories or []) if isinstance(memory, dict)]
    target = next((memory for memory in memories if memory.get("id") == memory_id), None)
    if target is None:
        return {"verified": False, "reason": "unknown-memory"}
    claim = _words(target.get("content"))
    corroborating: List[str] = []
    contradicting: List[str] = []
    for memory in memories:
        if memory is target:
            continue
        overlap = claim & _words(memory.get("content"))
        if len(overlap) < 2:
            continue
        if memory.get("source") == "witnessed" and float(memory.get("valence", 0.0)) * float(target.get("valence", 0.0)) < 0:
            contradicting.append(str(memory.get("id")))
        else:
            corroborating.append(str(memory.get("id")))
    for witness in witnesses:
        if witness is None or str(witness.npc_id) == str(state.npc_id):
            continue
        for memory in witness.memories or []:
            if isinstance(memory, dict) and memory.get("source") == "witnessed" and len(claim & _words(memory.get("content"))) >= 2:
                corroborating.append(str(witness.npc_id))
    if target.get("source") == "witnessed":
        status = "first_hand"
    elif contradicting:
        status = "disputed"
    elif corroborating:
        status = "corroborated"
    else:
        status = "unverified"
    target["verification"] = {
        "status": status, "corroborating": len(corroborating),
        "contradicting": len(contradicting), "day": round(float(now), 4),
    }
    state.memories = memories
    return {
        "verified": status in ("first_hand", "corroborated"), "status": status,
        "corroborating": corroborating[:5], "contradicting": contradicting[:5],
    }


def plant_misinformation(
    state: Any,
    *,
    subject: str,
    claim: str,
    source: str = "unknown",
    now: float,
) -> Dict[str, Any]:
    """Give the NPC a plausible but unverified belief that can spread."""
    memory = npc_life.make_memory(
        kind="knowledge", content=str(claim), day=now, subject=str(subject),
        importance=0.45, source="rumour", shareable=True,
    )
    memory["misinformation"] = {"planted_by": str(source), "corrected": False}
    npc_life.remember(state, memory, now=now)
    return memory


def is_misinformation(memory: Dict[str, Any]) -> bool:
    record = memory.get("misinformation")
    return isinstance(record, dict) and not record.get("corrected", False)


def correct_misinformation(state: Any, memory_id: str, *, truth: str, now: float) -> Dict[str, Any]:
    """Replace a false belief with the truth and remember the correction."""
    memories = [memory for memory in (state.memories or []) if isinstance(memory, dict)]
    for memory in memories:
        if memory.get("id") != memory_id:
            continue
        record = dict(memory.get("misinformation") or {})
        record.update({"corrected": True, "truth": str(truth)[:200], "corrected_day": round(float(now), 4)})
        memory["misinformation"] = record
        memory["valence"] = round(-float(memory.get("valence", 0.0)) * 0.5, 4)
        state.memories = memories
        npc_life.trigger_emotion(state, "embarrassment", 0.1, reason="being corrected", now=now, remember=False)
        return {"corrected": True, "memory_id": memory_id, "truth": truth}
    return {"corrected": False, "reason": "unknown-memory"}


def request_information(asker: Any, responder: Any, subject: str, *, now: float) -> Dict[str, Any]:
    """Ask another NPC about a subject; answers are shared as hearsay only."""
    entries = npc_conversation.knows_about(responder, subject, now=now)
    if not entries:
        npc_life.apply_social_event(asker, str(responder.npc_id), "chat", now=now, note="asked a question")
        return {"answered": False, "reason": "does-not-know", "subject": subject}
    best = entries[0]
    trust = float(((responder.relationships or {}).get(str(asker.npc_id)) or {}).get("trust", 0.2))
    if not best["shareable"] and trust < 0.5:
        return {"answered": False, "reason": "withheld", "subject": subject}
    transmission = npc_conversation.transmit_rumour(responder, asker, best["memory_id"], now=now)
    if transmission.get("shared"):
        npc_life.apply_social_event(asker, str(responder.npc_id), "help", now=now, note="answered a question")
        npc_life.apply_social_event(responder, str(asker.npc_id), "help", now=now, note="shared information")
    return {
        "answered": bool(transmission.get("shared")), "subject": subject,
        "transmission": transmission,
    }


def community_knowledge(states: Sequence[Any], *, now: float) -> List[Dict[str, Any]]:
    """What the community knows in aggregate, without pooling private details."""
    subjects: Dict[str, Dict[str, Any]] = {}
    for state in states:
        for entry in npc_conversation.knowledge_entries(state, now=now):
            subject = entry["subject"]
            if not subject:
                continue
            bucket = subjects.setdefault(subject, {"knowers": set(), "credibility": []})
            bucket["knowers"].add(str(state.npc_id))
            bucket["credibility"].append(float(entry["credibility"]))
    summary = [
        {
            "subject": subject,
            "knowers": len(bucket["knowers"]),
            "average_credibility": round(sum(bucket["credibility"]) / len(bucket["credibility"]), 4),
        }
        for subject, bucket in subjects.items()
    ]
    summary.sort(key=lambda entry: (-int(entry["knowers"]), str(entry["subject"])))
    return summary


