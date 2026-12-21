"""Fashion society 2.0: social network, trends, NPC culture, events, AI, multiplayer.

This is the shared-world half of the fashion system:

- **Fashion social graph**: profiles, handles, follows, outfit posts, likes,
  bookmarks, comments, hashtags, discovery, feeds, privacy and moderation.
- **Living trends**: seeded trends with an explicit lifecycle, regional
  spread, forecasting, weekly advancement and player influence.
- **NPC fashion culture**: every NPC gets a deterministic style identity,
  wardrobe, budget and trend stance; they shop, dress for occasions, follow
  trends, form relationships and react to player outfits.
- **Fashion calendar**: player/NPC events with invitations, registration,
  attendance and history.
- **Destinations**: the fashion places of ORVYNE and what can be done there.
- **AI assistance**: deterministic local implementations for outfit
  suggestions, style analysis, design feedback, descriptions, lookbooks,
  campaign copy, accessibility text, content safety and judging assistance.
  A configured model provider can replace the prose, but every feature has an
  offline-safe answer and never claims a model was used when it was not.
- **Multiplayer sessions**: collaborative styling/design/show sessions with
  optimistic concurrency and reconnect recovery.

NPC identities and trend lifecycles are deterministic: the same NPC id or
the same week always produces the same outcome, so two gateways agree.
"""
# ruff: noqa: F405

from .ai import *  # noqa: F403
from .ai import _BLOCKED_WORDS, _FAQ  # noqa: F401
from .events import *  # noqa: F403
from .events import _event_payload, _event_row  # noqa: F401
from .identity import *  # noqa: F403
from .influencer import *  # noqa: F403
from .locations import *  # noqa: F403
from .npc_business import *  # noqa: F403
from .npc_culture import *  # noqa: F403
from .npc_culture import _npc_payload  # noqa: F401
from .photography import *  # noqa: F403
from .photography import _clean_photo_setup, _photo_session_payload, _photo_session_row  # noqa: F401
from .sessions import *  # noqa: F403
from .sessions import _session_payload, _session_row  # noqa: F401
from .social import *  # noqa: F403
from .social import _post_payload, _post_row, _profile_payload, _visible  # noqa: F401
from .support import *  # noqa: F403
from .support import _day, _digest, _iso, _new_id  # noqa: F401
from .trends import *  # noqa: F403
from .trends import _trend_payload  # noqa: F401
from .world import *  # noqa: F403

__all__ = [
    "AI_FEATURES",
    "EVENT_KINDS",
    "FASHION_LOCATIONS",
    "NPC_FASHION_ROLES",
    "REGION_STYLES",
    "SESSION_KINDS",
    "TREND_SEED",
    "advance_trends",
    "ai_accessibility_description",
    "ai_campaign_copy",
    "ai_collection_planning",
    "ai_colour_coordination",
    "ai_competition_judging",
    "ai_content_safety",
    "ai_customer_support",
    "ai_design_feedback",
    "ai_design_inspiration",
    "ai_lookbook",
    "ai_mode",
    "ai_npc_recommendations",
    "ai_outfit_description",
    "ai_photo_composition",
    "ai_style_analysis",
    "ai_suggest_outfit",
    "attend_event",
    "bookmark_post",
    "boost_trend",
    "capture_photo",
    "close_event",
    "close_session",
    "collect_an_industry_summary",
    "comment_post",
    "create_event",
    "create_post",
    "create_session",
    "create_trend",
    "discover",
    "emergent_culture",
    "end_livestream",
    "ensure_npc_profile",
    "ensure_profile",
    "ensure_trends",
    "event_calendar",
    "event_history",
    "feed",
    "follow",
    "get_fashion_location",
    "get_npc_fashion",
    "get_post",
    "get_profile",
    "influencer_analytics",
    "invite_to_event",
    "invite_to_session",
    "join_livestream",
    "join_session",
    "leave_session",
    "like_post",
    "list_fashion_locations",
    "list_livestreams",
    "list_photo_sessions",
    "list_trends",
    "living_calendar",
    "moderate_post",
    "moderate_session",
    "npc_business_day",
    "npc_business_snapshot",
    "npc_community_snapshot",
    "npc_create_collection",
    "npc_fashion_day",
    "npc_host_show",
    "npc_label",
    "npc_open_boutique",
    "npc_react_to_outfit",
    "npc_recommend_designer",
    "npc_relationship",
    "open_photo_session",
    "personal_style_identity",
    "publish_editorial",
    "publish_photo_editorial",
    "region_preferences",
    "register_for_event",
    "session_activity",
    "session_state",
    "start_livestream",
    "trend_forecast",
    "trend_report",
    "trending_fashion",
    "unfollow",
    "unlike_post",
    "update_profile",
    "update_session",
]
