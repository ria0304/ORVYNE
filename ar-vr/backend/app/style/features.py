"""Style-life features aggregator (R3 Priority 1 split).

The eight style loops live in focused modules (style_core helpers;
style_colour, style_thrift, style_showcase, style_dance, style_costume,
style_photo endpoints). This module keeps the historic import surface:
main.py mounts `router`, capsule.py and tests import helpers from here.
Routes, prefixes and reward keys are unchanged.
"""

from fastapi import APIRouter

from . import colour as style_colour
from . import costume as style_costume
from . import dance as style_dance
from . import photo as style_photo
from . import showcase as style_showcase
from . import thrift as style_thrift
from .core import _award_xp, _profile, _slot_of, weather_for_day
from .dance import grade_dance_hits
from .photo import _rgb_of

# No prefix here: each sub-router already carries prefix="/api/style".
router = APIRouter(tags=["style-features"])
for _sub in (style_colour, style_thrift, style_showcase, style_dance, style_costume, style_photo):
    router.include_router(_sub.router)

__all__ = ["_award_xp", "_profile", "_rgb_of", "_slot_of", "grade_dance_hits", "router", "weather_for_day"]
