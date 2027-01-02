"""Wardrobe 2.0: outfits, customisation, body fitting, beauty and style ratings.

This module is the rules layer behind the personal fashion routes:

- **Outfit presets** are first-class documents: layered item references with
  compatibility validation, tags, occasions, seasons, favourites, archives,
  sharing, duplication, wear history and comparison.
- **Wardrobe search** filters the unified inventory (the durable ownership
  record) by category, colour, brand, price, rarity, occasion, season, tags
  and favourites instead of trusting the client to filter a giant list.
- **Customisation designs** are versioned documents over an owned garment;
  every version is kept, costs are computed server-side and ownership is
  validated before a design can be saved.
- **Body profiles** persist proportions and derived measurements so fitting
  is stable across sessions; **fit quality** reuses the deterministic TryOn
  fitting report and adds clipping/penetration risk estimates.
- **Style ratings** are multi-dimensional and transparent: every criterion,
  its weight and its explanation is returned. Price and popularity are
  deliberately not inputs.

Nothing here simulates cloth or renders pixels; it validates, scores and
persists the decisions the 3D client consumes.
"""
# ruff: noqa: F405

from .backup import *  # noqa: F403
from .beauty import *  # noqa: F403
from .beauty import _BEAUTY_HEX, _BEAUTY_SECTIONS, _beauty_payload, _clean_beauty_section, _clean_text_entries  # noqa: F401
from .body import *  # noqa: F403
from .body import _BASE_PROPORTIONS, _body_payload, _clean_proportions  # noqa: F401
from .customisation import *  # noqa: F403
from .customisation import (  # noqa: F401
    _DESIGN_COLOUR_FIELDS,
    _DESIGN_TEXT_FIELDS,
    _FIELD_COST,
    _clean_design_fields,
    _design_payload,
    _design_row,
    _trim_design_versions,
)
from .outfits import *  # noqa: F403
from .outfits import (  # noqa: F401
    _CORE_LAYERS,
    _GATEWAY_PREFIXES,
    _OUTFIT_SORTS,
    _outfit_payload,
    _outfit_row,
    _ownership_gaps,
    _preview,
)
from .rating import *  # noqa: F403
from .rating import (  # noqa: F401
    _IMPROVEMENTS,
    _OCCASION_RULES,
    _SEASON_RULES,
    _hsl,
    _hue_distance,
    _occasion_suitability,
    _personal_style_match,
    _seasonal_suitability,
    _theme_match,
)
from .search import *  # noqa: F403
from .search import _facets, _meta_by_item, _meta_enum_list, _meta_payload, _wardrobe_entry  # noqa: F401
from .support import *  # noqa: F403
from .support import _iso, _new_id  # noqa: F401
from .trends import apply_trend_bonus, get_trend, trend_score  # noqa: F401

__all__ = [
    "BODY_PRESETS",
    "HAIR_STYLES",
    "PROPORTION_RANGES",
    "apply_beauty_preset",
    "backup_wardrobe",
    "beauty_portfolio",
    "blend_bodies",
    "body_presets",
    "classify_shape",
    "colour_harmony",
    "compare_outfits",
    "create_outfit",
    "customisation_cost",
    "delete_outfit",
    "derive_measurements",
    "design_versions",
    "duplicate_design",
    "duplicate_outfit",
    "fit_quality",
    "get_beauty_profile",
    "get_body_profile",
    "get_design",
    "get_outfit",
    "hair_styles",
    "layer_map",
    "list_designs",
    "list_outfits",
    "organise_wardrobe",
    "outfit_history",
    "outfit_preview",
    "rate_outfit",
    "recently_worn",
    "recommend_outfits",
    "record_outfit_wear",
    "rename_outfit",
    "restore_design_version",
    "restore_wardrobe",
    "salon_service",
    "save_beauty_preset",
    "save_design",
    "search_wardrobe",
    "share_design",
    "share_outfit",
    "update_beauty_profile",
    "update_body_profile",
    "update_outfit",
    "validate_customisation",
    "validate_outfit",
]
