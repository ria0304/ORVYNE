"""CRDT merge system for concurrent collaborative home building.

The old implementation merged two complete states with LWW and simply kept
items that existed only in the older state.  Because a deletion in the newer
state is indistinguishable from "this side never had the item", deleted
furniture and rooms were silently resurrected.

This module implements a proper three-way merge (base, local, remote) with
per-item causal metadata and deletion tombstones:

* Rooms, furniture, floors and vertical links are keyed collections merged
  item-by-item.  Additions, edits and deletions carry a logical version
  (the state revision where they happened) and an actor id.  Concurrent
  conflicts are resolved by LWW on ``(version, actor)``; exact ties are broken
  deterministically from canonical content, with tombstones winning ties so a
  deletion is never accidentally undone.
* Deletions are persisted as tombstones in the state metadata (``crdt_meta``).
  Repeated merges of an old snapshot therefore keep the deletion instead of
  resurrecting the item.
* Scalar properties and keyed maps use three-way LWW.  Callers that want the
  legacy 409-on-conflict HTTP behaviour can inspect the returned ``conflicts``
  list (same field changed differently on both sides).
* ``merge_home_states`` keeps the original two-state signature: the second
  state is the newer complete snapshot, so items absent from it are treated
  as deletions rather than resurrected from the older base.
"""

from __future__ import annotations

import json
from typing import Any, Callable, Dict, List, Optional, Tuple

CRDT_META_KEY = "crdt_meta"
Record = Dict[str, Any]
Candidate = Tuple[Record, Optional[Dict[str, Any]]]

_MISSING = object()


def _content_key(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def _room_key(room: Dict[str, Any]) -> str:
    room_id = room.get("id", "")
    floor_id = room.get("floor_id") or room.get("floorId") or "floor-0"
    return f"{room_id}@{floor_id}"


def _furniture_key(furn: Dict[str, Any]) -> str:
    return str(furn.get("id") or "")


def _item_id(item: Dict[str, Any]) -> str:
    return str(item.get("id") or "")


def _normalise_record(raw: Any) -> Optional[Record]:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return {"version": int(raw), "by": "", "deleted": False}
    if not isinstance(raw, dict):
        return None
    raw_version = raw.get("version")
    if raw_version is None:
        return None
    try:
        version = int(raw_version)
    except (TypeError, ValueError):
        return None
    record: Record = {
        "version": version,
        "by": str(raw.get("by") or ""),
        "deleted": bool(raw.get("deleted")),
    }
    content_hash = raw.get("hash")
    if isinstance(content_hash, str) and content_hash:
        record["hash"] = content_hash
    return record


def _collection_meta(meta: Any, name: str) -> Dict[str, Record]:
    if not isinstance(meta, dict):
        return {}
    raw = meta.get(name)
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, Record] = {}
    for key, value in raw.items():
        record = _normalise_record(value)
        if record is not None:
            out[str(key)] = record
    return out


def _empty_meta() -> Dict[str, Any]:
    return {
        "clock": 0,
        "rooms": {},
        "furniture": {},
        "floors": {},
        "vertical_links": {},
    }


def _record_rank(record: Record, item: Optional[Dict[str, Any]]) -> Tuple[int, str, int, str]:
    """Total order for concurrent candidates (higher wins).

    Tombstones beat present items on an exact version+actor tie so deletions
    are never lost to a deterministic tie-break.
    """

    deleted = bool(record.get("deleted"))
    return (
        int(record.get("version") or 0),
        str(record.get("by") or ""),
        1 if deleted else 0,
        "" if deleted or item is None else _content_key(item),
    )


def _base_record(
    item: Optional[Dict[str, Any]],
    raw: Optional[Record],
    base_revision: int,
) -> Optional[Record]:
    """Trust content over stale metadata when the two disagree."""

    if item is not None:
        if (
            raw is not None
            and not raw.get("deleted")
            and raw.get("hash") in (None, _content_key(item))
        ):
            return {
                "version": int(raw.get("version") or base_revision),
                "by": str(raw.get("by") or ""),
                "deleted": False,
                "hash": _content_key(item),
            }
        return {
            "version": base_revision,
            "by": "",
            "deleted": False,
            "hash": _content_key(item),
        }
    if raw is not None and raw.get("deleted"):
        return dict(raw)
    return None


def _side_candidates(
    base_map: Dict[str, Dict[str, Any]],
    side_map: Dict[str, Dict[str, Any]],
    base_meta: Dict[str, Record],
    side_meta: Dict[str, Record],
    *,
    base_revision: int,
    side_revision: int,
    actor: str,
) -> Dict[str, Candidate]:
    ids = set(base_map) | set(side_map) | set(base_meta) | set(side_meta)
    out: Dict[str, Candidate] = {}
    for key in ids:
        base_item = base_map.get(key)
        side_item = side_map.get(key)
        base_record = _base_record(base_item, base_meta.get(key), base_revision)
        side_record = side_meta.get(key)

        if side_item is not None:
            side_hash = _content_key(side_item)
            unchanged = base_item is not None and side_item == base_item
            if unchanged:
                if side_record is not None and side_record.get("deleted"):
                    # Content says present; previous metadata is stale.
                    record = {
                        "version": side_revision,
                        "by": actor,
                        "deleted": False,
                        "hash": side_hash,
                    }
                elif (
                    side_record is not None
                    and not side_record.get("deleted")
                    and side_record.get("hash") == side_hash
                ):
                    record = dict(side_record)
                elif base_record is not None:
                    record = dict(base_record)
                else:
                    record = {
                        "version": side_revision,
                        "by": actor,
                        "deleted": False,
                        "hash": side_hash,
                    }
            elif (
                side_record is not None
                and not side_record.get("deleted")
                and side_record.get("hash") == side_hash
                and int(side_record.get("version") or 0) > base_revision
            ):
                # A previously merged/edited item carries its original version.
                record = dict(side_record)
            else:
                # New addition or edit relative to the base snapshot.
                record = {
                    "version": side_revision,
                    "by": actor,
                    "deleted": False,
                    "hash": side_hash,
                }
            out[key] = (record, side_item)
        else:
            if base_item is not None:
                out[key] = (
                    {"version": side_revision, "by": actor, "deleted": True},
                    None,
                )
            elif base_record is not None and base_record.get("deleted"):
                out[key] = (dict(base_record), None)
            elif side_record is not None and side_record.get("deleted"):
                out[key] = (dict(side_record), None)
    return out


def _merge_collection(
    base_items: Any,
    local_items: Any,
    remote_items: Any,
    *,
    key_fn: Callable[[Dict[str, Any]], str],
    collection: str,
    base_revision: int,
    local_revision: int,
    remote_revision: int,
    local_actor: str,
    remote_actor: str,
    base_meta: Dict[str, Any],
    local_meta: Dict[str, Any],
    remote_meta: Dict[str, Any],
    sort_key: Callable[[Dict[str, Any]], Any],
) -> Tuple[List[Dict[str, Any]], Dict[str, Record]]:
    base_map = {
        key_fn(item): item
        for item in (base_items or [])
        if isinstance(item, dict) and key_fn(item)
    }
    local_map = {
        key_fn(item): item
        for item in (local_items or [])
        if isinstance(item, dict) and key_fn(item)
    }
    remote_map = {
        key_fn(item): item
        for item in (remote_items or [])
        if isinstance(item, dict) and key_fn(item)
    }

    base_records = _collection_meta(base_meta, collection)
    local_records = _collection_meta(local_meta, collection)
    remote_records = _collection_meta(remote_meta, collection)

    local_candidates = _side_candidates(
        base_map,
        local_map,
        base_records,
        local_records,
        base_revision=base_revision,
        side_revision=local_revision,
        actor=local_actor,
    )
    remote_candidates = _side_candidates(
        base_map,
        remote_map,
        base_records,
        remote_records,
        base_revision=base_revision,
        side_revision=remote_revision,
        actor=remote_actor,
    )

    merged_items: List[Dict[str, Any]] = []
    merged_meta: Dict[str, Record] = {}
    for key in sorted(set(local_candidates) | set(remote_candidates)):
        local_candidate = local_candidates.get(key)
        remote_candidate = remote_candidates.get(key)
        if local_candidate is None:
            winner = remote_candidate
        elif remote_candidate is None:
            winner = local_candidate
        else:
            local_rank = _record_rank(local_candidate[0], local_candidate[1])
            remote_rank = _record_rank(remote_candidate[0], remote_candidate[1])
            winner = local_candidate if local_rank >= remote_rank else remote_candidate
        assert winner is not None
        record, item = winner
        if item is not None and not record.get("deleted"):
            merged_items.append(item)
            merged_meta[key] = {
                "version": int(record.get("version") or 0),
                "by": str(record.get("by") or ""),
                "deleted": False,
                "hash": _content_key(item),
            }
        else:
            merged_meta[key] = {
                "version": int(record.get("version") or 0),
                "by": str(record.get("by") or ""),
                "deleted": True,
            }

    merged_items.sort(key=sort_key)
    return merged_items, merged_meta


def _merge_value(
    base_value: Any,
    local_value: Any,
    remote_value: Any,
    *,
    base_revision: int,
    local_revision: int,
    remote_revision: int,
    local_actor: str,
    remote_actor: str,
) -> Tuple[Any, bool]:
    if local_value == remote_value:
        return local_value, False
    if local_value == base_value:
        return remote_value, False
    if remote_value == base_value:
        return local_value, False
    local_rank = (local_revision, local_actor, _content_key(local_value))
    remote_rank = (remote_revision, remote_actor, _content_key(remote_value))
    merged = local_value if local_rank >= remote_rank else remote_value
    return merged, True


def _merge_map(
    base_value: Any,
    local_value: Any,
    remote_value: Any,
    *,
    base_revision: int,
    local_revision: int,
    remote_revision: int,
    local_actor: str,
    remote_actor: str,
    field: str,
    conflicts: List[str],
) -> Dict[str, Any]:
    base_map = dict(base_value or {}) if isinstance(base_value, dict) else {}
    local_map = dict(local_value or {}) if isinstance(local_value, dict) else {}
    remote_map = dict(remote_value or {}) if isinstance(remote_value, dict) else {}
    merged: Dict[str, Any] = {}
    for key in sorted(set(base_map) | set(local_map) | set(remote_map)):
        base_item = base_map.get(key, _MISSING)
        local_item = local_map.get(key, _MISSING)
        remote_item = remote_map.get(key, _MISSING)
        if local_item == remote_item:
            value = local_item
        elif local_item == base_item:
            value = remote_item
        elif remote_item == base_item:
            value = local_item
        else:
            value, conflict = _merge_value(
                base_item,
                local_item,
                remote_item,
                base_revision=base_revision,
                local_revision=local_revision,
                remote_revision=remote_revision,
                local_actor=local_actor,
                remote_actor=remote_actor,
            )
            if conflict:
                conflicts.append(f"{field}:{key}")
        if value is not _MISSING:
            merged[str(key)] = value
    return merged


def merge_home_states_three_way(
    base: Dict[str, Any],
    local: Dict[str, Any],
    remote: Dict[str, Any],
    *,
    base_revision: int,
    local_revision: int,
    remote_revision: int,
    base_meta: Optional[Dict[str, Any]] = None,
    local_meta: Optional[Dict[str, Any]] = None,
    remote_meta: Optional[Dict[str, Any]] = None,
    local_actor: str = "",
    remote_actor: str = "",
) -> Tuple[Dict[str, Any], Dict[str, Any], List[str]]:
    """Merge two diverged edits relative to a common base snapshot.

    Returns ``(merged_state, merged_meta, conflicts)``.  ``conflicts`` lists
    scalar/map fields that both sides changed to different values; the merged
    state still contains the deterministic LWW choice so callers can either
    accept it or reject the save (the HTTP layer returns 409 for these).
    """

    base_meta = base_meta if isinstance(base_meta, dict) else (base.get(CRDT_META_KEY) or {})
    local_meta = local_meta if isinstance(local_meta, dict) else (local.get(CRDT_META_KEY) or {})
    remote_meta = remote_meta if isinstance(remote_meta, dict) else (remote.get(CRDT_META_KEY) or {})
    conflicts: List[str] = []

    merged: Dict[str, Any] = dict(base)

    rooms, rooms_meta = _merge_collection(
        base.get("rooms"),
        local.get("rooms"),
        remote.get("rooms"),
        key_fn=_room_key,
        collection="rooms",
        base_revision=base_revision,
        local_revision=local_revision,
        remote_revision=remote_revision,
        local_actor=local_actor,
        remote_actor=remote_actor,
        base_meta=base_meta,
        local_meta=local_meta,
        remote_meta=remote_meta,
        sort_key=lambda r: (
            str(r.get("floor_id") or r.get("floorId") or "floor-0"),
            str(r.get("id") or ""),
        ),
    )
    furniture, furniture_meta = _merge_collection(
        base.get("furniture"),
        local.get("furniture"),
        remote.get("furniture"),
        key_fn=_furniture_key,
        collection="furniture",
        base_revision=base_revision,
        local_revision=local_revision,
        remote_revision=remote_revision,
        local_actor=local_actor,
        remote_actor=remote_actor,
        base_meta=base_meta,
        local_meta=local_meta,
        remote_meta=remote_meta,
        sort_key=lambda f: str(f.get("id") or ""),
    )
    floors, floors_meta = _merge_collection(
        base.get("floors"),
        local.get("floors"),
        remote.get("floors"),
        key_fn=_item_id,
        collection="floors",
        base_revision=base_revision,
        local_revision=local_revision,
        remote_revision=remote_revision,
        local_actor=local_actor,
        remote_actor=remote_actor,
        base_meta=base_meta,
        local_meta=local_meta,
        remote_meta=remote_meta,
        sort_key=lambda f: str(f.get("id") or ""),
    )
    vertical_links, links_meta = _merge_collection(
        base.get("vertical_links"),
        local.get("vertical_links"),
        remote.get("vertical_links"),
        key_fn=_item_id,
        collection="vertical_links",
        base_revision=base_revision,
        local_revision=local_revision,
        remote_revision=remote_revision,
        local_actor=local_actor,
        remote_actor=remote_actor,
        base_meta=base_meta,
        local_meta=local_meta,
        remote_meta=remote_meta,
        sort_key=lambda link: str(link.get("id") or ""),
    )

    merged["floors"] = floors
    merged["rooms"] = rooms
    merged["furniture"] = furniture
    merged["vertical_links"] = vertical_links

    for field in ("wall_colors", "room_functions", "room_lighting"):
        merged[field] = _merge_map(
            base.get(field),
            local.get(field),
            remote.get(field),
            base_revision=base_revision,
            local_revision=local_revision,
            remote_revision=remote_revision,
            local_actor=local_actor,
            remote_actor=remote_actor,
            field=field,
            conflicts=conflicts,
        )

    for field in ("floor_style", "lighting", "palette"):
        value, conflict = _merge_value(
            base.get(field),
            local.get(field),
            remote.get(field),
            base_revision=base_revision,
            local_revision=local_revision,
            remote_revision=remote_revision,
            local_actor=local_actor,
            remote_actor=remote_actor,
        )
        merged[field] = value
        if conflict:
            conflicts.append(field)

    meta = _empty_meta()
    meta["clock"] = max(int(base_revision), int(local_revision), int(remote_revision))
    meta["rooms"] = rooms_meta
    meta["furniture"] = furniture_meta
    meta["floors"] = floors_meta
    meta["vertical_links"] = links_meta
    merged[CRDT_META_KEY] = meta
    return merged, meta, conflicts


def merge_home_states(
    base: Dict[str, Any],
    other: Dict[str, Any],
    *,
    base_revision: int,
    other_revision: int,
) -> Dict[str, Any]:
    """Merge an older complete state (``base``) with a newer one (``other``).

    Items present only in ``base`` are deletions made by the newer state and
    are dropped (never resurrected); items present only in ``other`` are
    additions.  Deletion tombstones are retained in the returned
    ``crdt_meta`` so later merges of stale snapshots keep the deletion.
    """

    if base_revision >= other_revision:
        return base

    base_meta = base.get(CRDT_META_KEY) or {}
    other_meta = other.get(CRDT_META_KEY) or {}
    merged, _meta, _conflicts = merge_home_states_three_way(
        base,
        base,  # local side made no changes
        other,
        base_revision=base_revision,
        local_revision=base_revision,
        remote_revision=other_revision,
        base_meta=base_meta,
        local_meta=base_meta,
        remote_meta=other_meta,
    )
    # Keep older contract: return the newer state's non-collection values when
    # the newer revision differs, while merged collections include tombstones.
    return merged
