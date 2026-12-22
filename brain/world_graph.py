#!/usr/bin/env python3
"""《矿泉水的家》多房间、多楼层与跨房间寻路引擎 (Multi-Room & Multi-Floor World Graph)

职责：
  - 统一世界索引 `world_index.json`：记录稳定 room_id、楼层 floor、网格尺寸、世界偏移、
    门与楼梯双向连接（connections）、人物所在房间/位置/朝向，以及世界版本号。
  - 100% 向后兼容既有单房间 `room_layout.json` 与原有作品/画布/项目引用。
  - 跨房间与跨楼层寻路：逐段复用单室网格寻路，严格校验入口格、落脚点、通行宽度与返程可达性。
  - 整组快照与原子回滚：将新房间布局、相邻门/楼梯、索引与版本作为一次原子变更共同校验与回滚。
"""
from __future__ import annotations

import collections
import copy
import datetime
import hashlib
import json
import re
from pathlib import Path

import room_sandbox
import room_commit
from home_storage import atomic_write_json

VALID_CONN_KINDS = frozenset({"door", "stairs", "archway", "balcony_door"})
MAX_ROOMS = 16  # Nine built-in rooms plus the original seven expansion slots.
MAX_FLOOR = 2
MIN_FLOOR = 0
FLOOR_HEIGHT_M = 3.6


def _now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def _safe_id(raw: str, prefix: str = "room") -> str:
    cleaned = re.sub(r"[^a-z0-9_]", "_", str(raw or "").strip().lower()).strip("_")
    return cleaned or f"{prefix}_{hashlib.sha256(_now_iso().encode()).hexdigest()[:6]}"


def _index_path(data_dir: Path) -> Path:
    return data_dir / "world_index.json"


def _rooms_dir(data_dir: Path) -> Path:
    d = data_dir / "rooms"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _snapshots_dir(data_dir: Path) -> Path:
    d = data_dir / "world_snapshots"
    d.mkdir(parents=True, exist_ok=True)
    return d


def load_room_layout_by_meta(data_dir: Path, room_meta: dict) -> dict:
    rel = str(room_meta.get("layout_file", "room_layout.json"))
    p = data_dir / rel
    if p.exists():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return d
        except Exception:
            pass
    gs = room_meta.get("grid_size", [10, 10])
    return {
        "schema_version": 1,
        "room_id": room_meta.get("room_id", "main_room"),
        "grid_size": [int(gs[0]), int(gs[1])],
        "theme": room_meta.get("theme", "cozy_wood"),
        "layout_version": int(room_meta.get("layout_version", 1)),
        "items": [],
    }


def save_room_layout_by_meta(data_dir: Path, room_meta: dict, layout: dict) -> Path:
    rel = str(room_meta.get("layout_file", "room_layout.json"))
    p = data_dir / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(p, layout)
    return p


def load_world_index(data_dir: Path) -> dict:
    """Loads world_index.json, or synthesizes a 100% backward-compatible single-room index
    from existing room_layout.json without mutating disk."""
    ip = _index_path(data_dir)
    if ip.exists():
        try:
            d = json.loads(ip.read_text(encoding="utf-8"))
            if isinstance(d, dict) and isinstance(d.get("rooms"), dict) and d["rooms"]:
                return d
        except Exception:
            pass

    main_path = data_dir / "room_layout.json"
    main_layout = {}
    if main_path.exists():
        try:
            main_layout = json.loads(main_path.read_text(encoding="utf-8"))
        except Exception:
            main_layout = {}
    gs = main_layout.get("grid_size", [10, 10])
    return {
        "schema_version": 1,
        "world_version": 1,
        "active_room_id": "main_room",
        "active_floor": 0,
        "character_pose": {"room_id": "main_room", "grid": [5, 5], "yaw_deg": 0.0},
        "rooms": {
            "main_room": {
                "room_id": "main_room",
                "name": "主屋",
                "floor": 0,
                "grid_size": [int(gs[0]), int(gs[1])],
                "world_origin": [0.0, 0.0, 0.0],
                "layout_file": "room_layout.json",
                "layout_version": int(main_layout.get("layout_version", 1)),
                "theme": str(main_layout.get("theme", "cozy_wood")),
                "origin_source": "original_home",
            }
        },
        "connections": [],
        "updated_at": _now_iso(),
    }


def save_world_index(data_dir: Path, world: dict) -> None:
    world["updated_at"] = _now_iso()
    atomic_write_json(_index_path(data_dir), world)


def _pair(value):
    return isinstance(value, list) and len(value) == 2 and all(type(v) is int for v in value)


def _walkable_set(layout: dict) -> set[tuple[int, int]]:
    gs = layout.get("grid_size", [10, 10])
    gw, gd = int(gs[0]), int(gs[1])
    free = {(x, z) for x in range(gw) for z in range(gd)}
    for item in layout.get("items", []):
        if isinstance(item, dict):
            free.difference_update(room_sandbox._navigation_cells(item, gw, gd))
    return free


def _single_room_bfs(layout: dict, start: tuple[int, int], goal: tuple[int, int]) -> list[list[int]] | None:
    walk = _walkable_set(layout)
    if start not in walk or goal not in walk:
        return None
    if start == goal:
        return [[start[0], start[1]]]
    q = collections.deque([start])
    parent: dict[tuple[int, int], tuple[int, int] | None] = {start: None}
    while q:
        cur = q.popleft()
        if cur == goal:
            path = []
            node: tuple[int, int] | None = cur
            while node is not None:
                path.append([node[0], node[1]])
                node = parent[node]
            path.reverse()
            return path
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nxt = (cur[0] + dx, cur[1] + dz)
            if nxt in walk and nxt not in parent:
                parent[nxt] = cur
                q.append(nxt)
    return None


def validate_connection(world: dict, layouts: dict[str, dict], conn: dict) -> dict:
    """Validate a door or stairs connection between two rooms (endpoints, floor match, walkability, width)."""
    kind = str(conn.get("kind", "door")).strip().lower()
    if kind not in VALID_CONN_KINDS:
        return {"ok": False, "error": f"invalid_connection_kind:{kind}"}
    width = int(conn.get("width", 1))
    if width < 1 or width > 3:
        return {"ok": False, "error": f"invalid_connection_width:{width}"}
    ra = str(conn.get("from_room", ""))
    rb = str(conn.get("to_room", ""))
    if ra not in world["rooms"] or rb not in world["rooms"] or ra == rb:
        return {"ok": False, "error": f"invalid_connection_rooms:{ra}->{rb}"}

    fa = int(world["rooms"][ra].get("floor", 0))
    fb = int(world["rooms"][rb].get("floor", 0))
    if kind == "stairs":
        if abs(fa - fb) != 1:
            return {"ok": False, "error": f"stairs_floor_mismatch:floor_{fa}_to_floor_{fb}"}
    else:
        if fa != fb:
            return {"ok": False, "error": f"door_requires_same_floor:floor_{fa}_vs_floor_{fb}"}

    ca = conn.get("from_cell", [])
    cb = conn.get("to_cell", [])
    if len(ca) != 2 or len(cb) != 2:
        return {"ok": False, "error": "invalid_connection_cells"}
    ta = (int(ca[0]), int(ca[1]))
    tb = (int(cb[0]), int(cb[1]))
    la = layouts[ra]
    lb = layouts[rb]
    wa = _walkable_set(la)
    wb = _walkable_set(lb)
    if ta not in wa:
        return {"ok": False, "error": f"blocked_connection_entry:{ra}@{list(ta)}"}
    if tb not in wb:
        return {"ok": False, "error": f"blocked_landing_cell:{rb}@{list(tb)}"}
    return {"ok": True}


def plan_cross_room_route(
    data_dir: Path,
    start_room: str,
    start_cell: list[int],
    goal_room: str,
    goal_cell: list[int],
    *,
    world: dict | None = None,
    layouts: dict[str, dict] | None = None,
    verify_roundtrip: bool = False,
) -> dict:
    """Plans a multi-segment route across rooms & floors using per-room BFS + connection graph BFS."""
    w = world or load_world_index(data_dir)
    if start_room not in w["rooms"] or goal_room not in w["rooms"]:
        return {"ok": False, "error": "unknown_room_id"}
    ls = layouts or {rid: load_room_layout_by_meta(data_dir, meta) for rid, meta in w["rooms"].items()}

    sc = (int(start_cell[0]), int(start_cell[1]))
    gc = (int(goal_cell[0]), int(goal_cell[1]))

    if start_room == goal_room:
        seg = _single_room_bfs(ls[start_room], sc, gc)
        if seg is None:
            return {"ok": False, "error": f"unreachable_in_room:{start_room}"}
        return {"ok": True, "segments": [{"room_id": start_room, "cells": seg, "via_connection": None}], "hops": 0}

    # Build adjacency from valid walkable connections
    adj: dict[str, list[dict]] = collections.defaultdict(list)
    for c in w.get("connections", []):
        vr = validate_connection(w, ls, c)
        if not vr.get("ok"):
            continue
        adj[c["from_room"]].append({
            "connection_id": c["connection_id"],
            "kind": c["kind"],
            "exit_cell": (int(c["from_cell"][0]), int(c["from_cell"][1])),
            "next_room": c["to_room"],
            "entry_cell": (int(c["to_cell"][0]), int(c["to_cell"][1])),
        })
        if c.get("bidirectional", True):
            adj[c["to_room"]].append({
                "connection_id": c["connection_id"],
                "kind": c["kind"],
                "exit_cell": (int(c["to_cell"][0]), int(c["to_cell"][1])),
                "next_room": c["from_room"],
                "entry_cell": (int(c["from_cell"][0]), int(c["from_cell"][1])),
            })

    # State BFS over (room_id, cell) -> transitions via walkable portal exits
    q = collections.deque([(start_room, sc, [])])
    # Two doors can open onto disconnected sides of the same room.
    visited = {(start_room, sc)}
    found_segments = None
    while q:
        cur_room, cur_cell, segs = q.popleft()
        if cur_room == goal_room:
            final_path = _single_room_bfs(ls[cur_room], cur_cell, gc)
            if final_path is not None:
                found_segments = segs + [{"room_id": cur_room, "cells": final_path, "via_connection": None}]
                break
            continue
        for edge in adj.get(cur_room, []):
            nxt_r = edge["next_room"]
            state = (nxt_r, edge["entry_cell"])
            if state in visited:
                continue
            path_to_exit = _single_room_bfs(ls[cur_room], cur_cell, edge["exit_cell"])
            if path_to_exit is None:
                continue
            visited.add(state)
            q.append((
                nxt_r,
                edge["entry_cell"],
                segs + [{
                    "room_id": cur_room,
                    "cells": path_to_exit,
                    "via_connection": {
                        "connection_id": edge["connection_id"],
                        "kind": edge["kind"],
                        "to_room": nxt_r,
                        "to_cell": [edge["entry_cell"][0], edge["entry_cell"][1]],
                    },
                }],
            ))

    if found_segments is None:
        return {"ok": False, "error": f"no_cross_room_path:{start_room}->{goal_room}"}

    if verify_roundtrip:
        back = plan_cross_room_route(
            data_dir, goal_room, [gc[0], gc[1]], start_room, [sc[0], sc[1]],
            world=w, layouts=ls, verify_roundtrip=False,
        )
        if not back.get("ok"):
            return {"ok": False, "error": f"no_return_path:{goal_room}->{start_room}"}

    return {
        "ok": True,
        "segments": found_segments,
        "hops": len(found_segments) - 1,
        "rooms_traversed": [s["room_id"] for s in found_segments],
    }


def _structure(world, layouts):
    # Walking between rooms does not modify architecture.
    index = {k: v for k, v in world.items() if k not in
             ("character_pose", "updated_at", "active_room_id", "active_floor")}
    return room_commit.fingerprint([index, layouts])


def _disk_structure(base):
    world = load_world_index(base)
    if _index_path(base).exists() and json.loads(_index_path(base).read_text()) != world:
        raise ValueError("invalid_world_index")
    layouts = {}
    for rid, meta in world["rooms"].items():
        path = (base / meta["layout_file"]).resolve()
        path.relative_to(base.resolve())
        layouts[rid] = json.loads(path.read_text())
    return _structure(world, layouts)


def save_world_snapshot(data_dir: Path, note: str = "") -> dict:
    """Atomically snapshot world_index.json and all room layout files for full-group rollback."""
    w = load_world_index(data_dir)
    sid = f"wsnap_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{hashlib.sha256((_now_iso() + note).encode()).hexdigest()[:6]}"
    rooms_dump = {rid: load_room_layout_by_meta(data_dir, meta) for rid, meta in w["rooms"].items()}
    snap = {
        "snapshot_id": sid,
        "created_at": _now_iso(),
        "note": note,
        "world_index": w,
        "room_layouts": rooms_dump,
    }
    atomic_write_json(_snapshots_dir(data_dir) / f"{sid}.json", snap)
    return {"ok": True, "snapshot_id": sid, "room_count": len(rooms_dump)}


@room_commit.serialized
def rollback_world_snapshot(data_dir: Path, snapshot_id: str = "") -> dict:
    """Restore the bound index, then resume cleanup only for unchanged added rooms."""
    sdir = _snapshots_dir(data_dir)
    if snapshot_id:
        if not re.fullmatch(r"wsnap_[A-Za-z0-9_]+", snapshot_id):
            return {"ok": False, "error": "invalid_snapshot_id"}
        sp = sdir / f"{snapshot_id}.json"
    else:
        snaps = sorted(sdir.glob("wsnap_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        sp = snaps[0] if snaps else None
    if sp is None or not sp.exists():
        return {"ok": False, "error": "world_snapshot_not_found"}

    snap = json.loads(sp.read_text(encoding="utf-8"))
    cur_w = load_world_index(data_dir)
    restored_w = snap["world_index"]
    restored_layouts = snap["room_layouts"]

    if snap.get("before_sha256") != _structure(restored_w, restored_layouts):
        return {"ok": False, "error": "snapshot_unbound_or_world_changed"}
    current = _disk_structure(data_dir)
    pending = sp.with_suffix(".rollback")
    if not snap.get("after_sha256"):
        return {"ok": False, "error": "snapshot_unbound_or_world_changed"}
    if current == snap["after_sha256"]:
        added = sorted(set(cur_w["rooms"]) - set(restored_w["rooms"]))
        removal = {}
        for rid in added:
            name = cur_w["rooms"][rid]["layout_file"]
            if not re.fullmatch(r"[a-z0-9_]+", rid) or name != f"rooms/{rid}.json":
                return {"ok": False, "error": "unsafe_room_path"}
            removal[rid] = room_commit.fingerprint(json.loads((data_dir / name).read_text()))
        if "added_rooms" in snap and snap["added_rooms"] != removal:
            return {"ok": False, "error": "rollback_room_conflict"}
        atomic_write_json(pending, {"snapshot": room_commit.fingerprint(snap), "remove": removal})
        # Stay in the same room when the rollback concerns another wing.
        target = copy.deepcopy(restored_w)
        if cur_w.get("active_room_id") in target["rooms"]:
            for key in ("active_room_id", "active_floor", "character_pose"):
                if key in cur_w:
                    target[key] = cur_w[key]
        save_world_index(data_dir, target)
    elif current != snap["before_sha256"] or not pending.is_file():
        return {"ok": False, "error": "snapshot_unbound_or_world_changed"}
    marker = json.loads(pending.read_text())
    if marker.get("snapshot") != room_commit.fingerprint(snap) or _disk_structure(data_dir) != snap["before_sha256"]:
        return {"ok": False, "error": "rollback_readback_failed"}
    removal = marker["remove"]
    for rid, digest in removal.items():
        if not re.fullmatch(r"[a-z0-9_]+", rid) or rid in restored_w["rooms"]:
            return {"ok": False, "error": "unsafe_room_path"}
        path = data_dir / "rooms" / (rid + ".json")
        if path.is_symlink() or (path.exists() and room_commit.fingerprint(json.loads(path.read_text())) != digest):
            return {"ok": False, "error": "rollback_room_conflict", "disk_state": "restored",
                    "cleanup_pending": True, "removed_room_ids": list(removal)}
    for rid in removal:
        (data_dir / "rooms" / (rid + ".json")).unlink(missing_ok=True)
    pending.unlink()
    return {
        "ok": True,
        "snapshot_id": snap["snapshot_id"],
        "removed_room_ids": list(removal),
        "restored_rooms": list(restored_w["rooms"].keys()),
        "world_version": restored_w.get("world_version", 1),
    }


@room_commit.serialized
def apply_world_expansion(
    data_dir: Path,
    *,
    room_spec: dict | None = None,
    connection_spec: dict | None = None,
    expected_world_version: int | None = None,
    origin_source: str = "kuangquanshui_autonomous",
    dry_run: bool = False,
    expansion_sha256: str = "",
    generator_decision: str = "",
) -> dict:
    """Transactionally validate & apply a new room and/or door/stairs connection with full roundtrip check
    and automatic pre-mutation snapshot for one-step group rollback."""
    before = _disk_structure(data_dir)
    folder = data_dir / "works" / "expansion_previews"
    if not dry_run:
        if not re.fullmatch("[0-9a-f]{64}", expansion_sha256):
            return {"ok": False, "execution_status": "expansion_preview_required"}
        path = folder / (expansion_sha256 + ".json")
        if not path.is_file():
            return {"ok": False, "execution_status": "expansion_preview_missing"}
        frozen = json.loads(path.read_text())
        if room_commit.fingerprint(frozen) != expansion_sha256 or frozen.get("before") != before:
            return {"ok": False, "execution_status": "expansion_preview_stale"}
        room_spec, connection_spec = frozen["room"], frozen["connection"]
        origin_source = frozen["origin"]
    if not room_spec and not connection_spec:
        return {"ok": False, "execution_status": "empty_expansion"}
    if ((room_spec is not None and not isinstance(room_spec, dict))
            or (connection_spec is not None and not isinstance(connection_spec, dict))):
        return {"ok": False, "execution_status": "invalid_expansion_spec"}
    room_spec = copy.deepcopy(room_spec)
    connection_spec = copy.deepcopy(connection_spec)
    w = load_world_index(data_dir)
    cur_ver = int(w.get("world_version", 1))
    if expected_world_version is not None and int(expected_world_version) != cur_ver:
        return {"ok": False, "execution_status": "world_version_conflict", "expected": expected_world_version, "actual": cur_ver}

    candidate_w = copy.deepcopy(w)
    layouts = {rid: load_room_layout_by_meta(data_dir, meta) for rid, meta in candidate_w["rooms"].items()}

    new_room_id = ""
    pending = folder / (expansion_sha256 + ".pending.json") if not dry_run else None
    if room_spec:
        if len(candidate_w["rooms"]) >= MAX_ROOMS:
            return {"ok": False, "execution_status": "room_limit_reached", "error": f"Max {MAX_ROOMS} rooms"}
        rid = _safe_id(room_spec.get("room_id", ""), "room")
        room_spec["room_id"] = rid
        room_path = data_dir / "rooms" / (rid + ".json")
        if (rid in candidate_w["rooms"] or room_path.is_symlink()
                or (room_path.exists() and (not pending or not pending.is_file()))):
            return {"ok": False, "execution_status": "room_id_exists", "error": f"Room {rid!r} already exists"}
        floor = int(room_spec.get("floor", 0))
        if floor < MIN_FLOOR or floor > MAX_FLOOR:
            return {"ok": False, "execution_status": "invalid_floor", "error": f"Floor must be in [{MIN_FLOOR}, {MAX_FLOOR}]"}
        if not connection_spec:
            return {"ok": False, "execution_status": "connection_required",
                    "error": "A new room needs a two-way connection to an existing room"}
        gs = room_spec.get("grid_size", room_spec.get("room_size", [8, 8]))
        if not _pair(gs):
            return {"ok": False, "execution_status": "invalid_grid_size", "error": "grid_size needs two integers"}
        gw, gd = int(gs[0]), int(gs[1])
        if gw < 4 or gw > 14 or gd < 4 or gd > 14:
            return {"ok": False, "execution_status": "invalid_grid_size", "error": "Room grid_size must be 4..14"}
        origin = room_spec.get("world_origin")
        if not (isinstance(origin, list) and len(origin) == 3):
            origin = [float(len(candidate_w["rooms"]) * 12.0), float(floor) * FLOOR_HEIGHT_M, 0.0]
        rel_file = f"rooms/{rid}.json"
        meta = {
            "room_id": rid,
            "name": str(room_spec.get("name", rid)).strip()[:40],
            "floor": floor,
            "grid_size": [gw, gd],
            "world_origin": [float(origin[0]), float(origin[1]), float(origin[2])],
            "layout_file": rel_file,
            "layout_version": 1,
            "theme": str(room_spec.get("theme", "cozy_wood")),
            "origin_source": origin_source,
            "created_at": _now_iso(),
        }
        if not isinstance(room_spec.get("items", []), list):
            return {"ok": False, "execution_status": "invalid_expansion_item"}
        new_layout = {
            "schema_version": 1,
            "room_id": rid,
            "grid_size": [gw, gd],
            "theme": meta["theme"],
            "layout_version": 1,
            "items": list(room_spec.get("items", [])),
        }
        seen_ids = set()
        for item in new_layout["items"]:
            if (not isinstance(item, dict) or not isinstance(item.get("id"), str)
                    or not _pair(item.get("grid")) or not _pair(item.get("footprint", [1, 1]))
                    or min(item.get("footprint", [1, 1])) < 1
                    or ("interact_cell" in item and not _pair(item["interact_cell"]))):
                return {"ok": False, "execution_status": "invalid_expansion_item",
                        "error": "An item needs id, grid [x,z] and positive footprint"}
        for item in new_layout["items"]:
            iid = item.get("id")
            if not iid or iid in seen_ids or item.get("module") or item.get("type") == "world_module":
                return {"ok": False, "execution_status": "invalid_expansion_item"}
            seen_ids.add(iid)
            col = room_sandbox.check_placement_collision(
                item["grid"], item.get("footprint", [1, 1]), layout=new_layout, ignore_id=iid,
                rotation=item.get("rotation", 0), voxels=item.get("voxels"))
            if not col.get("ok"):
                return {"ok": False, "execution_status": "expansion_placement_blocked", "error": col.get("error")}
            item.setdefault("interact_cell", col["interact_cell"])
        candidate_w["rooms"][rid] = meta
        layouts[rid] = new_layout
        new_room_id = rid

    new_conn_id = ""
    if connection_spec:
        if not all(_pair(connection_spec.get(k)) for k in ("from_cell", "to_cell")):
            return {"ok": False, "execution_status": "invalid_connection_cells",
                    "error": "connection_spec.from_cell and to_cell each need [x,z]"}
        cid = _safe_id(connection_spec.get("connection_id", ""), "conn")
        connection_spec["connection_id"] = cid
        if any(c.get("connection_id") == cid for c in candidate_w["connections"]):
            return {"ok": False, "execution_status": "connection_id_exists", "error": f"Connection {cid!r} exists"}
        conn = {
            "connection_id": cid,
            "kind": str(connection_spec.get("kind", connection_spec.get("type", "door"))).strip().lower(),
            "from_room": str(connection_spec.get("from_room", "main_room")),
            "from_cell": [int(connection_spec["from_cell"][0]), int(connection_spec["from_cell"][1])],
            "to_room": str(connection_spec.get("to_room", new_room_id)),
            "to_cell": [int(connection_spec["to_cell"][0]), int(connection_spec["to_cell"][1])],
            "width": int(connection_spec.get("width", 1)),
            "bidirectional": bool(connection_spec.get("bidirectional", True)),
        }
        v_conn = validate_connection(candidate_w, layouts, conn)
        if not v_conn.get("ok"):
            return {"ok": False, "execution_status": "connection_invalid", "error": v_conn["error"]}
        candidate_w["connections"].append(conn)
        new_conn_id = cid

    # Verify roundtrip reachability from main_room to the new room (if both room & connection exist)
    route_check = None
    if new_room_id and new_conn_id:
        main_walk = sorted(_walkable_set(layouts["main_room"]))
        new_walk = sorted(_walkable_set(layouts[new_room_id]))
        if not main_walk or not new_walk:
            return {"ok": False, "execution_status": "no_walkable_cells", "error": "Room has no walkable floor cells"}
        start_pt = [main_walk[len(main_walk) // 2][0], main_walk[len(main_walk) // 2][1]]
        end_pt = [new_walk[len(new_walk) // 2][0], new_walk[len(new_walk) // 2][1]]
        if new_room_id not in (conn["from_room"], conn["to_room"]) or not conn["bidirectional"]:
            return {"ok": False, "execution_status": "roundtrip_unreachable",
                    "error": "Connection must reach the new room in both directions"}
        landing = tuple(conn["to_cell"] if conn["to_room"] == new_room_id else conn["from_cell"])
        for item in new_layout["items"]:
            cell = item.get("interact_cell")
            if not _pair(cell) or not _single_room_bfs(new_layout, landing, tuple(cell)):
                return {"ok": False, "execution_status": "unreachable_interaction",
                        "error": "Cannot reach interaction cell for " + item["id"]}
        route_check = plan_cross_room_route(
            data_dir, "main_room", start_pt, new_room_id, end_pt,
            world=candidate_w, layouts=layouts, verify_roundtrip=True,
        )
        if not route_check.get("ok"):
            return {"ok": False, "execution_status": "roundtrip_unreachable", "error": route_check["error"]}

    if before != _disk_structure(data_dir):
        return {"ok": False, "execution_status": "world_changed_during_check"}
    if dry_run:
        frozen = {"room": room_spec, "connection": connection_spec, "before": before,
                  "origin": origin_source, "generator_decision": generator_decision}
        expansion_sha256 = room_commit.fingerprint(frozen)
        atomic_write_json(folder / (expansion_sha256 + ".json"), frozen)
        return {
            "ok": True,
            "dry_run": True,
            "execution_status": "expansion_preview_valid",
            "expansion_sha256": expansion_sha256,
            "world_version": cur_ver,
            "room_id": new_room_id,
            "connection_id": new_conn_id,
            "route_check": route_check,
        }

    # A room may have reached disk before its index. Only the exact frozen plan may resume.
    resume_room = False
    if new_room_id:
        marker = {"preview": expansion_sha256, "before": before, "room_id": new_room_id,
                  "layout": room_commit.fingerprint(layouts[new_room_id])}
        try:
            if pending.exists() and json.loads(pending.read_text()) != marker:
                return {"ok": False, "execution_status": "expansion_recovery_conflict"}
            if room_path.exists():
                if (not pending.is_file() or room_path.is_symlink()
                        or room_commit.fingerprint(json.loads(room_path.read_text())) != marker["layout"]):
                    return {"ok": False, "execution_status": "expansion_recovery_conflict"}
                resume_room = True
        except (OSError, ValueError):
            return {"ok": False, "execution_status": "expansion_recovery_conflict"}
    snap = save_world_snapshot(data_dir, note=f"before_expand:{new_room_id}:{new_conn_id}")
    candidate_w["world_version"] = cur_ver + 1
    if new_room_id:
        candidate_w["rooms"][new_room_id]["expansion_sha256"] = expansion_sha256
    archive = _snapshots_dir(data_dir) / (snap["snapshot_id"] + ".json")
    stored = json.loads(archive.read_text())
    if _structure(stored["world_index"], stored["room_layouts"]) != before:
        return {"ok": False, "execution_status": "world_changed_before_commit"}
    stored.update(before_sha256=before, after_sha256=_structure(candidate_w, layouts),
                  added_rooms=({new_room_id: room_commit.fingerprint(layouts[new_room_id])}
                               if new_room_id else {}))
    atomic_write_json(archive, stored)
    if new_room_id and not resume_room:
        atomic_write_json(pending, marker)
        save_room_layout_by_meta(data_dir, candidate_w["rooms"][new_room_id], layouts[new_room_id])
    save_world_index(data_dir, candidate_w)
    if _disk_structure(data_dir) != stored["after_sha256"]:
        return {"ok": False, "execution_status": "expansion_readback_failed",
                "rollback_snapshot_id": snap["snapshot_id"], "disk_state": "needs_recovery"}
    cleanup_pending = False
    if new_room_id:
        try:
            pending.unlink(missing_ok=True)
        except OSError:
            cleanup_pending = True
    return {
        "resumed_room_write": resume_room,
        "marker_cleanup_pending": cleanup_pending,
        "expansion_sha256": expansion_sha256,
        "generator_decision": frozen.get("generator_decision", ""),
        "ok": True,
        "execution_status": "world_expanded",
        "world_version": candidate_w["world_version"],
        "room_id": new_room_id,
        "connection_id": new_conn_id,
        "rollback_snapshot_id": snap["snapshot_id"],
        "route_check": route_check,
    }


@room_commit.serialized
def move_character_room(data_dir: Path, target_room: str, target_cell: list[int] | None = None,
                        *, observed_room="", observed_grid=None) -> dict:
    """Validate cross-room route and move character pose into target_room cleanly (saved across restarts)."""
    w = load_world_index(data_dir)
    if target_room not in w["rooms"]:
        return {"ok": False, "execution_status": "unknown_room", "error": f"Unknown room {target_room!r}"}
    cur_pose = w.get("character_pose", {"room_id": "main_room", "grid": [5, 5], "yaw_deg": 0.0})
    cur_room = str(cur_pose.get("room_id", "main_room"))
    if observed_room and observed_room != cur_room:
        return {"ok": False, "execution_status": "world_sync_pending", "error": "live_room_mismatch"}
    cur_cell = observed_grid if observed_room and _pair(observed_grid) else cur_pose.get("grid", [5, 5])
    if observed_room and target_room == cur_room:
        return {"ok": False, "execution_status": "already_in_room", "error": "No room switch required"}
    target_layout = load_room_layout_by_meta(data_dir, w["rooms"][target_room])
    if target_cell is None:
        walk = sorted(_walkable_set(target_layout))
        if not walk:
            return {"ok": False, "execution_status": "no_walkable_cell", "error": "Target room has no walkable cell"}
        center = tuple(int(n) // 2 for n in target_layout.get("grid_size", [10, 10]))
        if target_layout.get("home_suite") == 1 and center in walk:
            target_cell = list(center)
        else:
            target_cell = list(walk[len(walk) // 2])
    route = plan_cross_room_route(data_dir, cur_room, cur_cell, target_room, target_cell, world=w, verify_roundtrip=False)
    if not route.get("ok"):
        return {"ok": False, "execution_status": "route_blocked", "error": route.get("error", "")}
    w["active_room_id"] = target_room
    w["active_floor"] = int(w["rooms"][target_room].get("floor", 0))
    w["character_pose"] = {"room_id": target_room, "grid": [int(target_cell[0]), int(target_cell[1])], "yaw_deg": 0.0}
    save_world_index(data_dir, w)
    return {
        "ok": True,
        "execution_status": "entered_room",
        "room_id": target_room,
        "floor": w["active_floor"],
        "grid": w["character_pose"]["grid"],
        "route": route,
    }


def room_inventory(base):
    """Read current room IDs and item versions. Missing evidence never becomes an empty room."""
    index = _index_path(base)
    rooms = (json.loads(index.read_text())["rooms"] if index.exists()
             else {"main_room": {"layout_file": "room_layout.json"}})
    if not isinstance(rooms, dict) or not rooms:
        raise ValueError("invalid_world_index")
    result = {}
    for rid, meta in rooms.items():
        path = (base / meta["layout_file"]).resolve()
        path.relative_to(base.resolve())
        layout = json.loads(path.read_text())
        result[rid] = {item["id"]: item.get("source_sha256", "") for item in layout["items"]}
    return result


def summarize_world(data_dir: Path) -> dict:
    """Compact dynamic world overview for planning.py (replaces hardcoded 10x10 single-room text!)."""
    w = load_world_index(data_dir)
    cur_room = str(w.get("active_room_id", "main_room"))
    rooms_brief = []
    for rid, meta in w["rooms"].items():
        lay = load_room_layout_by_meta(data_dir, meta)
        free_cnt = len(_walkable_set(lay))
        rooms_brief.append({
            "room_id": rid,
            "name": meta.get("name", rid),
            "floor": int(meta.get("floor", 0)),
            "grid_size": meta.get("grid_size", [10, 10]),
            "item_count": len(lay.get("items", [])),
            "free_cell_count": free_cnt,
            "theme": meta.get("theme", "cozy_wood"),
        })
    return {
        "world_version": int(w.get("world_version", 1)),
        "active_room_id": cur_room,
        "active_floor": int(w.get("active_floor", 0)),
        "character_pose": w.get("character_pose", {"room_id": cur_room, "grid": [5, 5]}),
        "room_count": len(rooms_brief),
        "max_rooms": MAX_ROOMS,
        "allowed_floors": [MIN_FLOOR, MAX_FLOOR],
        "rooms": rooms_brief,
        "connections": w.get("connections", []),
    }
