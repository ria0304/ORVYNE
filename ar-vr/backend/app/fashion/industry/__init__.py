"""Fashion industry 2.0: catalogue, brands, careers, studio, shows, commerce.

This module implements the professional half of the fashion system on top of
the existing brand/runway tables:

- **Catalogue**: authored world pieces with categories, collections, rarity
  tiers, limited editions and collection completion tracking.
- **Brand lifecycle**: brand profiles, campaigns, loyalty, reputation
  dimensions and ownership acquisition.
- **Careers**: designer, model, stylist, photographer and influencer tracks
  with XP, ranks, portfolios, contracts (briefs, deadlines, revisions,
  feedback, approval, payment) and specialisations.
- **Studio**: equipment, materials, employees, upgrades and manufacturing
  orders with quality control, failures and delays.
- **Shows**: runway sessions with casting, model preparation, seating,
  audience reactions, judging, awards and replays alongside the existing
  ``runway_shows`` flow.
- **Competitions**: scheduled challenges with multi-criteria judging, public
  voting, anti-manipulation rules, rankings and results.
- **Boutiques**: player-owned stores with stock, pricing, staff, NPC/player
  customers, sales, reputation and multiple branches.
- **Marketplace**: resale and design listings, bids, offers, provenance,
  price history, wishlist alerts, counterfeit reports and wallet settlement
  that can never duplicate an item.

Money moves through the existing append-only mall ledger; every spend or
payout is idempotent and bounded. Nothing here creates an item out of thin
air: resale requires the seller to own the piece, and manufacturing consumes
materials first.
"""
# ruff: noqa: F405

from .agencies import *  # noqa: F403
from .auctions import *  # noqa: F403
from .awards import *  # noqa: F403
from .boutiques import *  # noqa: F403
from .boutiques import _boutique_payload, _boutique_row  # noqa: F401
from .brands import *  # noqa: F403
from .brands import _brand_profile, _brand_row, _require_brand_manager  # noqa: F401
from .careers import *  # noqa: F403
from .careers import _RANK_MULTIPLIER, _SALARY_BASE, _achievement_metrics, _career_payload, _career_row, _progress_row  # noqa: F401
from .catalogue import *  # noqa: F403
from .catalogue import _catalogue_payload  # noqa: F401
from .competitions import *  # noqa: F403
from .competitions import _competition_payload, _competition_row, _entry_payload, _score_competition_entries  # noqa: F401
from .contracts import *  # noqa: F403
from .contracts import _contract_payload, _contract_row  # noqa: F401
from .economy import *  # noqa: F403
from .licensing import *  # noqa: F403
from .marketplace import *  # noqa: F403
from .marketplace import _listing_payload, _listing_row, _report_payload  # noqa: F401
from .pages import *  # noqa: F403
from .shows import *  # noqa: F403
from .shows import _show_payload, _show_row  # noqa: F401
from .studio import *  # noqa: F403
from .studio import _production_payload, _studio_payload  # noqa: F401
from .styling import *  # noqa: F403
from .support import *  # noqa: F403
from .support import _day, _ensure_wallet_row, _iso, _new_id, _settle_credits  # noqa: F401
from .upkeep import *  # noqa: F403

__all__ = [
    "CAREER_SPECIALISATIONS",
    "CATALOGUE_COLLECTIONS",
    "CATALOGUE_SEED",
    "FASHION_ACHIEVEMENTS",
    "FASHION_UPKEEP_JOB",
    "SEASONAL_PRICE_MULTIPLIER",
    "accept_contract",
    "accept_market_offer",
    "accept_styling_request",
    "acquire_brand",
    "add_boutique_partner",
    "add_portfolio_entry",
    "add_wishlist",
    "advance_production",
    "agency_booking",
    "agency_profile",
    "apply_to_agency",
    "award_career_xp",
    "bid_auction",
    "boutique_report",
    "boutique_sale",
    "brand_page",
    "brand_profile",
    "buy_listing",
    "buy_studio_material",
    "cancel_listing",
    "cancel_production",
    "cancel_styling_request",
    "career_leaderboard",
    "career_reward_table",
    "cast_show_models",
    "claim_career_reward",
    "claim_contract_reward",
    "close_auction",
    "close_boutique",
    "close_competition",
    "collection_page",
    "collection_progress",
    "competition_leaderboard",
    "create_auction_lot",
    "create_competition",
    "create_listing",
    "create_styling_request",
    "designer_page",
    "ensure_catalogue",
    "enter_competition",
    "evaluate_fashion_achievements",
    "get_boutique",
    "get_career",
    "get_catalogue_item",
    "get_listing",
    "get_progress",
    "get_studio",
    "get_styling_request",
    "grant_award",
    "grant_design_licence",
    "hire_boutique_staff",
    "hire_studio_employee",
    "hold_market_purchase",
    "inflation_guard",
    "join_show_audience",
    "judge_competition",
    "launch_campaign",
    "list_agencies",
    "list_auction_lots",
    "list_awards",
    "list_boutiques",
    "list_campaigns",
    "list_catalogue",
    "list_competitions",
    "list_contracts",
    "list_design_licences",
    "list_market",
    "list_my_boutiques",
    "list_production_orders",
    "list_styling_requests",
    "list_supply_catalogue",
    "list_supply_orders",
    "list_wishlist",
    "marketplace_commission",
    "model_portfolio",
    "npc_purchase",
    "offer_contract",
    "open_agency",
    "open_boutique",
    "open_show_session",
    "place_market_bid",
    "place_supply_order",
    "prepare_show_model",
    "price_breakdown",
    "price_history",
    "rarity_summary",
    "react_to_show",
    "register_catalogue_item",
    "release_market_purchase",
    "remove_boutique_partner",
    "remove_wishlist",
    "report_counterfeit",
    "request_refund",
    "resolve_dispute",
    "review_agency_application",
    "review_asset",
    "review_contract",
    "review_styling",
    "revoke_design_licence",
    "royalty_split",
    "run_show",
    "salary_for",
    "seasonal_price",
    "set_boutique_pricing",
    "set_listing_permissions",
    "show_replay",
    "start_production",
    "stock_boutique",
    "submit_contract",
    "submit_styling",
    "transfer_boutique",
    "update_brand_identity",
    "upgrade_boutique",
    "upgrade_studio",
    "vote_competition",
]
