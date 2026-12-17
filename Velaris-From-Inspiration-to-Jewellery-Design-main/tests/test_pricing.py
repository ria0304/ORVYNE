"""Unit tests for the deterministic VELARIS price/manufacturability estimates.

Covers every metal branch with zero and non-zero stone sizes (the sterling
silver branch previously crashed on a `carot` NameError), distinct
14k/18k/platinum/silver handling, weight-from-quantity pricing, and the
estimate-not-a-quote labelling.
"""

import pytest

from backend.design import manufacturabilityCheck, priceEstimateFromMaterial

METALS = ["platinum", "18k gold", "14k gold", "sterling silver", "gold-tone"]


@pytest.mark.parametrize("metal", METALS)
@pytest.mark.parametrize("carat", [0.0, 0.5, 1.5])
def test_price_estimate_every_metal_every_stone_size(metal, carat):
    result = priceEstimateFromMaterial(2.0, metal, carat)
    breakdown = result["breakdown"]
    assert breakdown["metalCost"] > 0
    assert breakdown["metalWeightGrams"] > 0
    assert breakdown["laborCost"] > 0
    if carat == 0:
        assert breakdown["stoneCost"] == 0
    else:
        assert breakdown["stoneCost"] > 0
    assert result["totalEstimate"] > 0
    assert "not a manufacturing quote" in result["note"]


@pytest.mark.parametrize("metal,key", [
    ("Platinum 950", "platinum"),
    ("18K Yellow Gold", "18k"),
    ("14k Rose Gold", "14k"),
    ("Sterling Silver", "sterling silver"),
    ("mystery alloy", "gold-tone"),
])
def test_metal_branches_are_distinct(metal, key):
    result = priceEstimateFromMaterial(2.0, metal, 0.0)
    assert result["breakdown"]["metalKey"] == key


def test_sterling_silver_with_stone_does_not_crash():
    # Regression: the silver branch read `carot` instead of `carat`.
    result = priceEstimateFromMaterial(2.5, "sterling silver", 1.25)
    assert result["breakdown"]["stoneCost"] > 0
    assert result["breakdown"]["metalCost"] < priceEstimateFromMaterial(2.5, "18k gold", 1.25)["breakdown"]["metalCost"]


def test_metal_cost_scales_with_band_width_and_type():
    narrow = priceEstimateFromMaterial(1.0, "18k gold", 0.0)["breakdown"]
    wide = priceEstimateFromMaterial(4.0, "18k gold", 0.0)["breakdown"]
    assert wide["metalWeightGrams"] > narrow["metalWeightGrams"]
    assert wide["metalCost"] > narrow["metalCost"]

    ring = priceEstimateFromMaterial(2.0, "platinum", 0.0, jewellery_type="ring")["breakdown"]
    necklace = priceEstimateFromMaterial(2.0, "platinum", 0.0, jewellery_type="necklace")["breakdown"]
    assert necklace["metalWeightGrams"] > ring["metalWeightGrams"]


def test_labour_scales_with_setting_complexity():
    prong = priceEstimateFromMaterial(2.0, "14k gold", 0.5, setting_type="prong")["breakdown"]["laborCost"]
    bezel = priceEstimateFromMaterial(2.0, "14k gold", 0.5, setting_type="bezel")["breakdown"]["laborCost"]
    assert bezel > prong


def test_manufacturability_per_type():
    assert manufacturabilityCheck(2.0, "prong", 0.5)["valid"] is True
    assert manufacturabilityCheck(0.5, "prong", 0.0)["valid"] is False  # ring min 0.8
    assert manufacturabilityCheck(0.9, "prong", 0.0, jewellery_type="bracelet")["valid"] is False  # min 1.0
    assert manufacturabilityCheck(0.6, "prong", 0.0, jewellery_type="necklace")["valid"] is True  # min 0.5
    assert manufacturabilityCheck(0.6, "bezel", 0.5)["valid"] is False  # bezel needs >= 1.0
    missing = manufacturabilityCheck(None, "prong", 0.0)
    assert missing["valid"] is False
    assert any("not specified" in issue for issue in missing["issues"])


def test_manufacturability_large_stone_on_thin_band():
    # ~3 ct stone (~9.4 mm) on a 0.9 mm prong band cannot seat.
    result = manufacturabilityCheck(0.9, "prong", 3.0)
    assert result["valid"] is False
