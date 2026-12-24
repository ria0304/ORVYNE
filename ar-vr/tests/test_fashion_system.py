"""Fashion System 2.0: wardrobe, customisation and body-fitting tests."""

from __future__ import annotations

import pytest
from app import database
from app.fashion import wardrobe
from app.fashion.common import FashionSystemError
from fashion_support import grant_item, make_account, make_item

# ── Outfits ─────────────────────────────────────────────────────────────


def test_outfit_lifecycle(db_session):
    db = db_session
    make_account(db, "alice")
    make_account(db, "bob")
    items = [make_item("tee", "top"), make_item("jeans", "bottom"), make_item("loafers", "footwear")]

    fit = wardrobe.create_outfit(
        db, "alice", name="  Daily  ", items=items,
        tags=["casual", "daily"], occasion="everyday", season="summer",
    )
    assert fit["name"] == "Daily"
    assert fit["layers"]["top"] == ["tee"]
    assert fit["layers"]["bottom"] == ["jeans"]
    assert fit["preview"]["silhouette"] == "separates"
    assert fit["version"] == 1

    renamed = wardrobe.rename_outfit(db, "alice", fit["outfit_id"], "Weekend")
    assert renamed["name"] == "Weekend"
    assert renamed["version"] == 2

    favourited = wardrobe.update_outfit(db, "alice", fit["outfit_id"], {"favorite": True})
    assert favourited["favorite"] is True

    copy = wardrobe.duplicate_outfit(db, "alice", fit["outfit_id"])
    assert copy["source_outfit_id"] == fit["outfit_id"]
    assert copy["favorite"] is False

    shared = wardrobe.share_outfit(db, "alice", fit["outfit_id"], "bob")
    assert shared["outfit"]["shared"] is True
    assert wardrobe.list_outfits(db, "bob")["total"] == 1

    wardrobe.record_outfit_wear(db, "alice", fit["outfit_id"])
    wardrobe.record_outfit_wear(db, "alice", fit["outfit_id"], occasion="party")
    assert wardrobe.get_outfit(db, "alice", fit["outfit_id"])["wear_count"] == 2
    recent = wardrobe.recently_worn(db, "alice")
    assert recent[0]["outfit_id"] == fit["outfit_id"]
    assert recent[0]["occasion"] == "party"
    history = wardrobe.outfit_history(db, "alice")
    assert len(history) == 2
    assert len(history[0]["items"]) == 3

    comparison = wardrobe.compare_outfits(db, "alice", [fit["outfit_id"], copy["outfit_id"]])
    assert set(comparison["shared_item_ids"]) == {"tee", "jeans", "loafers"}
    assert all(entry["unique_item_ids"] == [] for entry in comparison["comparisons"])

    preview = wardrobe.outfit_preview(db, "alice", fit["outfit_id"])
    assert preview["validation"]["compatible"] is True
    assert "rating" in preview and preview["rating"]["dimensions"]

    archived = wardrobe.update_outfit(db, "alice", fit["outfit_id"], {"archived": True})
    assert archived["archived"] is True
    assert wardrobe.list_outfits(db, "alice")["total"] == 1
    assert wardrobe.list_outfits(db, "alice", archived=True)["total"] == 1

    wardrobe.delete_outfit(db, "alice", fit["outfit_id"])
    with pytest.raises(FashionSystemError) as exc:
        wardrobe.get_outfit(db, "alice", fit["outfit_id"])
    assert exc.value.status_code == 404


def test_outfit_validation_rules(db_session):
    db = db_session

    with pytest.raises(FashionSystemError) as exc:
        wardrobe.create_outfit(db, "alice", name="bad", items=[make_item("gown", "dress"), make_item("tee", "top")])
    assert "dress" in exc.value.detail.lower()

    with pytest.raises(FashionSystemError) as exc:
        wardrobe.create_outfit(db, "alice", name="bad", items=[make_item("tee", "top"), make_item("blouse", "top")])
    assert "top" in exc.value.detail.lower()

    with pytest.raises(FashionSystemError) as exc:
        wardrobe.create_outfit(db, "alice", name="bad", items=[make_item("tee", "top"), make_item("tee", "top")])
    assert "more than once" in exc.value.detail.lower()

    report = wardrobe.validate_outfit(db, "alice", [
        make_item("ring", "jewellery", slot="ring", side="left"),
        make_item("ring", "jewellery", slot="ring", side="right"),
    ])
    assert report["compatible"] is True

    report = wardrobe.validate_outfit(db, "alice", [
        make_item("ring", "jewellery", slot="ring"),
        make_item("ring", "jewellery", slot="ring"),
    ])
    assert report["compatible"] is False
    assert any("left/right" in error for error in report["errors"])

    report = wardrobe.validate_outfit(db, "alice", [make_item("tee", "top")])
    assert report["compatible"] is True
    assert any("footwear" in warning.lower() for warning in report["warnings"])

    with pytest.raises(FashionSystemError):
        wardrobe.validate_outfit(db, "alice", [
            {"item_id": "x", "name": "data:image/png;base64,AAAA"},
        ])


def test_outfit_ownership_gate(db_session):
    db = db_session
    report = wardrobe.validate_outfit(db, "alice", [make_item("mall:hat", "headwear")])
    assert report["compatible"] is False
    assert report["missing_ownership"][0]["item_id"] == "mall:hat"

    grant_item(db, "alice", "mall:hat", category="headwear")
    report = wardrobe.validate_outfit(db, "alice", [make_item("mall:hat", "headwear")])
    assert report["compatible"] is True
    assert report["missing_ownership"] == []


# ── Wardrobe search ─────────────────────────────────────────────────────


def test_wardrobe_search_filters_and_sorting(db_session):
    db = db_session
    grant_item(db, "alice", "mall:tee", category="top", colour="#ff0000", brand="Aster", price=100, rarity="rare")
    grant_item(db, "alice", "mall:gown", category="dress", colour="#00ff00", brand="Bloom", price=900, rarity="epic")
    grant_item(db, "alice", "mall:cap", category="headwear", colour="#0000ff", brand="Aster", price=50, rarity="common")
    db.add(database.WardrobeItemMeta(
        user_id="alice", item_id="mall:tee", favorite=True,
        tags=["summer"], occasions=["party"], seasons=["summer"],
    ))
    db.commit()

    assert wardrobe.search_wardrobe(db, "alice")["total"] == 3
    assert wardrobe.search_wardrobe(db, "alice", category="top")["total"] == 1
    assert wardrobe.search_wardrobe(db, "alice", colour="#00ff00")["items"][0]["item_id"] == "mall:gown"
    assert wardrobe.search_wardrobe(db, "alice", brand="ast")["total"] == 2
    assert wardrobe.search_wardrobe(db, "alice", min_price=80, max_price=500)["total"] == 1
    assert wardrobe.search_wardrobe(db, "alice", rarity="epic")["total"] == 1
    assert wardrobe.search_wardrobe(db, "alice", tag="summer")["total"] == 1
    assert wardrobe.search_wardrobe(db, "alice", occasion="party")["total"] == 1
    assert wardrobe.search_wardrobe(db, "alice", season="summer")["total"] == 1
    assert wardrobe.search_wardrobe(db, "alice", favorite=True)["total"] == 1
    assert wardrobe.search_wardrobe(db, "alice", query="gown")["total"] == 1

    facets = wardrobe.search_wardrobe(db, "alice")["facets"]
    assert facets["categories"]["top"] == 1
    assert facets["brands"]["Aster"] == 2

    descending = wardrobe.search_wardrobe(db, "alice", sort="price_desc")["items"]
    assert [entry["item_id"] for entry in descending] == ["mall:gown", "mall:tee", "mall:cap"]

    organised = wardrobe.organise_wardrobe(db, "alice")
    assert organised["total"] == 3
    assert set(organised["shelves"]) == {"top", "dress", "headwear"}
    assert organised["favorites"] == ["mall:tee"]


# ── Backup and recovery ─────────────────────────────────────────────────


def test_wardrobe_backup_and_restore(db_session):
    db = db_session
    make_account(db, "bob")
    fit = wardrobe.create_outfit(db, "alice", name="Daily", items=[make_item("tee", "top")])
    design = wardrobe.save_design(db, "alice", item_id="local-shirt", fields={"color": "#aabbcc"})
    wardrobe.update_body_profile(db, "alice", preset="tall")
    wardrobe.update_beauty_profile(db, "alice", {"hair": {"style": "bob"}})

    backup = wardrobe.backup_wardrobe(db, "alice")
    assert backup["schema"] == 1
    assert len(backup["outfits"]) == 1 and len(backup["designs"]) == 1

    assert wardrobe.restore_wardrobe(db, "alice", backup)["restored"] == {
        "outfits": 0, "items_meta": 0, "designs": 0, "design_versions": 0, "body": 0, "beauty": 0,
    }

    wardrobe.delete_outfit(db, "alice", fit["outfit_id"])
    restored = wardrobe.restore_wardrobe(db, "alice", backup)["restored"]
    assert restored["outfits"] == 1
    assert wardrobe.get_outfit(db, "alice", fit["outfit_id"])["name"] == "Daily"

    with pytest.raises(FashionSystemError) as exc:
        wardrobe.restore_wardrobe(db, "bob", backup)
    assert exc.value.status_code == 403
    assert design["design_id"]


# ── Design customisation ────────────────────────────────────────────────


def test_design_versions_duplicate_and_share(db_session):
    db = db_session
    make_account(db, "bob")
    design = wardrobe.save_design(
        db, "alice", item_id="local-shirt",
        fields={"color": "#112233", "material": "silk"}, name="Silk tee",
    )
    assert design["version"] == 1
    assert design["cost"] == wardrobe.customisation_cost({"color": "#112233", "material": "silk"})

    updated = wardrobe.save_design(
        db, "alice", item_id="local-shirt",
        fields={"color": "#445566"}, design_id=design["design_id"],
    )
    assert updated["version"] == 2
    assert updated["name"] == "Silk tee"
    assert updated["fields"] == {"color": "#445566"}

    versions = wardrobe.design_versions(db, "alice", design["design_id"])
    assert [entry["version"] for entry in versions] == [2, 1]

    restored = wardrobe.restore_design_version(db, "alice", design["design_id"], 1)
    assert restored["version"] == 3
    assert restored["fields"]["material"] == "silk"

    duplicate = wardrobe.duplicate_design(db, "alice", design["design_id"], name="Silk tee alt")
    assert duplicate["parent_design_id"] == design["design_id"]
    assert duplicate["name"] == "Silk tee alt"

    shared = wardrobe.share_design(db, "alice", design["design_id"], "bob")
    assert shared["design"]["shared"] is True
    assert wardrobe.list_designs(db, "bob")[0]["parent_design_id"] == design["design_id"]

    with pytest.raises(FashionSystemError):
        wardrobe.save_design(db, "alice", item_id="local-shirt", fields={"unknown": "x"})
    with pytest.raises(FashionSystemError):
        wardrobe.restore_design_version(db, "bob", design["design_id"], 1)


def test_customisation_ownership_and_warnings(db_session):
    db = db_session
    report = wardrobe.validate_customisation(db, "alice", "mall:custom", {"print": "floral", "embroidery": "crest"})
    assert report["valid"] is False
    assert report["owned"] is False
    assert any("own" in error.lower() for error in report["errors"])

    grant_item(db, "alice", "mall:custom", category="top")
    report = wardrobe.validate_customisation(db, "alice", "mall:custom", {"print": "floral", "embroidery": "crest"})
    assert report["valid"] is True
    assert report["cost"] > 20
    assert any("compete" in warning for warning in report["warnings"])

    unverified = wardrobe.validate_customisation(db, "alice", "local-item", {"logo": "aster"})
    assert unverified["owned"] is False
    assert any("verified" in warning for warning in unverified["warnings"])


# ── Body and fitting ───────────────────────────────────────────────────


def test_body_profile_presets_blending_and_fit(db_session):
    db = db_session
    profile = wardrobe.get_body_profile(db, "alice")
    assert profile["proportions"]["height_cm"] == 170.0
    assert profile["preset"] == "default"
    assert len(wardrobe.body_presets()) == len(wardrobe.BODY_PRESETS)

    updated = wardrobe.update_body_profile(db, "alice", preset="tall")
    assert updated["preset"] == "tall"
    assert updated["proportions"]["height_cm"] == 192.0
    assert updated["version"] == 1
    assert updated["shape"] in ("hourglass", "pear", "inverted_triangle", "apple", "rectangle")

    adjusted = wardrobe.update_body_profile(db, "alice", proportions={"waist": 1.2, "height_cm": 500})
    assert adjusted["proportions"]["waist"] == 1.2
    assert adjusted["proportions"]["height_cm"] == 230.0
    assert adjusted["version"] == 2

    with pytest.raises(FashionSystemError):
        wardrobe.update_body_profile(db, "alice", preset="impossible")

    blended = wardrobe.blend_bodies({"height_cm": 150}, {"height_cm": 190}, 0.5)
    assert blended["height_cm"] == 170.0
    assert wardrobe.blend_bodies({"height_cm": 150}, {"height_cm": 190}, 1.0)["height_cm"] == 190.0

    fit = wardrobe.fit_quality(db, "alice", {"category": "top", "size": "M"})
    assert 0 <= fit["score"] <= 100
    assert fit["physically_accurate"] is False
    assert "verdict" in fit and "suggested_size" in fit

    with pytest.raises(FashionSystemError):
        wardrobe.fit_quality(db, "alice", "not-a-garment")


# ── Beauty ─────────────────────────────────────────────────────────────


def test_beauty_profile_presets_and_salon(db_session):
    db = db_session
    profile = wardrobe.update_beauty_profile(db, "alice", {
        "hair": {"style": "bob", "color": "#112233"},
        "makeup": {"lipstick": "#aa0000"},
    })
    assert profile["hair"]["style"] == "bob"
    assert profile["makeup"]["lipstick"] == "#aa0000"
    assert profile["history"]

    with pytest.raises(FashionSystemError):
        wardrobe.update_beauty_profile(db, "alice", {"hair": {"color": "red"}})

    wardrobe.save_beauty_preset(db, "alice", "Evening")
    wardrobe.update_beauty_profile(db, "alice", {"hair": {"style": "pixie"}})
    applied = wardrobe.apply_beauty_preset(db, "alice", "Evening")
    assert applied["hair"]["style"] == "bob"

    salon = wardrobe.salon_service(db, "alice", "haircut", "curly", "#334455")
    assert salon["profile"]["hair"]["style"] == "curly"
    assert salon["profile"]["hair"]["color"] == "#334455"
    assert salon["suggested_price"] > 0

    with pytest.raises(FashionSystemError):
        wardrobe.apply_beauty_preset(db, "alice", "Missing")
    with pytest.raises(FashionSystemError):
        wardrobe.save_beauty_preset(db, "bob", "No profile")


# ── Rating ─────────────────────────────────────────────────────────────


def test_rating_is_transparent_and_multi_dimensional(db_session):
    complete = wardrobe.rate_outfit(
        [make_item("tee", "top"), make_item("jeans", "bottom"), make_item("loafers", "footwear")],
        {"occasion": "work"},
    )
    assert [dimension["key"] for dimension in complete["dimensions"]] == [
        "completeness", "colour_harmony", "silhouette", "proportion",
        "accessory_coordination", "material_coordination", "occasion_suitability",
        "seasonal_suitability", "personal_style", "theme_match", "originality",
    ]
    assert round(sum(dimension["weight"] for dimension in complete["dimensions"]), 6) == 1.0
    assert "price is not an input" in complete["bias_guards"]
    assert "rarity is not an input" in complete["bias_guards"]

    incomplete = wardrobe.rate_outfit([make_item("tee", "top")], {"occasion": "work"})
    assert incomplete["dimensions"][0]["score"] < complete["dimensions"][0]["score"]
    assert incomplete["total"] < complete["total"]

    repeated = wardrobe.rate_outfit(
        [make_item("a", "top", "#223344"), make_item("b", "bottom", "#223344")],
    )
    assert repeated["colour_notes"]

    harmony, notes = wardrobe.colour_harmony(["#ff0000", "#00ff00", "#0000ff"])
    assert 0 <= harmony <= 1 and notes


# ── Recommendations ───────────────────────────────────────────────────


def test_recommendations_use_owned_wardrobe(db_session):
    db = db_session
    assert wardrobe.recommend_outfits(db, "alice") == []

    grant_item(db, "alice", "mall:t1", category="top")
    grant_item(db, "alice", "mall:b1", category="bottom")
    grant_item(db, "alice", "mall:s1", category="footwear")
    recommendations = wardrobe.recommend_outfits(db, "alice", occasion="street")
    assert recommendations
    assert all(entry["rating"]["dimensions"] for entry in recommendations)
    assert recommendations == sorted(recommendations, key=lambda entry: entry["rating"]["total"], reverse=True)


def test_item_meta_is_writable_and_drives_filters(db_session):
    db = db_session
    grant_item(db, "alice", "mall:tee", category="top")

    with pytest.raises(FashionSystemError):
        wardrobe.update_item_meta(db, "alice", "mall:ghost", favorite=True)

    meta = wardrobe.update_item_meta(
        db, "alice", "mall:tee", favorite=True, tags=["summer"],
        occasions=["party"], seasons=["summer"], notes="Goes with everything",
    )
    assert meta["favorite"] is True
    assert meta["occasions"] == ["party"]
    assert meta["notes"] == "Goes with everything"
    assert wardrobe.search_wardrobe(db, "alice", favorite=True)["total"] == 1
    assert wardrobe.search_wardrobe(db, "alice", occasion="party")["total"] == 1

    with pytest.raises(FashionSystemError):
        wardrobe.update_item_meta(db, "alice", "mall:tee", occasions=["moon"])

    cleared = wardrobe.update_item_meta(db, "alice", "mall:tee", favorite=False, archived=True)
    assert cleared["favorite"] is False
    assert cleared["archived"] is True
    assert wardrobe.search_wardrobe(db, "alice")["total"] == 0


def test_jewellery_only_set_is_saved_and_listed_by_tag(db_session):
    make_account(db_session, "alice")
    grant_item(db_session, "alice", "velaris:neck-1", category="jewellery")
    grant_item(db_session, "alice", "velaris:ring-1", category="jewellery")

    outfit = wardrobe.create_outfit(
        db_session, "alice", name="Evening sparkle",
        items=[
            make_item("velaris:neck-1", "jewellery", slot="necklace"),
            make_item("velaris:ring-1", "jewellery", slot="ring"),
        ],
        tags=["jewellery-set"],
    )
    listed = wardrobe.list_outfits(db_session, "alice", tag="jewellery-set")
    assert [entry["outfit_id"] for entry in listed["outfits"]] == [outfit["outfit_id"]]
    assert {item["slot"] for item in listed["outfits"][0]["items"]} == {"necklace", "ring"}


def test_watch_is_a_single_jewellery_slot(db_session):
    make_account(db_session, "alice")
    grant_item(db_session, "alice", "velaris:watch-1", category="jewellery")
    grant_item(db_session, "alice", "velaris:watch-2", category="jewellery")

    one = wardrobe.validate_outfit(db_session, "alice", [
        make_item("velaris:watch-1", "jewellery", slot="watch"),
    ])
    assert one["errors"] == []
    assert one["layers"]["jewellery"] == ["velaris:watch-1"]

    two = wardrobe.validate_outfit(db_session, "alice", [
        make_item("velaris:watch-1", "jewellery", slot="watch"),
        make_item("velaris:watch-2", "jewellery", slot="watch"),
    ])
    assert any("one watch" in error.lower() or "watch item" in error.lower() for error in two["errors"])
