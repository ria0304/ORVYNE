from app.fashion import culture as fashion_culture
from app.npc.friendship import PERSONAS


def test_every_npc_has_a_stable_style_identity():
    for npc_id in PERSONAS:
        first = fashion_culture.npc_style_identity(npc_id)
        second = fashion_culture.npc_style_identity(npc_id)
        assert first == second
        assert first["npc_id"] == npc_id
        assert first["style_label"]
        assert len(first["signature_palette"]) == 3
        assert first["signature_occasion"]


def test_unknown_npc_is_rejected():
    try:
        fashion_culture.npc_style_identity("nobody")
    except KeyError:
        pass
    else:
        raise AssertionError("unknown NPC should raise KeyError")


def test_trend_view_affinity_follows_tag_overlap():
    for npc_id in PERSONAS:
        identity = fashion_culture.npc_style_identity(npc_id)
        for day_index in (0, 7, 14, 21, 28):
            view = fashion_culture.npc_trend_view(npc_id, day_index)
            trend_tags = set(view["trend"]["tags"])
            overlap = len(trend_tags & set(identity["signature_tags"]))
            assert view["affinity"] == min(100, 30 + overlap * 35)
            if view["affinity"] >= 65:
                assert view["stance"] == "setting the trend"
            elif view["affinity"] >= 45:
                assert view["stance"] == "following along"
            else:
                assert view["stance"] == "sitting this one out"
            assert view["comment"].startswith(identity["name"])


def test_culture_snapshot_partitions_every_npc_and_is_deterministic():
    snapshot = fashion_culture.culture_snapshot(14)
    assert snapshot == fashion_culture.culture_snapshot(14)
    names = [view["name"] for view in snapshot["npcs"]]
    assert len(names) == len(PERSONAS)
    grouped = snapshot["leaders"] + snapshot["following"] + snapshot["sitting_out"]
    assert sorted(grouped) == sorted(names)
    assert snapshot["dominant_style"]
    assert snapshot["trend"]["week_index"] == 2
