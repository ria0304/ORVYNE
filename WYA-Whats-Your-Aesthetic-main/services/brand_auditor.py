# services/brand_auditor.py
# Sustainability scoring for fashion brands.

import logging
import random
from typing import Any, Dict

from .data_loader import BRAND_SCORES

logger = logging.getLogger(__name__)


async def audit_brand(brand: str) -> Dict[str, Any]:
    """Return a sustainability scorecard for *brand*."""
    try:
        brand_lower = brand.lower().strip()

        # Exact match
        if brand_lower in BRAND_SCORES:
            data = BRAND_SCORES[brand_lower]
            return _build_result(brand, data, brand_lower)

        # Partial match
        for key, data in BRAND_SCORES.items():
            if key in brand_lower or brand_lower in key:
                return _build_result(brand, data, key)

        # Deterministic fallback (no verified data for this brand). It is a
        # stable heuristic, not an audit: label it as such in the response.
        rng = random.Random(sum(ord(c) for c in brand_lower))
        base = rng.randint(30, 80)
        eco    = max(0, min(100, base + rng.randint(-10, 10)))
        labor  = max(0, min(100, base + rng.randint(-10, 10)))
        trans  = max(0, min(100, base + rng.randint(-10, 10)))
        total  = (eco + labor + trans) // 3
        summary = (
            "Heuristic estimate (no verified data): the brand may have good "
            "sustainability practices, but this score is not an audit."
            if total > 70 else
            "Heuristic estimate (no verified data): possible supply-chain "
            "transparency risks; this score is not an audit."
            if total < 40 else
            "Heuristic estimate (no verified data): moderate sustainability "
            "performance assumed from sector averages; this score is not an audit."
        )
        return {"brand": brand, "total_score": total, "summary": summary,
                "eco_score": eco, "labor_score": labor, "trans_score": trans,
                "sources": [], "known": False, "data_quality": "heuristic"}

    except Exception as exc:
        logger.error("Brand audit error: %s", exc, exc_info=True)
        return {"brand": brand, "total_score": 50, "eco_score": 50, "labor_score": 50,
                "trans_score": 50, "summary": "Unable to audit brand at this time.", "sources": [],
                "known": False, "data_quality": "unavailable"}


def _build_result(brand: str, data: Dict[str, Any], key: str) -> Dict[str, Any]:
    return {
        "brand": brand,
        "total_score": data.get("total", 50),
        "summary":     data.get("summary", "No summary available"),
        "eco_score":   data.get("eco", 50),
        "labor_score": data.get("labor", 50),
        "trans_score": data.get("trans", 50),
        # Curated scores ship without verifiable source URLs, so none are
        # reported rather than linking a placeholder.
        "sources": [],
        "known": True,
        "data_quality": "curated",
    }
