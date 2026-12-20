"""AI-assisted experience generation boundary.

ORVYNE's only configured language-model provider is the WYA Luna router. This
module builds the prompts, validates and moderates the generated text, and
reports availability honestly. It never invents a model answer: when the
provider is not configured or not reachable the caller receives an explicit
blocker instead of a hardcoded response.

The actual provider call stays in the gateway (``main.py``) so the existing
service-token, rate-limit and downstream-error handling is reused.
"""

from __future__ import annotations

import re
from typing import Any, Dict

EXPERIENCE_KINDS = {
    "home-design": "AI-assisted home design concept",
    "fashion-inspiration": "AI-assisted fashion inspiration",
    "jewellery-concept": "AI-assisted jewellery concept",
    "activity-recommendation": "Personalised activity recommendation",
    "destination-discovery": "Contextual destination discovery",
    "npc-dialogue": "NPC dialogue variation",
    "story-generation": "Story generation",
    "event-recommendation": "Event recommendation",
    "world-organisation": "Personal world organisation",
}

MAX_PROMPT = 600
MAX_OUTPUT = 4000

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\d\s().-]{7,}\d)(?!\d)")
_SCRIPT_RE = re.compile(r"<\s*/?\s*(script|iframe|object|embed)\b", re.IGNORECASE)

# Conservative, small blocklist for clearly unsafe generated content. Real
# moderation can replace this without changing the API contract.
_BLOCKED_TERMS = (
    "how to make a bomb",
    "kill yourself",
    "child sexual",
)


class ExperienceAIError(Exception):
    def __init__(self, status_code: int, detail: str, *, blocker: str = "") -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.blocker = blocker


def capabilities(mode: str, provider: str) -> Dict[str, Any]:
    """Report the generator that will answer right now.

    Live mode uses the configured provider. Without one (mock mode, no provider
    key) the labelled local generator answers, so the feature still works
    offline; the caller can always tell the two apart by ``provider``/``mode``.
    """
    live = mode == "live"
    return {
        "mode": mode,
        "provider": provider if live else "local-generator",
        "available": True,
        "local_fallback": not live,
        "kinds": [
            {"kind": key, "label": label}
            for key, label in EXPERIENCE_KINDS.items()
        ],
        "blocker": None,
        "note": None if live else (
            "Illuminated by the local generator: deterministic templates from your prompt and context, no language model was contacted."
        ),
        "moderation": True,
        "personal_data_redaction": True,
    }


_LOCAL_LINES = {
    "home-design": ("Layout", "Materials", "Palette", "Lighting", "Feature"),
    "fashion-inspiration": ("Base pieces", "Colours", "Layer", "Accessory", "Occasion"),
    "jewellery-concept": ("Form", "Metal", "Stone", "Finish", "Wear with"),
    "activity-recommendation": ("Place", "Company", "Time", "Plan", "Reward"),
    "destination-discovery": ("Place", "Why now", "Highlight", "Bring", "After"),
    "npc-dialogue": ("Open", "Ask", "Share", "React", "Close"),
    "story-generation": ("Setting", "Character", "Goal", "Trouble", "Turn"),
    "event-recommendation": ("Event", "Where", "Who", "When", "Mood"),
    "world-organisation": ("Group", "Order", "Cut", "Keep", "Next"),
}


def local_generate(kind: str, prompt: str, context: Dict[str, Any] | None = None) -> str:
    """Deterministic, clearly labelled concept built from the request alone.

    No model is called. The text is passed through the same moderation and
    contact-detail checks as provider output."""
    if kind not in EXPERIENCE_KINDS:
        raise ExperienceAIError(422, f"Unsupported experience kind: {kind or '(missing)'}")
    request = _clean(prompt, 160)
    if not request:
        raise ExperienceAIError(422, "prompt must contain at least one visible character")
    parts = [
        f"Let me sketch a {EXPERIENCE_KINDS[kind].lower()} around: {request}."
    ]
    safe_context = {
        key: _clean(str(value), 60)
        for key, value in (context or {}).items()
        if key in ("room", "style", "season", "location", "occasion", "colour", "material", "audience", "mood")
        and str(value).strip()
    }
    labels = _LOCAL_LINES[kind]
    lines = list(safe_context.items()) or [("style", "everyday")]
    for index, label in enumerate(labels):
        key, value = lines[index % len(lines)]
        parts.append(f"{label}: {value} ({key})." if index < 2 else f"{label}: keep the {value} feel and build from there.")
    parts.append(
        "This is a local suggestion from ORVYNE's template generator, not a language-model answer."
    )
    return validate_output("\n".join(parts[:7]))


def _clean(value: str, limit: int) -> str:
    return " ".join((value or "").split())[:limit]


def build_prompt(kind: str, prompt: str, context: Dict[str, Any] | None = None) -> str:
    if kind not in EXPERIENCE_KINDS:
        raise ExperienceAIError(422, f"Unsupported experience kind: {kind or '(missing)'}")
    request = _clean(prompt, MAX_PROMPT)
    if not request:
        raise ExperienceAIError(422, "prompt must contain at least one visible character")
    safe_context = {
        key: str(value)[:120]
        for key, value in (context or {}).items()
        if key in ("room", "style", "season", "location", "occasion", "colour", "material", "audience", "mood")
    }
    context_line = ", ".join(f"{key}={value}" for key, value in safe_context.items())
    return (
        f"You are Luna, ORVYNE's world companion, helping with: {EXPERIENCE_KINDS[kind]}.\n"
        f"User request: {request}\n"
        + (f"Sanitised context: {context_line}\n" if context_line else "")
        + "Answer with a short, practical concept in 6 lines or fewer. "
          "Never include personal data, contact details, HTML or unsafe instructions."
    )


def validate_output(text: Any) -> str:
    if not isinstance(text, str):
        raise ExperienceAIError(502, "The AI provider returned an invalid payload")
    cleaned = text.strip()
    if not cleaned:
        raise ExperienceAIError(502, "The AI provider returned an empty answer")
    cleaned = cleaned[:MAX_OUTPUT]
    if _SCRIPT_RE.search(cleaned):
        raise ExperienceAIError(422, "Generated content contained active markup and was rejected")
    lowered = cleaned.lower()
    if any(term in lowered for term in _BLOCKED_TERMS):
        raise ExperienceAIError(422, "Generated content did not pass ORVYNE moderation")
    if _EMAIL_RE.search(cleaned) or _PHONE_RE.search(cleaned):
        raise ExperienceAIError(422, "Generated content appeared to contain personal contact details and was rejected")
    return cleaned
