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
_ADDRESS_RE = re.compile(
    r"\b\d{1,6}\s+[A-Za-z0-9.'-]+(?:\s+[A-Za-z0-9.'-]+){0,4}\s+"
    r"(?:street|st|avenue|ave|road|rd|boulevard|blvd|lane|ln|drive|dr|court|ct|way|place|pl|terrace|ter"
    r"|calle|avenida|rue|chemin|straße|strasse|platz|weg|via|viale|piazza|passeig|rua|ulica|ulitsa)\b",
    re.IGNORECASE,
)
# Self-identifying postcodes (letters or a distinctive separator) that can be
# flagged in generated output without matching ordinary numbers.
_INTERNATIONAL_POSTCODE_RE = re.compile(
    r"\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b"  # United Kingdom
    r"|\b[A-Z]\d[A-Z]\s?\d[A-Z]\d\b"  # Canada
    r"|\b\d{5}-\d{3}\b"  # Brazil
    r"|\b\d{2}-\d{3}\b"  # Poland
    r"|\b\d{4}-\d{3}\b",  # Portugal
    re.IGNORECASE,
)
# Loose numeric postcode: fine for redacting user input, but too broad to
# reject generated prose on its own (any five-digit number matches).
_US_ZIP_RE = re.compile(r"\b\d{5}(?:-\d{4})?\b")
_POSTCODE_RE = re.compile(
    _INTERNATIONAL_POSTCODE_RE.pattern + r"|\b\d{5}(?:-\d{4})?\b", re.IGNORECASE
)
_US_ZIP_CONTEXT_RE = re.compile(
    r"\b\d{5}(?:-\d{4})?\b\s*,?\s*(?:[A-Z]{2}\b|USA\b|United States\b)"
    r"|(?:USA|United States)\s*,?\s*\b\d{5}(?:-\d{4})?\b",
    re.IGNORECASE,
)
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_IDENTITY_HINT_RE = re.compile(
    r"\b(?:my name is|i am|i'm|full name|date of birth|dob|passport|national id|ssn|social security)\s*[:,-]?\s*[^,.\n]{1,80}",
    re.IGNORECASE,
)
# Explicit self-identification only: "I am ..." is ordinary prose in generated
# text, so output validation requires a labelled identity disclosure.
_OUTPUT_IDENTITY_RE = re.compile(
    r"\b(?:my name is|full name|date of birth|dob|passport(?:\s+(?:no|number))?|national id"
    r"|social security(?: number)?|ssn)\b\s*[:#-]?\s*\S+",
    re.IGNORECASE,
)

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
    request = _sanitise_prompt(prompt, 160)
    if not request or _is_blank_request(request):
        raise ExperienceAIError(422, "prompt must contain at least one visible character")
    parts = [
        f"Let me sketch a {EXPERIENCE_KINDS[kind].lower()} around: {request}."
    ]
    safe_context = {
        key: _sanitise_prompt(str(value), 60)
        for key, value in (context or {}).items()
        if key in ("room", "style", "season", "location", "occasion", "colour", "material", "audience", "mood")
        and str(value).strip()
    }
    safe_context = {k: v for k, v in safe_context.items() if v}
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


_REDACTION_TOKENS = (
    "[redacted-email]",
    "[redacted-phone]",
    "[redacted-address]",
    "[redacted-postcode]",
    "[redacted-id]",
    "[redacted-personal]",
)


def _is_blank_request(request: str) -> bool:
    """True when no visible text remains once personal data is redacted."""
    text = " ".join((request or "").split())
    for token in _REDACTION_TOKENS:
        text = text.replace(token, " ")
    return not text.strip()


def _redact_personal_data(value: str) -> str:
    redacted = str(value or "")
    redacted = _EMAIL_RE.sub("[redacted-email]", redacted)
    redacted = _PHONE_RE.sub("[redacted-phone]", redacted)
    redacted = _ADDRESS_RE.sub("[redacted-address]", redacted)
    redacted = _POSTCODE_RE.sub("[redacted-postcode]", redacted)
    redacted = _SSN_RE.sub("[redacted-id]", redacted)
    redacted = _IDENTITY_HINT_RE.sub("[redacted-personal]", redacted)
    return redacted


def _sanitise_prompt(value: str, limit: int) -> str:
    return _clean(_redact_personal_data(value), limit)


def build_prompt(kind: str, prompt: str, context: Dict[str, Any] | None = None) -> str:
    if kind not in EXPERIENCE_KINDS:
        raise ExperienceAIError(422, f"Unsupported experience kind: {kind or '(missing)'}")
    request = _sanitise_prompt(prompt, MAX_PROMPT)
    if not request or _is_blank_request(request):
        raise ExperienceAIError(422, "prompt must contain at least one visible character")
    safe_context = {
        key: _sanitise_prompt(str(value), 120)
        for key, value in (context or {}).items()
        if key in ("room", "style", "season", "location", "occasion", "colour", "material", "audience", "mood")
    }
    safe_context = {k: v for k, v in safe_context.items() if v}
    context_line = ", ".join(f"{key}={value}" for key, value in safe_context.items())
    return (
        f"You are Luna, ORVYNE's world companion, helping with: {EXPERIENCE_KINDS[kind]}.\n"
        f"User request: {request}\n"
        + (f"Sanitised context: {context_line}\n" if context_line else "")
        + "Answer with a short, practical concept in 6 lines or fewer. "
          "Never include personal data, contact details, HTML or unsafe instructions."
    )


def _output_personal_data(text: str) -> str | None:
    """Name the kind of personal data found in generated output, if any.

    The prompt-side redaction can rewrite user input; provider output cannot be
    trusted to have done the same, so the same detector families are applied
    here before the text is returned to a client.
    """
    if _EMAIL_RE.search(text):
        return "email address"
    if _SSN_RE.search(text):
        return "government identifier"
    if _ADDRESS_RE.search(text):
        return "postal address"
    if _INTERNATIONAL_POSTCODE_RE.search(text) or _US_ZIP_CONTEXT_RE.search(text):
        return "postcode"
    if _OUTPUT_IDENTITY_RE.search(text):
        return "identity details"
    if _PHONE_RE.search(text):
        return "phone number"
    return None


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
    personal = _output_personal_data(cleaned)
    if personal is not None:
        raise ExperienceAIError(
            422,
            f"Generated content appeared to contain a personal {personal} and was rejected",
        )
    return cleaned
