"""Room-scoped interaction choices, derived from the saved graph and measured position."""
from __future__ import annotations

import json
from pathlib import Path

import room_sandbox
import world_graph

# Keep the privacy mask on historical and rejected requests too.
PRIVATE_ITEMS = frozenset({"shower", "toilet"})
retired = room_sandbox.retired_fixture

# The empty mode always delegates to the object's own default. Never accept
# an unrelated action merely because the character can perform that pose.
HOUSEHOLD = {
    "stove": "cook", "kitchen_sink": "wash_food", "dining_table": "eat",
    "washbasin": "wash_hands", "shower": "shower",
}
_MODES = {
    "photo_wall": ("inspect_low", "check_mail"),
    "sunny_cat": ("watch_cat", "pet_cat", "cat_play", "cat_feed"),
    "lounge_sofa": ("inspect_low", "lounge_sit", "tea_sip", "water_sip"),
    "computer": ("computer_observe", "computer_type", "computer_mouse"),
    "diary": ("diary_read", "diary_write"),
    "bookshelf": ("read",),
    "easel": ("paint_inspect",),
    "bed": ("sleep",),
    "window": ("window_gaze",),
    "giant_fish_tank": ("window_gaze",),
    **{kind: (mode,) for kind, mode in HOUSEHOLD.items()},
}


def modes(item: dict) -> list[str]:
    if retired(item):
        return []
    kind = str(item.get("type") or "")
    return list(_MODES.get(kind, ("inspect_low",)))


def default_mode(item: dict) -> str:
    # Leave custom poses to the renderer. The first mode of a built-in is its default.
    return _MODES.get(str(item.get("type") or ""), ("",))[0]


def fixture_id(layout: dict, kind: str) -> str:
    """A migrated fixture keeps its original id. Never guess between duplicates."""
    ids = [item["id"] for item in layout.get("items", [])
           if isinstance(item, dict) and item.get("type") == kind and item.get("id")]
    return ids[0] if len(ids) == 1 else ""


def read_layout(base: Path, rid: str, meta: dict) -> dict:
    """Never infer a missing room from the primary layout or a synthetic empty space."""
    path = (base / meta["layout_file"]).resolve()
    path.relative_to(base.resolve())
    layout = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(layout, dict) or layout.get("room_id", rid) != rid
            or not isinstance(layout.get("items"), list)
            or any(not isinstance(item, dict) for item in layout["items"])):
        raise ValueError("invalid_room_layout")
    return layout


def route_to_item(base, index, layouts, start, cell, rid, item):
    target = item.get("interact_cell", item.get("grid"))
    # Godot can re-serialize integer layout coordinates as JSON floats.
    # Never round a fractional coordinate, or accept a bool as a cell.
    if (not world_graph._pair(cell) or not isinstance(target, list) or len(target) != 2
            or not all(type(v) is int or (type(v) is float and v.is_integer()) for v in target)):
        return {}
    return world_graph.plan_cross_room_route(
        base, start, cell, rid, [int(v) for v in target],
        world=index, layouts=layouts, verify_roundtrip=True)


def overview(base: Path, observed_room: str, observed_grid: list | None) -> dict:
    """Report reachable destinations, not observations of occupants or private data."""
    info = world_graph.summarize_world(base)
    start = info["active_room_id"]
    if observed_room == start and world_graph._pair(observed_grid):
        info["character_pose"] = {"room_id": start, "grid": observed_grid}
    if info["room_count"] < 2:
        return info
    if observed_room and observed_room != start:
        info["navigation_error"] = "world_sync_pending"
        return info
    index = world_graph.load_world_index(base)
    cell = info["character_pose"].get("grid")
    try:
        if not world_graph._pair(cell) or index["active_room_id"] != start:
            raise ValueError("unknown_position")
        layouts = {r: read_layout(base, r, meta) for r, meta in index["rooms"].items()}
        for room in info["rooms"]:
            rid = room["room_id"]
            if layouts[rid].get("room_name"):
                room["name"] = layouts[rid]["room_name"]
            if rid == "bathroom" and room.get("name") == "卫生间":
                room["name"] = "洗浴间"
            entries = room_sandbox.connection_cells(index, rid)
            room["reachable"] = rid == start or any(
                world_graph.plan_cross_room_route(
                    base, start, cell, rid, list(entry), world=index, layouts=layouts,
                    verify_roundtrip=True).get("ok") for entry in entries)
            room["items"] = [
                {"id": it["id"], "type": it.get("type"), "interaction_modes": modes(it),
                 "reachable": bool(room["reachable"] and route_to_item(
                     base, index, layouts, start, cell, rid, it).get("ok"))}
                for it in layouts[rid]["items"] if it.get("id") and not retired(it)
            ]
            room["item_count"] = len(room["items"])
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        info["navigation_error"] = "room_layout_unavailable"
    return info


def rest_options(world: dict) -> dict:
    """Show both locations, never derive consent to travel from duration."""
    options = {"here":{"action":"rest", "in_place":True}, "beds":[]}
    if world.get("navigation_error"):
        return options
    for room in world.get("rooms", []):
        if room.get("reachable") is not True or not room.get("room_id"):
            continue
        for item in room.get("items", []):
            if (item.get("type") == "bed" and item.get("reachable") is True and item.get("id")
                    and "sleep" in item.get("interaction_modes", [])):
                options["beds"].append(dict(action="rest", room_id=room["room_id"], item_id=item["id"]))
    return options
