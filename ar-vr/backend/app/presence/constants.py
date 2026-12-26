"""Shared constants for the presence package (hub, sanitizers, activities)."""
from __future__ import annotations

import math
import re

MAX_CHAT_CHARS = 280
# A socket that cannot accept one message within this budget is treated as a
# dead consumer: it is dropped instead of stalling fan-out for every other
# player in the scope.
SEND_TIMEOUT_SECONDS = 10.0
MAX_COMPANION_NAME = 24
WORLD_LIMIT = 1000.0
MIN_POSITION_Y = -5.0
MAX_POSITION_Y = 200.0
MAX_YAW = math.pi * 4
# Server-authoritative movement sanity (R3 multiplayer): within one room a
# client may legitimately sprint (~7 m/s) or drive (~15 m/s); anything far
# beyond that in a short window is clamped back toward the last accepted
# position. Room changes (portals) and long silences (reconnects) are exempt.
MAX_PLAYER_SPEED = 25.0
MAX_VEHICLE_SPEED = 45.0
SPEED_SLACK_M = 6.0
SPEED_GUARD_WINDOW_S = 2.0
AVATAR_TYPES = frozenset({"human", "elf", "cat", "dog"})
COMPANION_ACCESSORIES = frozenset({"none", "antenna", "visor", "halo"})
COMPANION_MODES = frozenset({"following", "waiting", "docked"})
PET_SPECIES = frozenset({"dog", "cat", "bird"})
PET_ACCESSORIES = frozenset({"none", "collar", "bandana", "hat"})
MAX_PETS_SHARED = 2
EMOTES = frozenset({"wave", "dance", "bow", "clap", "cheer", "laugh"})
_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
# Public spaces are shared by scope name. Private homes use "home:<host_user_id>" and require server-side session validation.
ALLOWED_SCOPES = frozenset({"mall", "city"})

# Interest management: position updates are only fanned out to players within
# this many world units (metres) of the sender. Chat/emotes/activities are not
# distance-filtered. Private home scopes are small and exempt in practice.
# 200 m spans a full destination, so players still see each other across the
# public lane while updates far outside the local area are dropped.
INTEREST_RADIUS = 200.0

# Home movement scopes: private homes use "home:<host_user_id>" and require
# server-side session validation. These are shared within a single host's
# private instance and are not broadcast beyond the home scope.
ALLOWED_HOME_SCOPES = frozenset({"home:"})

# ── Shared activities ────────────────────────────────────────────────────────
# Small, server-authoritative cooperative activities. The server owns state and
# membership so a client cannot fabricate a completed shared activity.
MAX_MESSAGE_BYTES = 4096
MAX_DISPLAY_NAME = 48
MAX_ROOM_ID = 96
ACTIVITY_TYPES = frozenset({"dance_circle", "fountain_photo", "high_five", "outfit_swaps", "decorating_together", "co_shopping"})
MAX_ACTIVITY_ID = 64
ACTIVITY_MIN_PARTICIPANTS = 2
ACTIVITY_JOIN_RADIUS = 8.0
MAX_ACTIVE_ACTIVITIES = 24
ACTIVITY_TTL_SECONDS = 180.0
MAX_PLAYERS = 64
