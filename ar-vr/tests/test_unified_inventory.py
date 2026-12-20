"""Unified inventory: canonical ownership + legacy compatibility adapter."""

from app.services import appearance_service, inventory_service
from app import database, mall


def _product():
    return next(iter(mall.PRODUCTS.values()))


def test_grant_is_idempotent_per_transaction(db_session):
    item = inventory_service.item_from_mall_product(_product(), quantity=1)
    item["transaction_id"] = "txn-1"

    first = inventory_service.grant(db_session, "u1", **item)
    second = inventory_service.grant(db_session, "u1", **item)
    db_session.commit()

    assert first.id == second.id
    rows = db_session.query(database.OwnedItems).filter_by(user_id="u1").all()
    assert len(rows) == 1
    assert rows[0].quantity == 1


def test_grant_requires_item_id(db_session):
    try:
        inventory_service.grant(db_session, "u1", item_id="", source="mall")
    except ValueError:
        pass
    else:  # pragma: no cover - explicit failure message
        raise AssertionError("an empty item_id must be rejected")


def test_mall_purchase_writes_one_owned_record(db_session):
    product = _product()
    result = mall.purchase(
        db_session,
        "buyer",
        product["storeId"],
        [{"product_id": product["id"], "qty": 2}],
        idempotency_key="checkout-1",
    )
    assert result["success"] is True

    rows = db_session.query(database.OwnedItems).filter_by(user_id="buyer").all()
    assert len(rows) == 1
    row = rows[0]
    assert row.item_id == f"mall:{product['id']}"
    assert row.quantity == 2
    assert row.transaction_id == f"mall:{result['order_id']}:{product['id']}"

    # Legacy ownership still written for compatibility.
    wallet = mall.get_wallet(db_session, "buyer")
    assert wallet["owned"][product["id"]] == 2

    # The new read projection agrees with the legacy projection.
    projection = inventory_service.mall_wardrobe_projection(db_session, "buyer")
    assert [p["item_id"] for p in projection] == [f"mall:{product['id']}"]


def test_replayed_purchase_does_not_duplicate_ownership(db_session):
    product = _product()
    for _ in range(2):
        mall.purchase(
            db_session,
            "replay-buyer",
            product["storeId"],
            [{"product_id": product["id"], "qty": 1}],
            idempotency_key="same-checkout",
        )

    rows = db_session.query(database.OwnedItems).filter_by(user_id="replay-buyer").all()
    assert len(rows) == 1


def test_assert_gateway_ownership_blocks_unowned_and_allows_owned(db_session):
    outfit = [{"slot": "top", "item_id": "mall:knit-1", "name": "Knit"}]
    try:
        inventory_service.assert_gateway_ownership(db_session, "wearer", outfit)
    except mall.MallError as error:
        assert error.reason == "item-not-owned"
    else:  # pragma: no cover - explicit failure message
        raise AssertionError("wearing an unowned gateway item must be refused")

    inventory_service.grant(
        db_session, "wearer",
        item_id="mall:knit-1", source="mall", kind="garment",
        name="Knit", quantity=1, transaction_id="owned-1",
    )
    db_session.commit()
    inventory_service.assert_gateway_ownership(db_session, "wearer", outfit)

    # WYA/custom ids remain permissive until that path migrates.
    inventory_service.assert_gateway_ownership(
        db_session, "wearer", [{"slot": "top", "item_id": "wya-1", "name": "Blouse"}],
    )


def test_wardrobe_projection_uses_unified_record_then_legacy_fallback(db_session):
    from app.routes.wardrobe import _mall_owned_wardrobe_items

    product = _product()
    db_session.add(database.MallWallets(
        user_id="legacy-read",
        credits=500,
        currency="ORV",
        stock=dict(mall.INITIAL_STOCK),
        owned={product["id"]: 1},
        version=1,
    ))
    db_session.commit()

    # No owned_items yet: the legacy fallback still serves the wardrobe.
    fallback = _mall_owned_wardrobe_items(db_session, "legacy-read")
    assert [item["item_id"] for item in fallback] == [f"mall:{product['id']}"]

    inventory_service.backfill_unified_inventory()
    unified = _mall_owned_wardrobe_items(db_session, "legacy-read")
    assert [item["item_id"] for item in unified] == [f"mall:{product['id']}"]


def test_backfill_copies_legacy_wallet_ownership(db_session):
    product = _product()
    wallet = database.MallWallets(
        user_id="legacy-user",
        credits=500,
        currency="ORV",
        stock=dict(mall.INITIAL_STOCK),
        owned={product["id"]: 3},
        version=1,
    )
    db_session.add(wallet)
    db_session.commit()
    assert db_session.query(database.OwnedItems).filter_by(user_id="legacy-user").count() == 0

    created = inventory_service.backfill_unified_inventory()
    assert created == 1

    rows = db_session.query(database.OwnedItems).filter_by(user_id="legacy-user").all()
    assert len(rows) == 1
    assert rows[0].item_id == f"mall:{product['id']}"
    assert rows[0].quantity == 3

    # Running again is safe.
    assert inventory_service.backfill_unified_inventory() == 0


def test_appearance_resolver_uses_canonical_records(db_session):
    db_session.add(database.AvatarProfiles(
        user_id="look-user", display_name="Rae", avatar_type="human",
        primary_color="#111111", secondary_color="#222222", model_spec=None,
    ))
    db_session.add(database.AvatarEquippedItems(
        user_id="look-user", slot="necklace", source="custom",
        item_id="custom-pendant", name="Pendant", category="necklace", detail={},
    ))
    db_session.add(database.AvatarEquippedItems(
        user_id="look-user", slot="top", source="mall",
        item_id="mall:knit-1", name="Knit", category="top", detail={},
    ))
    inventory_service.grant(
        db_session, "look-user",
        item_id="mall:knit-1", source="mall", kind="garment",
        name="Knit", quantity=1, transaction_id="look-owned-1",
    )
    db_session.commit()

    result = appearance_service.resolve_appearance(db_session, "look-user")
    assert result["avatar"]["display_name"] == "Rae"
    assert result["saved"] is True
    slots = result["slots"]
    assert slots["top"]["attachment"] == "torso"
    assert slots["top"]["ownership"] == "gateway"
    assert slots["top"]["owned"] is True
    assert slots["necklace"]["attachment"] == "neck"
    assert slots["necklace"]["ownership"] == "external"
    assert slots["necklace"]["owned"] is None


def test_wya_garment_mirror_is_idempotent_and_revocable(db_session):
    garment = {"item_id": "wya-garment-9", "name": "Linen Shirt", "image_url": "https://img/9"}
    first = inventory_service.record_wya_garment(
        db_session, "scan-user", garment,
        category="top", name="Linen Shirt", color="ivory", fabric="linen", commit=True,
    )
    second = inventory_service.record_wya_garment(
        db_session, "scan-user", garment,
        category="top", name="Linen Shirt", color="ivory", fabric="linen", commit=True,
    )
    assert first is not None and second is not None
    assert first.id == second.id
    rows = inventory_service.list_owned(db_session, "scan-user", kind="garment")
    assert [row["item_id"] for row in rows] == ["wya-garment-9"]
    assert rows[0]["source"] == "wya"

    removed = inventory_service.revoke_wya_item(db_session, "scan-user", "wya-garment-9")
    db_session.commit()
    assert removed == 1
    assert inventory_service.list_owned(db_session, "scan-user") == []


def test_thrift_purchase_mirror_uses_listing_identity(db_session):
    item = {"name": "Denim Jacket", "slot": "outer", "color": "indigo",
            "seller": "Nia", "condition": "good", "sustainability_score": 7}
    inventory_service.record_thrift_purchase(db_session, "thrift-user", "listing-7", item, commit=True)
    inventory_service.record_thrift_purchase(db_session, "thrift-user", "listing-7", item, commit=True)
    rows = inventory_service.list_owned(db_session, "thrift-user")
    assert len(rows) == 1
    assert rows[0]["item_id"] == "thrift:listing-7"
    assert rows[0]["source"] == "thrift"
    assert rows[0]["details"]["listing_id"] == "listing-7"


def test_marketplace_purchase_mirror_is_per_creation(db_session):
    from types import SimpleNamespace

    listing = SimpleNamespace(
        listing_id="listing-1", creation_id="creation-1", seller_id="maker",
        category="furniture", title="Sculpted Chair", price_credits=12,
        version=2, preview={"kind": "chair"},
    )
    inventory_service.record_marketplace_purchase(
        db_session, "buyer-1", SimpleNamespace(creation_id="creation-1"), listing,
    )
    inventory_service.record_marketplace_purchase(
        db_session, "buyer-1", SimpleNamespace(creation_id="creation-1"), listing,
    )
    db_session.commit()
    rows = inventory_service.list_owned(db_session, "buyer-1")
    assert len(rows) == 1
    assert rows[0]["item_id"] == "creation:creation-1"
    assert rows[0]["source"] == "creator"
    assert rows[0]["kind"] == "decoration"
    assert rows[0]["details"]["listing_id"] == "listing-1"


def test_backfill_mirrors_thrift_and_marketplace(db_session):
    db_session.add(database.ThriftPurchases(
        user_id="legacy-buyer", listing_id="old-listing",
        item={"name": "Coat", "slot": "outer", "color": "camel"}, price=10,
    ))
    db_session.add(database.MarketplaceListings(
        listing_id="old-list", creation_id="old-creation", seller_id="maker",
        category="home-designs", title="Lamp", price_credits=5, status="active",
    ))
    db_session.add(database.MarketplacePurchases(
        purchase_id="buy_old", listing_id="old-list", buyer_id="legacy-buyer",
        seller_id="maker", creation_id="old-creation", price_credits=5,
    ))
    db_session.commit()

    inventory_service.backfill_unified_inventory()
    db_session.expire_all()
    rows = {row["item_id"]: row for row in inventory_service.list_owned(db_session, "legacy-buyer")}
    assert rows["thrift:old-listing"]["source"] == "thrift"
    assert rows["creation:old-creation"]["source"] == "creator"
    assert rows["creation:old-creation"]["kind"] == "decoration"
    # Re-running the backfill creates no duplicates.
    inventory_service.backfill_unified_inventory()
    assert len(inventory_service.list_owned(db_session, "legacy-buyer")) == 2


def test_transfer_mall_item_moves_unified_ownership(db_session):
    product = _product()
    item_id = f"mall:{product['id']}"
    inventory_service.record_mall_purchase(db_session, "giver", "order-1", [(product, 2)])
    db_session.commit()

    row = inventory_service.transfer_mall_item(
        db_session, "giver", "receiver", product, 1,
        transaction_id="gift:gift-1", source="gift",
        details={"sender_id": "giver", "receiver_id": "receiver"},
    )
    db_session.commit()
    assert row is not None and row.source == "gift"
    assert inventory_service.quantity_of(db_session, "giver", item_id) == 1
    assert inventory_service.quantity_of(db_session, "receiver", item_id) == 1

    # Replaying the same transfer transaction does not move another copy.
    again = inventory_service.transfer_mall_item(
        db_session, "giver", "receiver", product, 1,
        transaction_id="gift:gift-1", source="gift",
    )
    db_session.commit()
    assert again is not None and again.id == row.id
    assert inventory_service.quantity_of(db_session, "giver", item_id) == 1
    assert inventory_service.quantity_of(db_session, "receiver", item_id) == 1

    # A plain debit beyond the unified balance changes nothing.
    assert inventory_service.debit(db_session, "giver", item_id, 5) is False
    assert inventory_service.quantity_of(db_session, "giver", item_id) == 1


def test_backfill_reconciles_mall_quantity_against_wallet(db_session):
    product = _product()
    item_id = f"mall:{product['id']}"
    db_session.add(database.MallWallets(
        user_id="reconcile-user", credits=500, currency="ORV",
        stock=dict(mall.INITIAL_STOCK), owned={product["id"]: 3}, version=4,
    ))
    inventory_service.grant(
        db_session, "reconcile-user", item_id=item_id, source="mall",
        kind="garment", name=product["name"], quantity=1,
        transaction_id="mall:partial-order:1", product=product,
    )
    db_session.commit()

    inventory_service.backfill_unified_inventory()
    db_session.expire_all()
    assert inventory_service.quantity_of(db_session, "reconcile-user", item_id) == 3
    assert inventory_service.backfill_unified_inventory() == 0

    # If the wallet later says the user holds none (a pre-mirror gift), the
    # reconciliation debits the phantom unified copy away.
    wallet = db_session.query(database.MallWallets).filter_by(user_id="reconcile-user").one()
    wallet.owned = {}
    wallet.version = 5
    db_session.commit()
    inventory_service.backfill_unified_inventory()
    db_session.expire_all()
    assert inventory_service.quantity_of(db_session, "reconcile-user", item_id) == 0


def test_reward_unlock_mirror_is_idempotent(db_session):
    first = inventory_service.record_reward_unlock(
        db_session, "reward-user", "furniture:amber-floor-lamp",
        unlock_kind="furniture", label="Amber floor lamp",
        transaction_id="reward:mission:m1:furniture:amber-floor-lamp", commit=True,
    )
    second = inventory_service.record_reward_unlock(
        db_session, "reward-user", "furniture:amber-floor-lamp",
        unlock_kind="furniture", label="Amber floor lamp",
        transaction_id="reward:mission:m1:furniture:amber-floor-lamp", commit=True,
    )
    assert first is not None and second is not None and first.id == second.id
    rows = inventory_service.list_owned(db_session, "reward-user")
    assert len(rows) == 1
    assert rows[0]["source"] == "reward"
    assert rows[0]["kind"] == "decoration"


def test_progression_rewards_mirror_cosmetics_and_blueprints(db_session):
    from app.services import progression_service

    progression_service.grant_rewards(
        db_session, "progression-user",
        cosmetics=["lamp-warm-amber"], blueprints=["atelier-pedestal"],
    )
    db_session.commit()
    progression_service.grant_rewards(
        db_session, "progression-user",
        cosmetics=["lamp-warm-amber"], blueprints=["atelier-pedestal"],
    )
    db_session.commit()
    rows = {row["item_id"]: row for row in inventory_service.list_owned(db_session, "progression-user")}
    assert rows["cosmetic:lamp-warm-amber"]["kind"] == "accessory"
    assert rows["blueprint:atelier-pedestal"]["source"] == "reward"
    assert len(rows) == 2


def test_backfill_mirrors_reward_unlocks(db_session):
    db_session.add(database.GameUnlock(
        user_id="legacy-reward", unlock_key="item:summer-scarf",
        unlock_kind="item", label="Summer scarf", source="mission:m2",
    ))
    db_session.add(database.MasteryProgress(
        user_id="legacy-reward", unlocked_cosmetics=["old-mark"],
        unlocked_blueprints=["old-plan"],
    ))
    db_session.commit()

    inventory_service.backfill_unified_inventory()
    db_session.expire_all()
    rows = {row["item_id"]: row for row in inventory_service.list_owned(db_session, "legacy-reward")}
    assert rows["item:summer-scarf"]["source"] == "reward"
    assert rows["cosmetic:old-mark"]["kind"] == "accessory"
    assert rows["blueprint:old-plan"]["kind"] == "item"
    inventory_service.backfill_unified_inventory()
    assert len(inventory_service.list_owned(db_session, "legacy-reward")) == 3


def test_grant_race_preserves_caller_uncommitted_work(db_session, monkeypatch):
    """A lost insert race returns the winner without rolling back the
    caller's own pending writes (savepoint, not session rollback)."""
    inventory_service.grant(
        db_session, "race-user", item_id="mall:race-1", source="mall",
        kind="garment", name="Race", quantity=1, transaction_id="race-1", commit=True,
    )
    # The caller's own uncommitted work in the same transaction.
    db_session.add(database.OwnedItems(
        user_id="race-user", item_id="other:1", kind="item", source="reward",
        name="Other", quantity=1, transaction_id="caller-1",
    ))
    real_find = inventory_service.find_by_transaction
    calls = {"n": 0}

    def blind_first(db, user_id, transaction_id, item_id):
        calls["n"] += 1
        return None if calls["n"] == 1 else real_find(db, user_id, transaction_id, item_id)

    monkeypatch.setattr(inventory_service, "find_by_transaction", blind_first)
    row = inventory_service.grant(
        db_session, "race-user", item_id="mall:race-1", source="mall",
        kind="garment", name="Race", quantity=1, transaction_id="race-1",
    )
    monkeypatch.undo()
    db_session.commit()
    assert row.item_id == "mall:race-1"
    assert inventory_service.owns(db_session, "race-user", "other:1")
    winners = db_session.query(database.OwnedItems).filter_by(
        user_id="race-user", transaction_id="race-1",
    ).all()
    assert len(winners) == 1


def test_assert_gateway_ownership_gates_prefixed_and_catalogue_refs(db_session):
    product = _product()

    def blocked(outfit):
        try:
            inventory_service.assert_gateway_ownership(db_session, "gate-user", outfit)
        except mall.MallError as error:
            assert error.reason == "item-not-owned"
            return
        raise AssertionError(f"unowned gateway reference must be refused: {outfit}")

    # Prefixed unified ids from every adapter are gated.
    blocked([{"slot": "outer", "item_id": "thrift:listing-9", "name": "Coat"}])
    blocked([{"slot": "top", "item_id": "creation:c1", "name": "Piece"}])
    blocked([{"slot": "bag", "item_id": "cosmetic:garden-scarf", "name": "Scarf"}])
    # Bare catalogue product id and metadata product_id resolve to mall:{id}.
    blocked([{"slot": "bag", "item_id": product["id"], "name": product["name"]}])
    blocked([{"slot": "bag", "item_id": "custom-1", "name": "Bag",
              "metadata": {"product_id": product["id"]}}])

    inventory_service.record_thrift_purchase(
        db_session, "gate-user", "listing-9",
        {"name": "Coat", "slot": "outer"}, commit=True,
    )
    inventory_service.assert_gateway_ownership(
        db_session, "gate-user",
        [{"slot": "outer", "item_id": "thrift:listing-9", "name": "Coat"}],
    )
    # Bare WYA/custom ids remain permissive (no gateway ownership claim).
    inventory_service.assert_gateway_ownership(
        db_session, "gate-user",
        [{"slot": "top", "item_id": "wya-1", "name": "Blouse"}],
    )


def test_award_xp_mirrors_threshold_cosmetics(db_session):
    from app.services import progression_service

    result = progression_service.award_xp(
        db_session, "xp-user", "architect", 25, "test-event",
        dedupe_key="xp-test-1",
    )
    db_session.commit()
    assert "lamp-warm-amber" in result["new_cosmetics"]
    assert inventory_service.owns(db_session, "xp-user", "cosmetic:lamp-warm-amber")

    # Replaying the same XP event grants nothing twice.
    replay = progression_service.award_xp(
        db_session, "xp-user", "architect", 25, "test-event",
        dedupe_key="xp-test-1",
    )
    db_session.commit()
    assert replay["replayed"] is True
    rows = db_session.query(database.OwnedItems).filter_by(
        user_id="xp-user", item_id="cosmetic:lamp-warm-amber",
    ).all()
    assert len(rows) == 1


def test_appearance_resolver_reports_prefixed_and_mirrored_ownership(db_session):
    db_session.add_all([
        database.AvatarEquippedItems(
            user_id="resolver-user", slot="outer", source="thrift",
            item_id="thrift:old-coat", name="Coat", category="outer", detail={},
        ),
        database.AvatarEquippedItems(
            user_id="resolver-user", slot="bag", source="reward",
            item_id="cosmetic:garden-scarf", name="Scarf", category="bag", detail={},
        ),
        database.AvatarEquippedItems(
            user_id="resolver-user", slot="top", source="wya",
            item_id="wya-scan-1", name="Scanned top", category="top", detail={},
        ),
    ])
    inventory_service.record_thrift_purchase(
        db_session, "resolver-user", "old-coat",
        {"name": "Coat", "slot": "outer"}, commit=True,
    )
    inventory_service.record_wya_garment(
        db_session, "resolver-user", {"item_id": "wya-scan-1", "name": "Scanned top"},
        category="top", commit=True,
    )

    result = appearance_service.resolve_appearance(db_session, "resolver-user")
    slots = result["slots"]
    assert slots["outer"]["ownership"] == "gateway"
    assert slots["outer"]["owned"] is True
    assert slots["bag"]["ownership"] == "gateway"
    assert slots["bag"]["owned"] is False
    assert slots["top"]["ownership"] == "gateway"
    assert slots["top"]["owned"] is True


def test_presence_avatar_projects_canonical_appearance(db_session):
    db_session.add(database.AvatarProfiles(
        user_id="presence-user", display_name="Pres", avatar_type="elf",
        primary_color="#112233", secondary_color="#445566", model_spec=None,
    ))
    db_session.add_all([
        database.AvatarEquippedItems(
            user_id="presence-user", slot="top", source="wya",
            item_id="wya-tee", name="Tee", category="top", color="#ff0000",
            preview_url="https://example.test/tee.png", detail={"fabric": "cotton"},
        ),
        database.AvatarEquippedItems(
            user_id="presence-user", slot="necklace", source="mall",
            item_id="mall:unowned-necklace", name="Necklace", category="necklace", detail={},
        ),
    ])
    db_session.commit()

    avatar = appearance_service.presence_avatar(db_session, "presence-user")
    assert avatar["type"] == "elf"
    assert avatar["primary"] == 0x112233
    assert avatar["secondary"] == 0x445566
    # The unowned gateway necklace is never rendered remotely.
    assert [piece["name"] for piece in avatar["outfit"]] == ["Tee"]
    assert avatar["outfit"][0]["kind"] == "top"
    assert avatar["outfit"][0]["slot"] == "top"
    assert avatar["outfit"][0]["fabric"] == "cotton"


def test_transfer_partial_unified_quantity_never_mints(db_session):
    """Sender unified=2, transfer=5, no wallet backing: refused outright —
    the old partial-debit/full-grant path minted 3 units here."""
    import pytest

    product = _product()
    item_id = f"mall:{product['id']}"
    inventory_service.record_mall_purchase(db_session, "mint-giver", "order-1", [(product, 2)])
    db_session.commit()

    with pytest.raises(mall.MallError) as caught:
        inventory_service.transfer_mall_item(
            db_session, "mint-giver", "mint-receiver", product, 5,
            transaction_id="gift:mint-1", source="gift",
        )
    db_session.rollback()
    assert caught.value.reason == "insufficient-owned"
    assert inventory_service.quantity_of(db_session, "mint-giver", item_id) == 2
    assert inventory_service.quantity_of(db_session, "mint-receiver", item_id) == 0


def test_transfer_reconciles_sender_from_wallet_before_exact_debit(db_session):
    """Wallet holds 5, unified only 2 (mirror lag): the shortfall is mirrored
    to the sender first, then exactly 5 move — totals stay consistent."""
    product = _product()
    item_id = f"mall:{product['id']}"
    inventory_service.record_mall_purchase(db_session, "lag-giver", "order-1", [(product, 2)])
    db_session.commit()

    inventory_service.transfer_mall_item(
        db_session, "lag-giver", "lag-receiver", product, 5,
        transaction_id="gift:lag-1", source="gift", sender_available=5,
    )
    db_session.commit()
    assert inventory_service.quantity_of(db_session, "lag-giver", item_id) == 0
    assert inventory_service.quantity_of(db_session, "lag-receiver", item_id) == 5


def test_transfer_to_self_is_refused(db_session):
    import pytest

    product = _product()
    inventory_service.record_mall_purchase(db_session, "solo", "order-1", [(product, 1)])
    db_session.commit()

    with pytest.raises(mall.MallError) as caught:
        inventory_service.transfer_mall_item(
            db_session, "solo", "solo", product, 1,
            transaction_id="gift:self-1", source="gift", sender_available=1,
        )
    db_session.rollback()
    assert caught.value.reason == "self-transfer"
    assert inventory_service.quantity_of(db_session, "solo", f"mall:{product['id']}") == 1


def test_reconciliation_report_flags_drift_and_unknown_products(db_session):
    product = _product()
    db_session.add(database.MallWallets(
        user_id="audit-user", credits=500, currency="ORV",
        stock=dict(mall.INITIAL_STOCK), owned={product["id"]: 3}, version=2,
    ))
    inventory_service.grant(
        db_session, "audit-user", item_id=f"mall:{product['id']}", source="mall",
        kind="garment", name=product["name"], quantity=1,
        transaction_id="mall:partial:1", product=product,
    )
    inventory_service.grant(
        db_session, "audit-user", item_id="mall:ghost-product", source="mall",
        kind="garment", name="Ghost", quantity=1, transaction_id="mall:ghost:1",
    )
    db_session.commit()

    report = inventory_service.reconciliation_report(db_session, "audit-user")
    assert report["ok"] is False
    kinds = {(d["kind"], d["item_id"]) for d in report["discrepancies"]}
    assert ("mall-quantity-mismatch", f"mall:{product['id']}") in kinds
    assert ("unknown-product", "mall:ghost-product") in kinds

    inventory_service.backfill_unified_inventory()
    db_session.expire_all()
    after = inventory_service.reconciliation_report(db_session, "audit-user")
    assert ("mall-quantity-mismatch", f"mall:{product['id']}") not in {
        (d["kind"], d["item_id"]) for d in after["discrepancies"]
    }


def test_appearance_version_changes_with_equipment(db_session):
    db_session.add(database.AvatarProfiles(
        user_id="version-user", display_name="Vee", avatar_type="human",
        primary_color="#111111", secondary_color="#222222", model_spec=None,
    ))
    db_session.add(database.AvatarEquippedItems(
        user_id="version-user", slot="top", source="custom",
        item_id="tee-1", name="Tee", category="top", detail={},
    ))
    db_session.commit()

    first = appearance_service.resolve_appearance(db_session, "version-user")
    again = appearance_service.resolve_appearance(db_session, "version-user")
    assert first["version"] and first["version"] == again["version"]

    db_session.add(database.AvatarEquippedItems(
        user_id="version-user", slot="shoes", source="custom",
        item_id="shoes-1", name="Shoes", category="shoes", detail={},
    ))
    db_session.commit()
    changed = appearance_service.resolve_appearance(db_session, "version-user")
    assert changed["version"] != first["version"]


def test_backfill_seeds_crafting_hotbar_quantities(db_session):
    db_session.add(database.InventoryStates(
        user_id="hotbar-user",
        slots=[
            {"id": "resource-wood", "label": "Forest wood", "icon": "x", "category": "materials", "quantity": 3, "placeable": False, "source": "gathered", "metadata": {}},
            {"id": "rug", "label": "Woven rug", "icon": "x", "category": "decoration", "quantity": 2, "placeable": True, "source": "crafted", "metadata": {}},
            {"id": "not-a-catalog-item", "quantity": 9},
            None,
        ],
        storage=[{"id": "resource-wood", "quantity": 1}],
    ))
    db_session.commit()

    inventory_service.backfill_unified_inventory()
    db_session.expire_all()
    rows = {row["item_id"]: row for row in inventory_service.list_owned(db_session, "hotbar-user")}
    assert rows["resource-wood"]["quantity"] == 4
    assert rows["resource-wood"]["source"] == "gathered"
    assert rows["rug"]["quantity"] == 2
    assert rows["rug"]["source"] == "craft"
    assert "not-a-catalog-item" not in rows

    inventory_service.backfill_unified_inventory()
    assert len(inventory_service.list_owned(db_session, "hotbar-user")) == 2


def test_sync_wya_wardrobe_upserts_updates_and_revokes(db_session):
    items = [
        {"item_id": "wya-1", "name": "Silk Blouse", "category": "top", "color": "ivory", "fabric": "silk"},
        {"garment_id": "wya-2", "name": "Gold Ring", "category": "ring", "color": "gold"},
    ]
    result = inventory_service.sync_wya_wardrobe(db_session, "wya-sync", items)
    db_session.commit()
    assert result == {"seen": 2, "upserted": 2, "removed": 0}
    rows = {row["item_id"]: row for row in inventory_service.list_owned(db_session, "wya-sync")}
    assert rows["wya-1"]["kind"] == "garment"
    assert rows["wya-2"]["kind"] == "jewellery"

    # An edit in WYA is picked up; a deletion is revoked; other sources stay.
    inventory_service.grant(
        db_session, "wya-sync", item_id="mall:keep-1", source="mall",
        kind="garment", name="Keep", transaction_id="keep-1",
    )
    result = inventory_service.sync_wya_wardrobe(db_session, "wya-sync", [
        {"item_id": "wya-1", "name": "Ivory Silk Blouse", "category": "top", "color": "cream"},
    ])
    db_session.commit()
    assert result["removed"] == 1
    rows = {row["item_id"]: row for row in inventory_service.list_owned(db_session, "wya-sync")}
    assert rows["wya-1"]["name"] == "Ivory Silk Blouse"
    assert rows["wya-1"]["appearance"]["color"] == "cream"
    assert "wya-2" not in rows
    assert rows["mall:keep-1"]["name"] == "Keep"


def test_reconcile_without_live_wardrobe_never_fakes_success(db_session):
    inventory_service._record_sync_job(
        db_session, "reconcile-user", service="wya", job_type="wardrobe_sync",
        details={"error": "downstream outage"},
    )
    db_session.commit()

    result = inventory_service.reconcile_sync_jobs(db_session, "reconcile-user")
    db_session.commit()

    assert result == {"total": 1, "succeeded": 0, "still_failed": 1}
    assert len(inventory_service.get_pending_sync_jobs(db_session, "reconcile-user")) == 1


def test_reconcile_with_live_wardrobe_syncs_and_resolves_job(db_session):
    inventory_service._record_sync_job(
        db_session, "reconcile-user", service="wya", job_type="wardrobe_sync",
        details={"error": "downstream outage"},
    )
    db_session.commit()

    live = [{"item_id": "wya-live-1", "name": "Live Coat", "category": "outerwear"}]
    result = inventory_service.reconcile_sync_jobs(
        db_session, "reconcile-user", wya_wardrobe=live,
    )
    db_session.commit()

    assert result == {"total": 1, "succeeded": 1, "still_failed": 0}
    assert inventory_service.get_pending_sync_jobs(db_session, "reconcile-user") == []
    assert inventory_service.owns(db_session, "reconcile-user", "wya-live-1")


def test_record_sync_job_honours_status_and_resolve_clears_failures(db_session):
    inventory_service._record_sync_job(
        db_session, "status-user", service="wya", job_type="wardrobe_sync",
    )
    inventory_service._record_sync_job(
        db_session, "status-user", service="wya", job_type="wardrobe_sync",
        status="succeeded", details={"note": "explicit"},
    )
    db_session.commit()

    pending = inventory_service.get_pending_sync_jobs(db_session, "status-user")
    assert len(pending) == 1

    resolved = inventory_service.resolve_sync_jobs(
        db_session, "status-user", service="wya", job_type="wardrobe_sync",
    )
    db_session.commit()
    assert resolved == 1
    assert inventory_service.get_pending_sync_jobs(db_session, "status-user") == []


def test_tryon_item_identity_is_canonical_for_long_data_urls(db_session):
    import base64

    from app.routes import tryon as routes_tryon

    data_a = "data:image/png;base64," + base64.b64encode(b"a" * 400).decode()
    data_b = "data:image/png;base64," + base64.b64encode(b"b" * 400).decode()
    body_a = routes_tryon.TryOnBody(garment_image_url=data_a, category="top")
    body_b = routes_tryon.TryOnBody(garment_image_url=data_b, category="top")
    payload_a = routes_tryon._tryon_garment_payload(body_a)
    payload_b = routes_tryon._tryon_garment_payload(body_b)

    assert payload_a["item_id"] != payload_b["item_id"]
    assert len(payload_a["item_id"]) <= 255
    assert payload_a["item_id"].startswith("tryon:")
    assert payload_a["name"] == "TryOn top garment"

    # Short asset references keep their readable identity.
    short = routes_tryon._tryon_garment_payload(
        routes_tryon.TryOnBody(garment_image_url="/static/g.png", category="top")
    )
    assert short["item_id"] == "tryon:/static/g.png"

    row_a = inventory_service.record_tryon_garment(
        db_session, "tryon-owner", payload_a, category="top",
    )
    row_b = inventory_service.record_tryon_garment(
        db_session, "tryon-owner", payload_b, category="top",
    )
    db_session.commit()
    assert row_a is not None and row_b is not None and row_a.id != row_b.id
    assert len(inventory_service.list_owned(db_session, "tryon-owner", kind="garment")) == 2
