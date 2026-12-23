"""CRDT merge system for concurrent collaborative home building.

Supports merging two HomeBuildState versions that have diverged via
optimistic concurrency. Uses additive-wins-remove (AWR) sets for rooms
and furniture items, and last-wins (LWW) for item properties.

Merge strategy:
  - Rooms: union of room IDs; for overlapping floor/position, keep the
    one with the higher revision (LWW). Non-overlapping rooms are kept
    from both sides.
  - Furniture: union of furniture IDs; for same-ID items, LWW by revision.
    New items (not present in other state) are kept. Removed items (present
    in other but not this) are dropped.
  - Scalar properties (wall_colors, floor_style, lighting, palette):
    LWW by revision.
  - Room functions: merged by updating existing keys; new functions added.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple


def _room_key(room: Dict[str, Any]) -> str:
    """Unique key for a room: id + floor_id."""
    room_id = room.get("id", "")
    floor_id = room.get("floor_id", "floor-0")
    return f"{room_id}@{floor_id}"


def _furniture_key(furn: Dict[str, Any]) -> str:
    """Unique key for a furniture item: id."""
    return str(furn.get("id") or "")


def _merge_rooms(
    base: List[Dict[str, Any]],
    other: List[Dict[str, Any]],
    base_rev: int,
    other_rev: int,
) -> List[Dict[str, Any]]:
    """Merge two room lists using AWR/LWW strategy.

    - Rooms present in both: keep the one with the higher revision (LWW).
    - Rooms only in base: kept as-is.
    - Rooms only in other: added (they were created by the other editor).
    - Overlap on same floor: LWW by revision wins; if different floors,
      both are kept (they're on different floors).
    """
    base_by_key: Dict[str, Dict[str, Any]] = {}
    for r in base:
        base_by_key[_room_key(r)] = r

    other_by_key: Dict[str, Dict[str, Any]] = {}
    for r in other:
        other_by_key[_room_key(r)] = r

    merged: List[Dict[str, Any]] = []

    # Rooms only in base (other didn't touch them)
    for key, room in base_by_key.items():
        merged.append(room)

    # Rooms in other (possibly also in base)
    for key, room in other_by_key.items():
        if key not in base_by_key:
            # New room created by other editor — add it
            merged.append(room)
        else:
            # Room exists in both — LWW by revision
            base_room = base_by_key[key]
            if other_rev > base_rev:
                # Other's version wins
                merged.append(room)
            # else: keep base's version (already added above)

    # Sort for deterministic output
    merged.sort(key=lambda r: (r.get("floor_id", "floor-0"), r.get("id", "")))
    return merged


def _merge_furniture(
    base: List[Dict[str, Any]],
    other: List[Dict[str, Any]],
    base_rev: int,
    other_rev: int,
) -> List[Dict[str, Any]]:
    """Merge two furniture lists using AWR/LWW strategy.

    - Furniture present in both with the same ID: LWW by revision wins.
    - Furniture only in base: kept (was already there).
    - Furniture only in other: added (created by other editor).
    - Same ID, different revisions: higher revision wins.
    """
    base_by_id: Dict[str, Dict[str, Any]] = {}
    for f in base:
        base_by_id[_furniture_key(f)] = f

    other_by_id: Dict[str, Dict[str, Any]] = {}
    for f in other:
        other_by_id[_furniture_key(f)] = f

    merged: List[Dict[str, Any]] = []

    # Furniture only in base
    for f in base:
        merged.append(f)

    # Furniture in other
    for f in other:
        f_key = _furniture_key(f)
        if f_key not in base_by_id:
            # New furniture created by other editor — add it
            merged.append(f)
        else:
            # Same ID in both — LWW by revision
            if other_rev > base_rev:
                # Other's version wins — replace base's item
                # Remove base's version and add other's (we'll dedupe later)
                # First, filter out base's version from merged
                merged = [item for item in merged if _furniture_key(item) != f_key]
                merged.append(f)
            # else: keep base's version (already in merged from step above)

    # Sort for deterministic output
    merged.sort(key=lambda f: f.get("id", ""))
    # Deduplicate (keep first occurrence of each ID)
    seen: Set[str] = set()
    deduped: List[Dict[str, Any]] = []
    for item in merged:
        key = _furniture_key(item)
        if key not in seen:
            seen.add(key)
            deduped.append(item)
    return deduped


def _merge_scalars(
    base_val: Any, other_val: Any, base_rev: int, other_rev: int
) -> Any:
    """Merge scalar/properties using LWW by revision."""
    if other_rev > base_rev:
        return other_val
    return base_val


def merge_home_states(
    base: Dict[str, Any],
    other: Dict[str, Any],
    *,
    base_revision: int,
    other_revision: int,
) -> Dict[str, Any]:
    """Merge two HomeBuildState dicts that have diverged.

    Args:
        base: The base state (revision = base_revision, typically the lower
              revision or the state the editor started from).
        other: The other state (revision = other_revision, from the server).
        base_revision: The revision number of ``base``.
        other_revision: The revision number of ``other``.

    Returns:
        A merged state dict with all changes from both sides applied,
        using LWW for conflicting properties and AWR for rooms/furniture.
    """
    if base_revision >= other_revision:
        # Base is newer or equal; nothing to merge, return base as-is
        return base

    # Start with base state keys we'll overwrite
    merged: Dict[str, Any] = dict(base)

    # Merge rooms
    base_rooms = base.get("rooms") or []
    other_rooms = other.get("rooms") or []
    merged["rooms"] = _merge_rooms(base_rooms, other_rooms, base_revision, other_revision)

    # Merge furniture
    base_furn = base.get("furniture") or []
    other_furn = other.get("furniture") or []
    merged["furniture"] = _merge_furniture(base_furn, other_furn, base_revision, other_revision)

    # Merge scalar properties — LWW by revision
    if other_revision > base_revision:
        merged["wall_colors"] = _merge_scalars(base.get("wall_colors"), other.get("wall_colors"), base_revision, other_revision)
        merged["floor_style"] = _merge_scalars(base.get("floor_style"), other.get("floor_style"), base_revision, other_revision)
        merged["lighting"] = _merge_scalars(base.get("lighting"), other.get("lighting"), base_revision, other_revision)
        merged["palette"] = _merge_scalars(base.get("palette"), other.get("palette"), base_revision, other_revision)

    # Merge room functions: update existing keys, add new ones
    base_room_funcs = base.get("room_functions") or {}
    other_room_funcs = other.get("room_functions") or {}
    merged_room_funcs: Dict[str, str] = dict(base_room_funcs)
    merged_room_funcs.update(other_room_funcs)
    merged["room_functions"] = merged_room_funcs

    # Merge room lighting
    base_room_light = base.get("room_lighting") or {}
    other_room_light = other.get("room_lighting") or {}
    merged_room_light: Dict[str, str] = dict(base_room_light)
    merged_room_light.update(other_room_light)
    merged["room_lighting"] = merged_room_light

    # Update revision to the higher one + 1 (reflecting that merge happened)
    merged["revision"] = max(base_revision, other_revision) + 1

    return merged