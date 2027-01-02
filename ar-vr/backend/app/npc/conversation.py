"""NPC conversation and knowledge.

Conversations are composed from real persisted state: personality shapes the
style, emotions shape the tone, relationships shape what can be said, and
memories supply the content. Knowledge is per-NPC: an inhabitant can only
speak about what it witnessed, was told or heard as a rumour, and gossip moves
actual memories between neighbours (honouring sharing privacy) instead of
granting everyone omniscient knowledge.

Everything here is deterministic and LLM-free: the same state and inputs
produce the same exchange. These templates are also the fallback dialogue path
when no AI provider is configured or available.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional, Sequence

from . import life as npc_life

TOPICS: Sequence[str] = (
    "weather", "work", "friends", "hobbies", "plans", "memories", "local_news", "feelings",
)

TOPIC_KEYWORDS: Dict[str, Sequence[str]] = {
    "weather": ("weather", "rain", "sun", "storm", "wind", "cold", "warm"),
    "work": ("work", "shop", "shift", "job", "customer", "market", "studio", "office"),
    "friends": ("friend", "gathering", "party", "neighbour", "family"),
    "hobbies": ("music", "reading", "painting", "garden", "photography", "cooking", "dancing"),
    "plans": ("plan", "tomorrow", "goal", "ambition", "promise"),
    "memories": ("remember", "memory", "yesterday", "last time", "before"),
    "local_news": ("rumour", "heard", "news", "event", "festival", "market"),
    "feelings": ("feel", "mood", "tired", "happy", "sad", "worried", "angry"),
}

SOURCE_CREDIBILITY: Dict[str, float] = {
    "witnessed": 1.0, "told": 0.7, "rumour": 0.45, "inferred": 0.5,
}

CONVERSATION_COOLDOWN_DAYS = 10.0 / 1440.0  # ten game minutes

MAX_TURNS = 12


def _seed(*parts: Any) -> int:
    digest = hashlib.sha256("|".join(str(part) for part in parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def _choose(options: Sequence[str], seed: int) -> str:
    return options[seed % len(options)] if options else ""


def _time_bucket(hour: float) -> str:
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 17:
        return "afternoon"
    if 17 <= hour < 22:
        return "evening"
    return "night"


# ── Knowledge ────────────────────────────────────────────────────────────

def knowledge_entries(state: Any, *, now: float) -> List[Dict[str, Any]]:
    """Everything this NPC could speak about, with source and credibility."""
    entries: List[Dict[str, Any]] = []
    for memory in state.memories or []:
        if not isinstance(memory, dict):
            continue
        source = str(memory.get("source", "witnessed"))
        entries.append({
            "memory_id": str(memory.get("id")),
            "content": str(memory.get("content", "")),
            "subject": str(memory.get("subject", "")),
            "kind": str(memory.get("kind", "episodic")),
            "source": source,
            "credibility": round(SOURCE_CREDIBILITY.get(source, 0.5) * npc_life.memory_strength(memory, now), 4),
            "shareable": bool(memory.get("shareable")),
            "day": float(memory.get("day", 0.0)),
        })
    entries.sort(key=lambda entry: (-entry["credibility"], entry["memory_id"]))
    return entries


def knowledge_profile(state: Any, *, now: float) -> Dict[str, Any]:
    """Per-NPC knowledge summary; there is no world-wide shared knowledge."""
    entries = knowledge_entries(state, now=now)
    by_source: Dict[str, int] = {}
    subjects: Dict[str, int] = {}
    for entry in entries:
        by_source[entry["source"]] = by_source.get(entry["source"], 0) + 1
        if entry["subject"]:
            subjects[entry["subject"]] = subjects.get(entry["subject"], 0) + 1
    secrets = [entry for entry in entries if not entry["shareable"]]
    return {
        "npc_id": str(state.npc_id),
        "total": len(entries),
        "by_source": by_source,
        "subjects": subjects,
        "secrets_held": len(secrets),
        "most_trusted": entries[0]["content"] if entries else None,
    }


def knows_about(state: Any, subject: str, *, now: float) -> List[Dict[str, Any]]:
    """This NPC's knowledge about one subject (no leakage from other NPCs)."""
    wanted = subject.strip().lower()
    if not wanted:
        return []
    return [
        entry for entry in knowledge_entries(state, now=now)
        if wanted in entry["subject"].lower() or wanted in entry["content"].lower()
    ]


def can_reveal(memory: Dict[str, Any]) -> bool:
    """Privacy gate: only explicitly shareable memories may leave an NPC."""
    return bool(memory.get("shareable"))


def form_rumour(state: Any, *, now: float) -> Optional[Dict[str, Any]]:
    """Pick the most vivid shareable memory this NPC could pass on."""
    candidates = [
        memory for memory in state.memories or []
        if isinstance(memory, dict) and can_reveal(memory)
    ]
    if not candidates:
        return None
    candidates.sort(key=lambda memory: (-float(memory.get("importance", 0.0)), str(memory.get("id"))))
    chosen = candidates[0]
    return {
        "memory_id": str(chosen.get("id")),
        "subject": str(chosen.get("subject", "")),
        "claim": npc_life.describe_memory(chosen),
        "credibility": round(
            SOURCE_CREDIBILITY.get(str(chosen.get("source", "witnessed")), 0.5)
            * npc_life.memory_strength(chosen, now), 4,
        ),
    }


def transmit_rumour(speaker: Any, listener: Any, memory_id: Optional[str], *, now: float) -> Dict[str, Any]:
    """Move one rumour from speaker to listener, honouring privacy.

    The listener receives a ``rumour`` memory (``experienced=False``) and can
    repeat it later, with each hop adding distortion from ``share_memory``.
    """
    if memory_id is None:
        rumour = form_rumour(speaker, now=now)
        memory_id = rumour["memory_id"] if rumour else None
    if memory_id is None:
        return {"shared": False, "reason": "nothing-shareable"}
    shared = npc_life.share_memory(speaker, listener, memory_id, now=now, as_rumour=True)
    if shared is None:
        return {"shared": False, "reason": "private"}
    return {
        "shared": True,
        "claim": npc_life.describe_memory(shared),
        "source": shared.get("source"),
        "origin": shared.get("origin_npc_id"),
        "memory_id": shared.get("id"),
    }


# ── Topic selection ─────────────────────────────────────────────────────

def choose_topic(
    speaker: Any,
    listener: Any,
    *,
    now: float,
    context: str = "",
) -> str:
    """Score topics from interests, relationship, memories and emotion."""
    p = speaker.personality or {}
    identity = speaker.identity or {}
    interests = " ".join(str(item) for item in identity.get("interests") or []).lower()
    relationship = (speaker.relationships or {}).get(str(listener.npc_id)) or {}
    kind = str(relationship.get("kind", "stranger"))
    emotions = speaker.emotions or {}
    interactions = int(relationship.get("interactions", 0))
    scores: Dict[str, float] = {}
    for topic in TOPICS:
        keywords = TOPIC_KEYWORDS[topic]
        score = 0.05
        if any(word in interests for word in keywords):
            score += 0.40
        hits = len(npc_life.recall(speaker, f"{context} {' '.join(keywords)}", now=now, limit=3))
        score += 0.12 * hits
        if topic == "weather":
            score += 0.15
        if topic == "friends" and kind in ("friend", "close_friend"):
            score += 0.35
        if topic == "work" and kind in ("rival", "enemy"):
            score += 0.25
        if topic == "feelings" and float(emotions.get("sadness", 0.0)) > 0.3:
            score += 0.35
        if topic == "hobbies" and float(emotions.get("happiness", 0.0)) > 0.4:
            score += 0.20
        if topic == "memories" and interactions >= 4:
            score += 0.25
        if topic == "local_news":
            score += 0.10 + 0.15 * float(p.get("curiosity", 0.5))
        # Rotate deterministically so the same pair does not repeat one topic.
        if interactions % len(TOPICS) == TOPICS.index(topic):
            score += 0.20
        scores[topic] = round(score, 4)
    return max(TOPICS, key=lambda topic: (scores[topic], -TOPICS.index(topic)))


# ── Conversation composition ────────────────────────────────────────────

GREETINGS: Dict[str, Sequence[str]] = {
    "friendly": ["There you are, {other}.", "Ah, {other} — good timing.", "Just the face I hoped to see."],
    "small_talk": ["Oh, hello {other}.", "Morning, {other}.", "{other}, isn't it?"],
    "argument": ["{other}. We need to talk.", "You. I've been thinking about what happened."],
    "apology": ["{other}, wait — can I say something?", "I've been meaning to find you, {other}."],
    "negotiation": ["{other}, do you have a minute?", "About that thing, {other}..."],
}

TOPIC_LINES: Dict[str, Sequence[str]] = {
    "weather": ["This weather has been {weather} all day.", "Did you see the sky earlier?"],
    "work": ["Work has been {busy}.", "How is the shop treating you?"],
    "friends": ["Have you seen the others around lately?", "The neighbours have been lively."],
    "hobbies": ["I've been meaning to get back to my {hobby}.", "What are you making these days?"],
    "plans": ["I have a plan for tomorrow, if it holds together.", "What's next for you?"],
    "memories": ["I still think about last time.", "Do you remember when this place was quieter?"],
    "local_news": ["Have you heard the latest?", "Something's been going around."],
    "feelings": ["Honestly? I've been feeling a bit off.", "How are you, really?"],
}

RESPONSES: Dict[str, Sequence[str]] = {
    "engaged": ["That's fair.", "Hmm, I hadn't thought of it that way.", "Go on?"],
    "warm": ["I'm glad you said that.", "You always know what to say.", "That's kind of you."],
    "guarded": ["If you say so.", "I suppose.", "We'll see."],
    "confused": ["Wait, what do you mean exactly?", "Sorry, you lost me a little."],
    "hostile": ["That's not how I remember it.", "Careful.", "I don't buy that."],
}

FAREWELLS: Sequence[str] = [
    "Anyway — I should get going.",
    "Let's talk again soon.",
    "I'll keep an eye out for you.",
    "Right, back to it.",
]


def _style(state: Any) -> Dict[str, float]:
    comm = (state.identity or {}).get("communication_style") or {}
    return {
        "directness": float(comm.get("directness", 0.5)),
        "warmth": float(comm.get("warmth", 0.5)),
        "verbosity": float(comm.get("verbosity", 0.5)),
        "humour": float(comm.get("humour", 0.5)),
    }


def _conversation_kind(speaker: Any, listener: Any) -> str:
    relationship = (speaker.relationships or {}).get(str(listener.npc_id)) or {}
    kind = str(relationship.get("kind", "stranger"))
    emotions = speaker.emotions or {}
    anger = float(emotions.get("anger", 0.0))
    regret = float(emotions.get("disappointment", 0.0))
    if kind == "enemy":
        return "argument"
    if kind == "rival":
        return "argument" if anger > npc_life.emotional_threshold(speaker, "anger") else "negotiation"
    if regret > 0.4 and kind in ("friend", "close_friend"):
        return "apology"
    if kind in ("friend", "close_friend"):
        return "friendly"
    if kind == "acquaintance":
        return "negotiation" if float(relationship.get("respect", 0.0)) > 0.6 else "small_talk"
    return "small_talk"


def _recent_conversation(state: Any, other_id: str, now: float) -> bool:
    for memory in reversed(state.memories or []):
        if not isinstance(memory, dict):
            continue
        if memory.get("kind") == "social" and memory.get("subject") == other_id:
            return now - float(memory.get("day", now)) < CONVERSATION_COOLDOWN_DAYS
    return False


def _listener_response(
    speaker: Any,
    listener: Any,
    *,
    topic: str,
    kind: str,
    now: float,
    seed: int,
) -> Dict[str, Any]:
    emotions = listener.emotions or {}
    relationship = (listener.relationships or {}).get(str(speaker.npc_id)) or {}
    hostile = kind == "argument" or str(relationship.get("kind")) in ("enemy", "rival")
    if hostile:
        bucket = "hostile"
    elif float(emotions.get("happiness", 0.0)) > 0.45 or str(relationship.get("kind")) in ("friend", "close_friend"):
        bucket = "warm"
    elif float(listener.personality.get("introversion", 0.5)) > 0.65:
        bucket = "guarded"
    else:
        bucket = "engaged"
    # Misunderstanding when the listener has no knowledge or interest matching the topic.
    keywords = TOPIC_KEYWORDS.get(topic, ())
    has_context = any(
        isinstance(memory, dict) and any(word in str(memory.get("content", "")).lower() for word in keywords)
        for memory in listener.memories or []
    ) or any(word in " ".join(listener.identity.get("interests") or []).lower() for word in keywords)
    if not has_context and kind != "argument" and float(listener.personality.get("honesty", 0.5)) > 0.5:
        bucket = "confused"
    text = _choose(RESPONSES[bucket], seed)
    return {"speaker": str(listener.npc_id), "kind": bucket, "text": text}


def _annotate_memory(state: Any, memory_id: Any, key: str, value: Any) -> None:
    memories = [memory for memory in (state.memories or []) if isinstance(memory, dict)]
    for memory in memories:
        if memory.get("id") == memory_id:
            memory[key] = value
    state.memories = memories


def converse(
    speaker: Any,
    listener: Any,
    *,
    now: float,
    weather: str = "clear",
    place: str = "plaza",
    max_turns: int = 6,
    allow_gossip: bool = True,
) -> Dict[str, Any]:
    """Run one bounded, fully state-driven conversation between two NPCs."""
    max_turns = max(2, min(MAX_TURNS, int(max_turns)))
    if _recent_conversation(speaker, str(listener.npc_id), now) or _recent_conversation(listener, str(speaker.npc_id), now):
        return {"started": False, "reason": "cooldown", "turns": []}

    from . import knowledge as npc_knowledge
    kind = _conversation_kind(speaker, listener)
    topic = choose_topic(speaker, listener, now=now, context=place)
    seed = _seed(speaker.npc_id, listener.npc_id, int(now * 1440), topic)
    hour = npc_life.hour_of(now)
    style = _style(speaker)
    turns: List[Dict[str, Any]] = []

    greeting = _choose(GREETINGS.get(kind, GREETINGS["small_talk"]), seed)
    turns.append({
        "speaker": str(speaker.npc_id),
        "kind": "greeting",
        "text": f"{_time_bucket(hour).capitalize()} — {greeting.format(other=listener.name)}",
    })
    turns.append({**_listener_response(speaker, listener, topic=topic, kind=kind, now=now, seed=seed >> 3), "kind": "greeting_reply"})

    gossip: Optional[Dict[str, Any]] = None
    if allow_gossip and kind != "argument" and npc_life.extraversion(speaker.personality or {}) >= 0.0:
        if _seed("gossip", speaker.npc_id, listener.npc_id, int(now)) % 3 == 0:
            gossip = transmit_rumour(speaker, listener, None, now=now)

    topic_line = _choose(TOPIC_LINES.get(topic, TOPIC_LINES["weather"]), seed >> 5).format(
        weather=weather,
        busy="busy" if hour in range(9, 18) else "slow",
        hobby=_choose(list(speaker.identity.get("interests") or ["hobby"]), seed),
    )
    turns.append({"speaker": str(speaker.npc_id), "kind": "topic", "topic": topic, "text": topic_line})
    turns.append({**_listener_response(speaker, listener, topic=topic, kind=kind, now=now, seed=seed >> 7), "kind": "reply"})

    if gossip and gossip.get("shared"):
        turns.append({
            "speaker": str(speaker.npc_id), "kind": "gossip", "topic": "local_news",
            "text": gossip["claim"], "credibility": gossip["credibility"],
        })
        turns.append({
            "speaker": str(listener.npc_id), "kind": "gossip_reply",
            "text": _choose(["Really? Who told you that?", "I had heard something like that.", "Hm. I'll keep that to myself."], seed >> 9),
        })

    if len(turns) + 2 <= max_turns:
        events = npc_knowledge.recent_events(speaker, now=now, window_days=2.0, limit=1)
        if events and _seed("event-talk", speaker.npc_id, listener.npc_id, int(now * 1440)) % 2 == 0:
            turns.append({
                "speaker": str(speaker.npc_id), "kind": "event",
                "text": f"Have you heard? {events[0]['content']}",
            })
            turns.append({
                "speaker": str(listener.npc_id), "kind": "event_reply",
                "text": _choose(["I hadn't heard that.", "That's been on my mind too.", "Really? Tell me more."], seed >> 17),
            })

    if len(turns) + 2 <= max_turns and _seed("story", speaker.npc_id, listener.npc_id, int(now * 1440)) % 4 == 0:
        story = npc_knowledge.tell_story(speaker, listener, now=now)
        if story.get("told"):
            turns.append({"speaker": str(speaker.npc_id), "kind": "story", "text": story["text"]})
            turns.append({
                "speaker": str(listener.npc_id), "kind": "story_reply",
                "text": _choose(["Go on?", "That's quite a story.", "I didn't know that about you."], seed >> 19),
            })

    if len(turns) + 2 <= max_turns and _seed("joke", speaker.npc_id, listener.npc_id, int(now * 1440)) % 3 == 0:
        joke = npc_knowledge.tell_joke(speaker, listener, now=now)
        turns.append({"speaker": str(speaker.npc_id), "kind": "joke", "text": joke["joke"]})
        turns.append({"speaker": str(listener.npc_id), "kind": "joke_reply", "text": joke["reaction"]})

    if float(speaker.emotions.get("curiosity", 0.0)) > 0.5 and len(turns) + 2 <= max_turns:
        turns.append({
            "speaker": str(speaker.npc_id), "kind": "question", "topic": topic,
            "text": _choose(["What would you do in my place?", "And you? How have you been?"], seed >> 11),
        })
        turns.append({**_listener_response(speaker, listener, topic=topic, kind=kind, now=now, seed=seed >> 13), "kind": "answer"})

    if len(turns) + 1 <= max_turns:
        turns.append({"speaker": str(speaker.npc_id), "kind": "farewell", "text": _choose(FAREWELLS, seed >> 15)})
    turns = turns[:max_turns]

    event = {
        "friendly": "chat", "small_talk": "chat", "argument": "conflict",
        "apology": "apology", "negotiation": "work_together",
    }.get(kind, "chat")
    relationship = npc_life.apply_social_event(
        speaker, str(listener.npc_id), event, now=now,
        note=f"conversation about {topic}", other_personality=listener.personality or {},
    )
    npc_life.apply_social_event(
        listener, str(speaker.npc_id), event, now=now,
        note=f"conversation about {topic}", other_personality=speaker.personality or {},
    )

    for actor, other in ((speaker, listener), (listener, speaker)):
        recorded = npc_life.remember_event(
            actor, kind="social", content=f"Talked with {other.name} about {topic}.",
            day=now, subject=str(other.npc_id), participants=[str(other.npc_id)],
            importance=0.45, valence=0.3 if kind != "argument" else -0.3, shareable=True,
        )
        _annotate_memory(actor, recorded.get("memory_id"), "conversation", {
            "with": str(other.npc_id), "topic": topic, "kind": kind, "turns": len(turns),
        })
    if kind == "argument":
        npc_life.trigger_emotion(speaker, "anger", 0.25, reason=f"arguing with {listener.name}", now=now)
        npc_life.trigger_emotion(listener, "frustration", 0.30, reason=f"arguing with {speaker.name}", now=now)
    elif kind == "apology":
        npc_life.trigger_emotion(listener, "gratitude", 0.20, reason=f"{speaker.name} apologised", now=now)
    else:
        npc_life.trigger_emotion(speaker, "happiness", 0.10, reason=f"talking with {listener.name}", now=now)
        npc_life.trigger_emotion(listener, "happiness", 0.10, reason=f"talking with {speaker.name}", now=now)

    # ─── Meaningful consequences ──────────────────────────────────────────
    # Ensure conversation always creates a persistent memory with topic context
    conversation_importance = 0.5 + (0.1 if kind == "argument" else 0.0) + (0.05 if kind == "apology" else 0.0)
    npc_life.remember_event(
        speaker, kind="social", content=f"Talked with {listener.name} about {topic}.",
        day=now, subject=str(listener.npc_id), participants=[str(listener.npc_id)],
        importance=conversation_importance, valence=0.3 if kind != "argument" else -0.3,
        shareable=True,
    )
    # Record the conversation topic in both NPC's memories for future reference
    topic_key = f"conversation_topic:{topic}"
    for actor, other in ((speaker, listener), (listener, speaker)):
        existing = next(
            (m for m in (actor.memories or []) if isinstance(m, dict) and m.get("subject") == other.npc_id and "conversation" in str(m.get("kind", ""))),
            None,
        )
        if existing is None:
            npc_life.remember_event(
                actor, kind="social", content=f"Discussed {topic} with {other.name}.",
                day=now, subject=str(other.npc_id), participants=[str(other.npc_id)],
                importance=0.2, valence=0.1, shareable=True,
            )

    # Gossip propagation now carries relationship weight - close relationships
    # transmit more credible information
    if gossip and gossip.get("shared") and kind != "argument":
        # Adjust credibility based on relationship strength
        rel_record = (speaker.relationships or {}).get(str(listener.npc_id)) or {}
        rel_affection = float(rel_record.get("affection", 0.2))
        rel_trust = float(rel_record.get("trust", 0.3))
        credibility_boost = (rel_affection + rel_trust) / 4.0
        gossip["credibility"] = round(min(1.0, gossip.get("credibility", 0.5) + credibility_boost), 4)

    return {
        "started": True,
        "kind": kind,
        "topic": topic,
        "turns": turns,
        "gossip": gossip,
        "relationship": relationship,
        "style": style,
    }


def group_converse(
    participants: Sequence[Any],
    *,
    now: float,
    place: str = "plaza",
    max_turns: int = 8,
) -> Dict[str, Any]:
    """A small group exchange with interruption and social exclusion.

    The most extraverted participant hosts. A participant whose relationship
    with the host is hostile and whose compatibility is low is excluded from
    the round, which they notice emotionally.
    """
    people = [person for person in participants if person is not None]
    if len(people) < 2:
        return {"started": False, "reason": "need-two-participants", "turns": []}
    host = max(people, key=lambda person: (npc_life.extraversion(person.personality or {}), str(person.npc_id)))
    topic = choose_topic(host, people[0], now=now, context=place)
    seed = _seed("group", host.npc_id, int(now * 1440), topic)
    turns: List[Dict[str, Any]] = [{
        "speaker": str(host.npc_id), "kind": "opening", "topic": topic,
        "text": f"So — {topic.replace('_', ' ')}. What does everyone think?",
    }]
    included: List[str] = [str(host.npc_id)]
    excluded: List[str] = []
    for index, person in enumerate(people):
        if person is host:
            continue
        relationship = (host.relationships or {}).get(str(person.npc_id)) or {}
        hostile = str(relationship.get("kind")) in ("enemy", "rival") and float(relationship.get("compatibility", 0.0)) < -0.2
        if hostile:
            excluded.append(str(person.npc_id))
            npc_life.trigger_emotion(person, "disappointment", 0.25, reason="being left out of a group", now=now)
            turns.append({"speaker": str(host.npc_id), "kind": "exclusion", "text": _choose(["Anyway.", "Moving on."], seed + index)})
            continue
        included.append(str(person.npc_id))
        if float(person.personality.get("impulsiveness", 0.5)) > 0.7 and index % 3 == 0:
            turns.append({"speaker": str(person.npc_id), "kind": "interruption", "text": "Sorry — quick thought, before I forget:"})
        reply = _listener_response(host, person, topic=topic, kind="friendly", now=now, seed=seed + index * 17)
        turns.append({"speaker": reply["speaker"], "kind": "reply", "text": reply["text"]})
        if len(turns) >= max_turns:
            break
    for person in people:
        npc_life.remember_event(
            person, kind="social", content=f"A group talked about {topic} at {place}.",
            day=now, participants=included, importance=0.4,
            valence=0.2 if str(person.npc_id) in included else -0.3, shareable=True,
        )
    # ─── Meaningful group conversation consequences ───────────────────────
    # Record shared topic memory for all included participants
    for person in people:
        existing = next(
            (m for m in (person.memories or []) if isinstance(m, dict) and m.get("subject") == host.npc_id and "conversation" in str(m.get("kind", ""))),
            None,
        )
        if existing is None:
            npc_life.remember_event(
                person, kind="social", content=f"Discussed {topic} with group at {place}.",
                day=now, subject=str(host.npc_id), participants=[str(host.npc_id)],
                importance=0.3, valence=0.1, shareable=True,
            )
    # Group decisions shift relationship dynamics based on participation
    participation_count = len(included)
    for person in people:
        rel_record = (person.relationships or {}).get(str(host.npc_id)) or {}
        current_affection = float(rel_record.get("affection", 0.2))
        # Increased affection for participating in group discussion
        new_affection = round(min(1.0, current_affection + 0.02 * participation_count), 4)
        if new_affection != current_affection:
            person.relationships[str(host.npc_id)] = {**rel_record, "affection": new_affection}
    return {
        "started": True, "host": str(host.npc_id), "topic": topic,
        "included": included, "excluded": excluded, "turns": turns,
    }


def available_topics() -> List[str]:
    return list(TOPICS)


def conversation_style(state: Any) -> Dict[str, Any]:
    """How this NPC talks: style knobs plus the emotion colouring it shows."""
    style = _style(state)
    expression = npc_life.express_emotion(state)
    tone = "warm" if style["warmth"] > 0.6 else ("clipped" if style["directness"] > 0.7 else "even")
    return {**style, "tone": tone, "expression": expression, "finished": False}


__all__ = [
    "CONVERSATION_COOLDOWN_DAYS",
    "SOURCE_CREDIBILITY",
    "TOPICS",
    "available_topics",
    "can_reveal",
    "choose_topic",
    "conversation_style",
    "converse",
    "form_rumour",
    "group_converse",
    "knowledge_entries",
    "knowledge_profile",
    "knows_about",
    "transmit_rumour",
]
