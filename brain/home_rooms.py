#!/usr/bin/env python3
"""Export a single-room layout or upgrade a copied nine-room home offline.

This is an offline layout converter. It does not run a migration at startup,
replay decisions, or change the input directory. It creates no studio events.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import tempfile
from pathlib import Path

import room_sandbox
import world_graph

ROOMS = (
    ("study", "电脑书房"), ("library", "阅读室"), ("studio", "画室"),
    ("gallery", "照片廊"), ("main_room", "猫咪客厅"), ("workshop", "手作收纳室"),
    ("bedroom", "卧室"), ("kitchen", "厨房"), ("bathroom", "洗浴间"),
)
# West, north, width, depth, in walking cells. Staggered partitions give
# the lounge and bedroom more space without stretching their contents.
PLAN = {
    "study":     (0, 1, 6, 5),   "library":   (6, 1, 7, 5),   "studio":   (13, 0, 7, 6),
    "gallery":   (0, 6, 4, 7),   "main_room": (4, 6, 10, 7),  "workshop": (14, 6, 4, 6),
    "bedroom":   (0, 13, 8, 6),  "kitchen":   (8, 13, 6, 6),  "bathroom": (14, 12, 4, 5),
}
# An opening is authored once along the shared wall. The number is the
# absolute x for a north/south crossing, or z for an east/west crossing.
OPENINGS = (
    ("study", "library", 4), ("library", "studio", 4),
    ("study", "gallery", 2), ("library", "main_room", 9), ("studio", "workshop", 16),
    ("gallery", "main_room", 9), ("main_room", "workshop", 9),
    ("gallery", "bedroom", 2), ("main_room", "kitchen", 10), ("workshop", "bathroom", 16),
    ("bedroom", "kitchen", 16), ("kitchen", "bathroom", 15),
)


def _center(size):
    return size[0] // 2, size[1] // 2


# Type -> destination, grid, footprint, contact cell, default rotation, display name.
# Existing IDs, custom contents, art, bindings and interaction settings stay intact.
FURNITURE = {
    "computer": ("study", [1, 1], [2, 1], [1, 2], 0, "电脑桌"),
    "souvenir_shelf": ("study", [0, 1], [1, 1], [0, 2], 0, "纪念架"),
    "bookshelf": ("library", [2, 1], [2, 1], [2, 2], 0, "书柜"),
    "window": ("library", [5, 0], [2, 1], [5, 1], 0, "窗户"),
    "potted_plant": ("library", [4, 1], [1, 1], [4, 2], 0, "盆栽"),
    "easel": ("studio", [5, 2], [1, 1], [4, 2], 270, "画架"),
    "photo_wall": ("gallery", [0, 2], [1, 3], [1, 3], 0, "照片墙"),
    "storage_box": ("workshop", [2, 4], [2, 1], [2, 3], 180, "收纳柜"),
    "rug": ("main_room", [4, 2], [3, 3], None, 0, "地毯"),
    "sunny_cat": ("main_room", [6, 3], [1, 1], [5, 3], 220, "小橘猫"),
    "bed": ("bedroom", [1, 2], [2, 3], [3, 2], 0, "床"),
    "diary": ("bedroom", [4, 4], [1, 1], [4, 3], 180, "日记桌"),
}
APPLIANCES = {
    "stove": ("kitchen", [0, 1], 2, "灶台", "cook", "做饭"),
    "kitchen_sink": ("kitchen", [3, 1], 1, "厨房水槽", "wash_food", "清洗食材"),
    "dining_table": ("kitchen", [2, 4], 2, "餐桌", "eat", "用餐"),
    "washbasin": ("bathroom", [0, 1], 1, "洗手台", "wash_hands", "洗手"),
    "shower": ("bathroom", [3, 1], 1, "淋浴间", "shower", "淋浴"),
}
FITTINGS = {
    "lounge_sofa": ("main_room", [1, 1], 3, "海盐长沙发"),
    "archive_cabinet": ("study", [4, 1], 2, "档案柜"),
    "reading_sofa": ("library", [4, 3], 2, "双人沙发"),
    "paint_bench": ("studio", [1, 1], 2, "调色工作台"),
    "display_case": ("gallery", [1, 4], 2, "鲸鱼模型展台"),
    "tool_wall": ("workshop", [0, 1], 2, "工具台"),
    "wardrobe": ("bedroom", [5, 1], 2, "衣柜"),
    "fridge": ("kitchen", [4, 1], 1, "冰箱"),
    "linen_rack": ("bathroom", [1, 1], 1, "浴巾架"),
}


def example_layout() -> dict:
    """Small, public fixture for the renderer and offline tests."""
    return {"schema_version": 1, "grid_size": [10, 10], "items": [
        {"id": kind, "type": kind, "name": name, "grid": list(grid), "rotation": angle,
         "footprint": list(fp), **({"interact_cell": list(ic)} if ic else {"walkable": True})}
        for kind, (_, grid, fp, ic, angle, name) in FURNITURE.items()
    ]}


def _connect(world, layouts, first, second, along):
    x, z, w, d = PLAN[first]
    nx, nz, nw, nd = PLAN[second]
    if x + w == nx and max(z, nz) <= along < min(z + d, nz + nd):
        side_a, side_b = "east", "west"
        a, b = [w - 1, along - z], [0, along - nz]
    elif z + d == nz and max(x, nx) <= along < min(x + w, nx + nw):
        side_a, side_b = "south", "north"
        a, b = [along - x, d - 1], [along - nx, 0]
    else:
        raise ValueError(f"Opening is not on a shared wall: {first} / {second}")
    world["connections"].append({
        "connection_id": f"door_{first}_{second}", "kind": "door",
        "from_room": first, "from_cell": a, "to_room": second, "to_cell": b,
        "width": 1, "bidirectional": True,
    })
    for room, neighbor, side, cell in ((first, second, side_a, a), (second, first, side_b, b)):
        layouts[room]["doorways"].append({
            "side": side, "cell": list(cell), "room_id": neighbor,
            "name": world["rooms"][neighbor]["name"],
        })


def _pair(values):
    # Godot's JSON bridge returns whole numbers as floats.
    if not isinstance(values, list) or len(values) != 2 or not all(
            type(n) in (int, float) and math.isfinite(n) and n == int(n) for n in values):
        raise ValueError("Expected two whole-number coordinates")
    return [int(n) for n in values]


def _bounds(item, size):
    width, depth = size
    # Bound the input before computing the conservative rotated placement box.
    for v in item.get("voxels", []):
        if not isinstance(v, list) or len(v) < 4 or not all(
                type(v[i]) in (int, float) and abs(v[i]) <= 10 * max(size) for i in (0, 2)):
            raise ValueError("Invalid or oversized custom geometry")
    bounds, cells = room_sandbox._rotated_world_aabb_and_cells(
        item["grid"], item["footprint"], item.get("rotation", 0), item.get("voxels"))
    x0, x1, z0, z1 = bounds
    if min(x0, z0) < -1e-6 or x1 > width + 1e-6 or z1 > depth + 1e-6:
        return None
    return cells


def _reachable(layout):
    free = world_graph._walkable_set(layout)
    width, depth = layout["grid_size"]
    center = _center(layout["grid_size"])
    if center not in free:
        return False
    blocked = {(x, z) for x in range(width) for z in range(depth)} - free
    reached = room_sandbox._bfs_reachable(width, depth, blocked, center)
    ends = {tuple(d["cell"]) for d in layout["doorways"]}
    targets = {tuple(it["interact_cell"]) for it in layout["items"] if "interact_cell" in it}
    return not (targets & ends) and (ends | targets) <= reached


def _place_custom(layout, item, shift):
    """Preserve local interaction offsets, preferring the old relative position."""
    x, z = item["grid"]
    desired = x + shift[0], z + shift[1]
    old_contact = item.get("interact_cell")
    size = layout["grid_size"]
    reserved = {_center(size), *(tuple(d["cell"]) for d in layout["doorways"])}
    for existing in layout["items"]:
        if not existing.get("walkable", False):
            reserved.update(_bounds(existing, size))
        if "interact_cell" in existing:
            reserved.add(tuple(existing["interact_cell"]))
    candidates = [(i, j) for i in range(size[0]) for j in range(size[1])]
    candidates.sort(key=lambda c: (c[0] - desired[0]) ** 2 + (c[1] - desired[1]) ** 2)
    for i, j in candidates:
        item["grid"] = [i, j]
        if old_contact:
            item["interact_cell"] = [old_contact[0] + i - x, old_contact[1] + j - z]
        cells = _bounds(item, size)
        if not cells or cells & reserved:
            continue
        layout["items"].append(item)
        if old_contact or item.get("walkable"):
            if _reachable(layout):
                return
        else:
            # Some old custom decorations have no explicit interaction point.
            # An occupied tile cannot double as the visitor's standing place.
            free = world_graph._walkable_set(layout) - reserved
            for cx, cz in sorted(cells):
                for delta in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                    candidate = (cx + delta[0], cz + delta[1])
                    if candidate in free:
                        item["interact_cell"] = list(candidate)
                        if _reachable(layout):
                            return
        layout["items"].pop()
    raise ValueError("No reachable placement for an existing object, export cancelled")


def build_home(layout: dict) -> tuple[dict, dict]:
    """Return a new world index and room layouts without reading or writing files."""
    if not isinstance(layout, dict) or not isinstance(layout.get("items"), list):
        raise ValueError("Input must contain a single room with an items list")
    if layout.get("home_suite") or layout.get("doorways") or layout.get("room_id", "main_room") != "main_room":
        raise ValueError("Existing multi-room layouts cannot be split again")
    world = {
        "schema_version": 1, "world_version": 2, "home_suite": 1,
        "active_room_id": "main_room", "active_floor": 0,
        "character_pose": {"room_id": "main_room", "grid": list(_center(PLAN["main_room"][2:])), "yaw_deg": 0.0},
        "rooms": {}, "connections": [],
    }
    layouts = {}
    origin_x, origin_z = PLAN["main_room"][:2]
    for rid, name in ROOMS:
        x, z, width, depth = PLAN[rid]
        main = rid == "main_room"
        version = int(layout.get("layout_version", 1)) + 1 if main else 1
        world["rooms"][rid] = {
            "room_id": rid, "name": name, "floor": 0, "grid_size": [width, depth],
            "world_origin": [x - origin_x, 0, z - origin_z],
            "layout_file": "room_layout.json" if main else f"rooms/{rid}.json",
            "layout_version": version, "theme": "cozy_wood", "origin_source": "home_suite",
        }
        layouts[rid] = {
            **(copy.deepcopy(layout) if main else {}),
            "schema_version": 1, "room_id": rid, "room_name": name, "home_suite": 1,
            "grid_size": [width, depth], "layout_version": version, "theme": "cozy_wood",
            "doorways": [], "items": [],
        }
    for first, second, along in OPENINGS:
        _connect(world, layouts, first, second, along)

    ids = set(APPLIANCES) | set(FITTINGS)
    custom = []
    shift = (0, 0)
    for item in copy.deepcopy(layout["items"]):
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"].strip():
            raise ValueError("Each object must have a nonempty ID")
        if item["id"] in ids:
            raise ValueError("Duplicate or reserved object ID")
        ids.add(item["id"])
        if item.get("type") == "world_module" or item.get("module"):
            raise ValueError("A standalone layout cannot preserve external world modules")
        kind = item.get("type")
        if room_sandbox.retired_fixture(item):
            raise ValueError("A retired fixture cannot be exported from a standalone layout")
        item["grid"] = _pair(item.get("grid"))
        if "interact_cell" in item:
            item["interact_cell"] = _pair(item["interact_cell"])
        rid = "main_room"
        if kind in FURNITURE:
            rid, grid, fp, ic, rotation, _ = FURNITURE[kind]
            if kind == "rug":
                shift = (grid[0] - item["grid"][0], grid[1] - item["grid"][1])
                item.setdefault("walkable", True)
            item["grid"] = list(grid)
            item.setdefault("footprint", list(fp))
            item.setdefault("rotation", rotation)
            if ic:
                item["interact_cell"] = list(ic)
            layouts[rid]["items"].append(item)
        else:
            custom.append(item)
        item["footprint"] = _pair(item.get("footprint", [1, 1]))
        size = layouts[rid]["grid_size"]
        if min(item["footprint"]) < 1 or max(item["footprint"]) > max(size):
            raise ValueError("Object footprint does not fit")
    additions = dict(APPLIANCES)
    for kind, (rid, grid, width, name) in FITTINGS.items():
        additions[kind] = (rid, grid, width, name, "inspect_low", f"查看{name}")
    for kind, (rid, grid, width, name, pose, label) in additions.items():
        layouts[rid]["items"].append({
            "id": kind, "type": kind, "name": name, "grid": list(grid), "rotation": 0,
            "footprint": [width, 1], "interact_cell": [grid[0], grid[1] + 1],
            "interact_pose": pose, "interact_label": label,
        })
    for rid, room in layouts.items():
        occupied = {tuple(d["cell"]) for d in room["doorways"]}
        for item in room["items"]:
            cells = _bounds(item, room["grid_size"])
            if not cells or (not item.get("walkable") and cells & occupied):
                raise ValueError(f"Placement conflict in {rid}")
            if not item.get("walkable"):
                occupied.update(cells)
        if not _reachable(room):
            raise ValueError(f"Door or interaction unreachable in {rid}")
    for item in custom:
        _place_custom(layouts["main_room"], item, shift)
    for conn in world["connections"]:
        check = world_graph.validate_connection(world, layouts, conn)
        if not check["ok"]:
            raise ValueError(check["error"])
    return world, layouts


def export_home(input_path: Path, output_dir: Path) -> dict:
    """Write only a new directory. Publish the index last after validating all layouts."""
    source = Path(input_path).resolve(strict=True)
    if (source.parent / "world_index.json").exists():
        raise ValueError("Refusing to discard rooms from an existing world")
    return _export(json.loads(source.read_text(encoding="utf-8")), output_dir)


def export_washroom(source_dir: Path, output_dir: Path) -> dict:
    """Remove only the unmodified, retired fixture in a new layout-only directory."""
    base = Path(source_dir).resolve(strict=True)
    if base in Path(output_dir).resolve().parents:
        raise ValueError("Choose an output directory outside the source")
    if (base / "world_index.json").is_symlink() or (base / "rooms").is_symlink():
        raise ValueError("A standalone layout copy is required")
    world = json.loads((base / "world_index.json").read_text(encoding="utf-8"))
    if world.get("home_suite") != 1 or not set(PLAN).issubset(world["rooms"]):
        raise ValueError("Expected a nine-room home")
    original = {"id": "toilet", "type": "toilet", "name": "马桶", "grid": [3, 3],
                "rotation": 0, "footprint": [1, 1], "interact_cell": [3, 4],
                "interact_pose": "use_toilet", "interact_label": "如厕"}
    washroom_name = dict(ROOMS)["bathroom"]
    layouts = {}
    for rid, meta in world["rooms"].items():
        rel = "room_layout.json" if rid == "main_room" else f"rooms/{rid}.json"
        if (not rid or world_graph._safe_id(rid) != rid or meta["layout_file"] != rel
                or (base / rel).is_symlink()):
            raise ValueError("Unsafe room layout path")
        layout = json.loads((base / rel).read_text(encoding="utf-8"))
        if (layout.get("room_id") != rid or not isinstance(layout["items"], list)
                or layout.get("layout_version") != meta["layout_version"]):
            raise ValueError("Missing or mismatched room")
        changed = False
        if rid == "bathroom":
            matches = [it for it in layout["items"] if it.get("id") == "toilet" or room_sandbox.retired_fixture(it)]
            if matches != [original] or layout.get("home_suite") != 1 or meta.get("origin_source") != "home_suite":
                raise ValueError("Retired fixture absent, ambiguous or modified")
            layout["items"].remove(original)
            if layout.get("room_name") == "卫生间":
                layout["room_name"] = washroom_name
            if meta.get("name") == "卫生间":
                meta["name"] = washroom_name
            changed = True
        for door in layout.get("doorways", []):
            if door.get("room_id") == "bathroom" and door.get("name") == "卫生间":
                door["name"] = washroom_name
                changed = True
        if changed:
            # Keep Godot's numeric representation in the layout for fingerprint checks.
            layout["layout_version"] += 1
            meta["layout_version"] = int(layout["layout_version"])
        layouts[rid] = layout
    for conn in world["connections"]:
        if not world_graph.validate_connection(world, layouts, conn)["ok"]:
            raise ValueError("Invalid connection in copied home")
    world["world_version"] += 1
    return _publish(world, layouts, output_dir)


def _export(layout: dict, output_dir: Path) -> dict:
    world, layouts = build_home(layout)
    return _publish(world, layouts, output_dir)


def _publish(world: dict, layouts: dict, output_dir: Path) -> dict:
    out = Path(output_dir)
    if out.exists() or out.is_symlink():
        raise FileExistsError("Output must be a new directory")
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        staging = Path(temp)
        for rid, room in layouts.items():
            world_graph.save_room_layout_by_meta(staging, world["rooms"][rid], room)
        world_graph.save_world_index(staging, world)
        out.mkdir(mode=0o700)
        for name in ("rooms", "room_layout.json", "world_index.json"):
            (staging / name).rename(out / name)
    return world


def main():
    parser = argparse.ArgumentParser(description="从单室或九室副本导出独立布局目录，不包含生活存档")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", type=Path, help="只读的单室布局 JSON")
    source.add_argument("--washroom-copy", type=Path, help="只读九室布局目录副本，仅移除原装旧设施并更新洗浴间名称")
    source.add_argument("--example", action="store_true", help="使用公开家具样例，无需读取存档")
    parser.add_argument("--output", type=Path, required=True, help="尚不存在的目标目录")
    args = parser.parse_args()
    try:
        if args.washroom_copy:
            world = export_washroom(args.washroom_copy, args.output)
        else:
            world = _export(example_layout(), args.output) if args.example else export_home(args.input, args.output)
    except (ValueError, TypeError, OSError, OverflowError, KeyError, AttributeError) as exc:
        parser.error(str(exc))
    print(f"已导出 {len(world['rooms'])} 间房和 {len(world['connections'])} 扇双向门")


if __name__ == "__main__":
    main()
