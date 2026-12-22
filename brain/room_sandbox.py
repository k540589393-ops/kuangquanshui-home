#!/usr/bin/env python3
"""
《矿泉水的家》受限场景代码沙盒与撤销系统 (Restricted Voxel Scene-Code Sandbox & Undo Stack)

借鉴 Pantheon 的自主造物 + 撤销思路：
  - 允许矿泉水自己写一小段受限场景代码，只开放纯几何体素函数：
      box(x0, y0, z0, x1, y1, z1, color, emissive=False)
      voxel(x, y, z, color, emissive=False)
      clear(x0, y0, z0, x1, y1, z1)
  - 通过 Python AST 严格静态白名单校验：禁止 import、属性访问、函数/类定义、while 循环、
    下划线名称与任何文件/网络/系统操作，并限制坐标范围与最大体素数。
  - 每次装进房间前自动压入撤销栈（data/undo_stack/），源码存档至 data/works/room_scripts/，
    体素物件写入 data/room_layout.json 并热更新到桌面 3D 小屋（重启后仍在）。
  - 人类随时可一键 undo 回滚到改造前状态。
"""

from __future__ import annotations

import argparse
import room_commit
import ast
from collections import deque
import datetime
import hashlib
import json
import math
import os
import re
import tempfile
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
LAYOUT_PATH = DATA_DIR / "room_layout.json"
UNDO_DIR = DATA_DIR / "undo_stack"
SCRIPTS_DIR = DATA_DIR / "works" / "room_scripts"
BRIDGE_URL = os.environ.get("KQS_ROOM_URL", "http://127.0.0.1:17890").rstrip("/")

ALLOWED_CALLS = {
    "box", "hollow_box", "voxel", "clear",
    "line", "cylinder", "sphere", "ellipsoid", "taper", "curve", "copy_region", "paint_region",
    "rotate_y", "mirror", "translate", "recolor",
    "range", "min", "max", "abs", "int", "round",
}
ALLOWED_NODES = (
    ast.Module,
    ast.Expr,
    ast.Assign,
    ast.AugAssign,
    ast.For,
    ast.If,
    ast.Call,
    ast.Name,
    ast.Load,
    ast.Store,
    ast.Constant,
    ast.UnaryOp,
    ast.UAdd,
    ast.USub,
    ast.BinOp,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.FloorDiv,
    ast.Mod,
    ast.Compare,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.BoolOp,
    ast.And,
    ast.Or,
    ast.keyword,
    ast.Tuple,
    ast.List,
)
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
MAX_VOXELS = 600


def validate_scene_code(code: str) -> ast.Module:
    if len(code) > 4000:
        raise ValueError("Scene code exceeds 4000 char safety limit")
    tree = ast.parse(code, mode="exec")
    for node in ast.walk(tree):
        if not isinstance(node, ALLOWED_NODES):
            raise ValueError(f"Disallowed syntax in sandbox: {type(node).__name__}")
        if isinstance(node, ast.Name):
            if node.id.startswith("_"):
                raise ValueError(f"Disallowed identifier: {node.id}")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in ALLOWED_CALLS:
                raise ValueError(f"Disallowed function call in sandbox (allowed: {sorted(ALLOWED_CALLS)})")
    return tree


def _voxel_stats(voxels: list[list]) -> dict:
    if not voxels:
        return {"voxel_count": 0, "bounds": None, "palette": [], "emissive_count": 0}
    xs = [v[0] for v in voxels]
    ys = [v[1] for v in voxels]
    zs = [v[2] for v in voxels]
    palette = sorted({str(v[3]) for v in voxels})
    emissive_count = sum(1 for v in voxels if bool(v[4]))
    return {
        "voxel_count": len(voxels),
        "bounds": {
            "min": [min(xs), min(ys), min(zs)],
            "max": [max(xs), max(ys), max(zs)],
            "size": [max(xs) - min(xs) + 1, max(ys) - min(ys) + 1, max(zs) - min(zs) + 1],
        },
        "palette": palette,
        "emissive_count": emissive_count,
    }


def model_metrics(voxels, footprint):
    """Geometry only. Face-disconnected pieces may be deliberate, including suspended details."""
    if not voxels:
        return {}
    cells = {tuple(v[:3]) for v in voxels}
    remaining = set(cells)
    pieces = []
    while remaining:
        seed = remaining.pop()
        stack = [seed]
        low = seed
        count = 0
        while stack:
            x, y, z = stack.pop()
            count += 1
            if (y, x, z) < (low[1], low[0], low[2]):
                low = (x, y, z)
            for adj in ((x-1,y,z), (x+1,y,z), (x,y-1,z), (x,y+1,z), (x,y,z-1), (x,y,z+1)):
                if adj in remaining:
                    remaining.remove(adj)
                    stack.append(adj)
        pieces.append((count, low))
    bounds = _voxel_stats(voxels)["bounds"]
    span = [bounds["max"][i] // 10 + 1 for i in (0, 2)]
    airborne = sorted((n, p) for n, p in pieces if p[1] > 0)
    return {
        "bounds": bounds, "count": len(cells), "remaining": MAX_VOXELS - len(cells),
        "min_footprint_at_origin": span,
        "extends_footprint": any(need > int(got) for need, got in zip(span, footprint)),
        "ground_contacts": sum(y == 0 for _, y, _ in cells),
        "face_components": len(pieces), "components_off_ground": len(airborne),
        "off_ground_samples": [{"size": n, "lowest": list(p)} for n,p in airborne[:3]],
        "colors": len({v[3] for v in voxels}), "emissive": sum(bool(v[4]) for v in voxels),
    }


def compile_scene_code(code: str, *, furniture: bool = False) -> list[list]:
    """Safely executes validated restricted voxel DSL and returns [[x,y,z,'#RRGGBB',emissive], ...]."""
    limit = 3072 if furniture else MAX_VOXELS
    tree = validate_scene_code(code)
    grid: dict[tuple[int, int, int], tuple[str, bool]] = {}

    def _check_coord(x: int, y: int, z: int) -> tuple[int, int, int]:
        ix, iy, iz = int(x), int(y), int(z)
        if not (0 <= ix <= 19 and 0 <= iy <= 24 and 0 <= iz <= 19):
            raise ValueError(f"Voxel coordinate out of bounds (0..19, 0..24, 0..19): {(ix, iy, iz)}")
        return ix, iy, iz

    def _check_color(color: str) -> str:
        c = str(color).strip()
        if not HEX_RE.match(c):
            raise ValueError(f"Invalid hex color: {c}")
        return c.upper()

    def fn_voxel(x: int, y: int, z: int, color: str, emissive: bool = False) -> None:
        pos = _check_coord(x, y, z)
        col = _check_color(color)
        if pos not in grid and len(grid) >= limit:
            raise ValueError(f"Exceeded max voxel limit ({limit})")
        grid[pos] = (col, bool(emissive))

    def fn_box(x0: int, y0: int, z0: int, x1: int, y1: int, z1: int, color: str, emissive: bool = False) -> None:
        ax, ay, az = _check_coord(x0, y0, z0)
        bx, by, bz = _check_coord(x1, y1, z1)
        col = _check_color(color)
        for x in range(min(ax, bx), max(ax, bx) + 1):
            for y in range(min(ay, by), max(ay, by) + 1):
                for z in range(min(az, bz), max(az, bz) + 1):
                    pos = (x, y, z)
                    if pos not in grid and len(grid) >= limit:
                        raise ValueError(f"Exceeded max voxel limit ({limit})")
                    grid[pos] = (col, bool(emissive))

    def fn_clear(x0: int, y0: int, z0: int, x1: int, y1: int, z1: int) -> None:
        ax, ay, az = _check_coord(x0, y0, z0)
        bx, by, bz = _check_coord(x1, y1, z1)
        for x in range(min(ax, bx), max(ax, bx) + 1):
            for y in range(min(ay, by), max(ay, by) + 1):
                for z in range(min(az, bz), max(az, bz) + 1):
                    grid.pop((x, y, z), None)

    def fn_hollow_box(x0: int, y0: int, z0: int, x1: int, y1: int, z1: int, color: str, emissive: bool = False, thickness: int = 1) -> None:
        ax, ay, az = _check_coord(x0, y0, z0)
        bx, by, bz = _check_coord(x1, y1, z1)
        t = max(1, int(thickness))
        x_lo, x_hi = min(ax, bx), max(ax, bx)
        y_lo, y_hi = min(ay, by), max(ay, by)
        z_lo, z_hi = min(az, bz), max(az, bz)
        col = _check_color(color)
        for x in range(x_lo, x_hi + 1):
            for y in range(y_lo, y_hi + 1):
                for z in range(z_lo, z_hi + 1):
                    on_shell = (
                        x - x_lo < t or x_hi - x < t
                        or y - y_lo < t or y_hi - y < t
                        or z - z_lo < t or z_hi - z < t
                    )
                    if on_shell:
                        fn_voxel(x, y, z, col, emissive)

    def fn_line(x0: int, y0: int, z0: int, x1: int, y1: int, z1: int, color: str, emissive: bool = False) -> None:
        ax, ay, az = _check_coord(x0, y0, z0)
        bx, by, bz = _check_coord(x1, y1, z1)
        col = _check_color(color)
        steps = max(abs(bx - ax), abs(by - ay), abs(bz - az), 1)
        for i in range(steps + 1):
            t = i / steps
            fn_voxel(round(ax + (bx - ax) * t), round(ay + (by - ay) * t), round(az + (bz - az) * t), col, emissive)

    def fn_cylinder(cx: int, y0: int, cz: int, radius: float, height: int, color: str, emissive: bool = False, hollow: bool = False) -> None:
        col = _check_color(color)
        r = max(0.5, min(float(radius), 9.5))
        h = max(1, min(int(height), 24))
        icx, iy0, icz = int(cx), int(y0), int(cz)
        r_int = int(r) + 1
        r2 = r * r
        inner2 = max(0.0, (r - 1.0) ** 2)
        for dy in range(h):
            y = iy0 + dy
            for dx in range(-r_int, r_int + 1):
                for dz in range(-r_int, r_int + 1):
                    d2 = dx * dx + dz * dz
                    if d2 <= r2 and (not hollow or d2 >= inner2 or dy == 0 or dy == h - 1):
                        nx, nz = icx + dx, icz + dz
                        if 0 <= nx <= 19 and 0 <= y <= 24 and 0 <= nz <= 19:
                            fn_voxel(nx, y, nz, col, emissive)

    def fn_sphere(cx: int, cy: int, cz: int, radius: float, color: str, emissive: bool = False, hollow: bool = False) -> None:
        col = _check_color(color)
        r = max(0.5, min(float(radius), 8.0))
        icx, icy, icz = int(cx), int(cy), int(cz)
        r_int = int(r) + 1
        r2 = r * r
        inner2 = max(0.0, (r - 1.0) ** 2)
        for dx in range(-r_int, r_int + 1):
            for dy in range(-r_int, r_int + 1):
                for dz in range(-r_int, r_int + 1):
                    d2 = dx * dx + dy * dy + dz * dz
                    if d2 <= r2 and (not hollow or d2 >= inner2):
                        nx, ny, nz = icx + dx, icy + dy, icz + dz
                        if 0 <= nx <= 19 and 0 <= ny <= 24 and 0 <= nz <= 19:
                            fn_voxel(nx, ny, nz, col, emissive)

    def _point(value):
        if not isinstance(value, (tuple, list)) or len(value) != 3 or not all(type(v) is int for v in value):
            raise ValueError("Expected an integer (x,y,z) triple")
        return _check_coord(*value)

    def fn_ellipsoid(cx, cy, cz, rx, ry, rz, color, emissive=False, hollow=False):
        center = _point((cx, cy, cz))
        radii = (float(rx), float(ry), float(rz))
        if not all(0.5 <= r <= 12 for r in radii):
            raise ValueError("ellipsoid radii must be between 0.5 and 12")
        extents = tuple(math.floor(r) for r in radii)
        for sign in (-1, 1):
            _check_coord(*(c + sign * d for c, d in zip(center, extents)))
        col = _check_color(color)
        def inside(x, y, z):
            return (x / radii[0])**2 + (y / radii[1])**2 + (z / radii[2])**2 <= 1.0 + 1e-12
        dx, dy, dz = extents
        for x in range(-dx, dx + 1):
            for y in range(-dy, dy + 1):
                for z in range(-dz, dz + 1):
                    if not inside(x, y, z):
                        continue
                    if (hollow and inside(abs(x) + 1, y, z) and inside(x, abs(y) + 1, z)
                            and inside(x, y, abs(z) + 1)):
                        continue
                    fn_voxel(cx + x, cy + y, cz + z, col, emissive)

    def fn_taper(cx, y0, cz, r0, r1, height, color, emissive=False, hollow=False):
        """Two endpoint radii in voxel units. Hollow sections are open at both ends."""
        _point((cx, y0, cz))
        if type(height) is not int or not 2 <= height <= 25:
            raise ValueError("taper height must be 2..25 layers")
        bottom, top = float(r0), float(r1)
        if not (0 <= bottom <= 9.5 and 0 <= top <= 9.5):
            raise ValueError("taper radii must be 0..9.5")
        d = math.floor(max(bottom, top))
        _check_coord(cx - d, y0, cz - d)
        _check_coord(cx + d, y0 + height - 1, cz + d)
        col = _check_color(color)
        for i in range(height):
            r = (bottom * (height - 1 - i) + top * i) / (height - 1)
            for x in range(-d, d + 1):
                for z in range(-d, d + 1):
                    dist = x*x + z*z
                    if dist <= r*r and (not hollow or dist + 2*max(abs(x), abs(z)) + 1 > r*r):
                        fn_voxel(cx + x, y0 + i, cz + z, col, emissive)

    def fn_curve(start, control, end, color, emissive=False):
        a, b, c = map(_point, (start, control, end))
        col = _check_color(color)
        # Quadratic Bézier. Bound the change on each axis to half a voxel per sample.
        steps = max(1, 4 * max(max(abs(x-y), abs(y-z)) for x,y,z in zip(a,b,c)))
        for i in range(steps + 1):
            t = i / steps
            pos = [round((1-t)**2*x + 2*(1-t)*t*y + t*t*z) for x,y,z in zip(a,b,c)]
            fn_voxel(*pos, col, emissive)

    def _region(lo, hi):
        a, b = _point(lo), _point(hi)
        # Snapshot before writing, even for overlapping copies.
        return [(p, value) for p, value in grid.items()
                if all(min(u,v) <= n <= max(u,v) for n,u,v in zip(p,a,b))]

    def fn_copy_region(lo, hi, offset):
        if not isinstance(offset, (tuple, list)) or len(offset) != 3 or not all(type(i) is int for i in offset):
            raise ValueError("copy_region offset must be an integer (dx,dy,dz)")
        for pos, (col, em) in _region(lo, hi):
            fn_voxel(*(n + d for n, d in zip(pos, offset)), col, em)

    def fn_paint_region(lo, hi, color, emissive=None):
        col = _check_color(color)
        for pos, (_, em) in _region(lo, hi):
            grid[pos] = (col, em if emissive is None else bool(emissive))

    def fn_rotate_y(quarters: int = 1, cx: int | None = None, cz: int | None = None) -> None:
        if not grid:
            return
        q = int(quarters) % 4
        if q == 0:
            return
        xs = [p[0] for p in grid]
        zs = [p[2] for p in grid]
        pcx = float(cx) if cx is not None else (min(xs) + max(xs)) / 2.0
        pcz = float(cz) if cz is not None else (min(zs) + max(zs)) / 2.0
        # Alternate the half-step on implicit mixed-parity centers to avoid drift over four turns.
        tx, tz = pcx, pcz
        if cx is None and cz is None and q % 2 and pcx % 1 != pcz % 1:
            tx += 0.5 if pcx.is_integer() else -0.5
            tz += 0.5 if pcz.is_integer() else -0.5
        new_grid: dict[tuple[int, int, int], tuple[str, bool]] = {}
        for (x, y, z), val in grid.items():
            rx, rz = x - pcx, z - pcz
            for _ in range(q):
                rx, rz = -rz, rx
            # Half-cell pivots require the same tie break for every voxel.
            nx, nz = math.floor(rx + tx + 0.5), math.floor(rz + tz + 0.5)
            pos = _check_coord(nx, y, nz)
            new_grid[pos] = val
        grid.clear()
        grid.update(new_grid)

    def fn_mirror(axis: str = "x", center: int | None = None) -> None:
        if not grid:
            return
        ax = str(axis).lower().strip()
        if ax not in ("x", "z"):
            raise ValueError("mirror axis must be 'x' or 'z'")
        vals = [p[0] if ax == "x" else p[2] for p in grid]
        c = float(center) if center is not None else (min(vals) + max(vals)) / 2.0
        additions: dict[tuple[int, int, int], tuple[str, bool]] = {}
        for (x, y, z), val in grid.items():
            if ax == "x":
                pos = _check_coord(int(round(2 * c - x)), y, z)
            else:
                pos = _check_coord(x, y, int(round(2 * c - z)))
            additions[pos] = val
        for pos, val in additions.items():
            if pos not in grid and len(grid) >= limit:
                raise ValueError(f"Exceeded max voxel limit ({limit}) during mirror")
            grid[pos] = val

    def fn_translate(dx: int, dy: int, dz: int) -> None:
        if not grid:
            return
        idx, idy, idz = int(dx), int(dy), int(dz)
        new_grid: dict[tuple[int, int, int], tuple[str, bool]] = {}
        for (x, y, z), val in grid.items():
            pos = _check_coord(x + idx, y + idy, z + idz)
            new_grid[pos] = val
        grid.clear()
        grid.update(new_grid)

    def fn_recolor(old_color: str, new_color: str, emissive: bool | None = None) -> None:
        old_c = _check_color(old_color)
        new_c = _check_color(new_color)
        for pos, (col, em) in list(grid.items()):
            if col == old_c:
                grid[pos] = (new_c, bool(emissive) if emissive is not None else em)

    def safe_range(*args):
        r = range(*args)
        if len(r) > 64:
            raise ValueError("range() length cannot exceed 64 inside sandbox")
        return r

    safe_globals = {
        "__builtins__": {},
        "box": fn_box,
        "hollow_box": fn_hollow_box,
        "voxel": fn_voxel,
        "clear": fn_clear,
        "line": fn_line,
        "cylinder": fn_cylinder,
        "sphere": fn_sphere,
        "ellipsoid": fn_ellipsoid,
        "taper": fn_taper,
        "curve": fn_curve,
        "copy_region": fn_copy_region,
        "paint_region": fn_paint_region,
        "rotate_y": fn_rotate_y,
        "mirror": fn_mirror,
        "translate": fn_translate,
        "recolor": fn_recolor,
        "range": safe_range,
        "min": min,
        "max": max,
        "abs": abs,
        "int": int,
        "round": round,
    }
    exec(compile(tree, "<room_sandbox>", "exec"), safe_globals, {})

    voxels = [[x, y, z, col, emit] for (x, y, z), (col, emit) in sorted(grid.items())]
    if not voxels:
        raise ValueError("Scene code produced zero voxels")
    return voxels


def _http_post(path: str, payload: dict) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        BRIDGE_URL + path,
        data=data,
        headers={"Content-Type": "application/json; charset=utf-8", "Accept": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5.0) as resp:
        return json.loads(resp.read().decode("utf-8"))


def resolve_room_target(data_dir: Path | None = None, room_id: str | None = None) -> tuple[str, Path, dict]:
    """Single authoritative room-scope resolver.
    - When `world_index.json` exists: resolves explicit `room_id` or `active_room_id` to its exact layout file.
    - When `world_index.json` is absent (legacy single-room save): returns `("main_room", base / "room_layout.json", {})`.
    """
    base = data_dir or DATA_DIR
    idx_path = base / "world_index.json"
    if idx_path.exists():
        try:
            idx = json.loads(idx_path.read_text(encoding="utf-8"))
        except Exception:
            idx = {}
        rooms = idx.get("rooms") if isinstance(idx, dict) else None
        if isinstance(rooms, dict) and rooms:
            target_rid = str(room_id or idx.get("active_room_id") or "main_room").strip() or "main_room"
            if target_rid in rooms and isinstance(rooms[target_rid], dict):
                rel = str(rooms[target_rid].get("layout_file") or "room_layout.json").lstrip("/")
                return target_rid, base / rel, idx
            if room_id:
                raise KeyError(f"Unknown room_id: {target_rid}")
            first_rid = next(iter(rooms.keys()))
            rel = str(rooms[first_rid].get("layout_file") or "room_layout.json").lstrip("/")
            return first_rid, base / rel, idx
    if room_id and room_id != "main_room":
        raise KeyError(f"Unknown room_id in single-room mode: {room_id}")
    return "main_room", base / "room_layout.json", {}


def _sync_world_index_layout_version(base: Path, room_id: str, new_version: int) -> None:
    idx_path = base / "world_index.json"
    if not idx_path.exists():
        return
    try:
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
    except Exception:
        return
    rooms = idx.get("rooms") if isinstance(idx, dict) else None
    if isinstance(rooms, dict) and room_id in rooms and isinstance(rooms[room_id], dict):
        rooms[room_id]["layout_version"] = int(new_version)
        _atomic_write_text(idx_path, json.dumps(idx, ensure_ascii=False, indent=2))


def push_undo_checkpoint(label: str, data_dir: Path | None = None, room_id: str | None = None) -> str:
    base = data_dir or DATA_DIR
    undo_dir = base / "undo_stack"
    rid, layout_path, _ = resolve_room_target(base, room_id)
    undo_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    safe_label = re.sub(r"[^a-zA-Z0-9_-]", "_", label)[:32]
    ckpt_path = undo_dir / f"{ts}_{safe_label}.json"
    if layout_path.exists():
        doc = json.loads(layout_path.read_text(encoding="utf-8"))
        if isinstance(doc, dict):
            doc["_undo_room_id"] = rid
            doc["_undo_layout_file"] = str(layout_path.relative_to(base))
            from home_storage import atomic_write_json
            atomic_write_json(ckpt_path, doc)
        else:
            ckpt_path.write_text(layout_path.read_text(encoding="utf-8"), encoding="utf-8")
    return str(ckpt_path)


def get_free_cells(layout: dict | None = None) -> list[list[int]]:
    """Returns cells that are unoccupied AND not reserved as any item's interact_cell."""
    if layout is None:
        layout = json.loads(LAYOUT_PATH.read_text(encoding="utf-8"))
    gs = layout.get("grid_size", [10, 10])
    gw, gd = int(gs[0]), int(gs[1])
    blocked = set()
    for it in layout.get("items", []):
        for cell in _solid_cells_of_item(it):
            blocked.add(cell)
        ic = it.get("interact_cell")
        if isinstance(ic, list) and len(ic) == 2 and not bool(it.get("walkable", False)):
            blocked.add((int(ic[0]), int(ic[1])))
    return [[x, z] for x in range(gw) for z in range(gd) if (x, z) not in blocked]


def _needs_live_room(base: Path, sync_room: bool, http_fn=None) -> bool:
    if not sync_room:
        return False
    if http_fn is not None and getattr(http_fn, "__name__", "") != "_http_json":
        return True
    # The heartbeat always passes DATA_DIR explicitly. A temporary room must never
    # contact the live Godot bridge, even when a caller leaves sync_room enabled.
    return base.resolve() == DATA_DIR.resolve()


def _confirm_layout(
    base: Path,
    layout: dict,
    sync_room: bool,
    *,
    room_id: str = "main_room",
    layout_path: Path | None = None,
    http_fn=None,
) -> dict:
    """Keep persistence, reload acknowledgement and Godot readback separate, scoped to the exact target room."""
    target_path = layout_path or (base / "room_layout.json")
    disk = json.loads(target_path.read_text(encoding="utf-8"))
    result = {
        "room_id": room_id,
        "layout_file": str(target_path.relative_to(base)) if target_path.is_relative_to(base) else target_path.name,
        "disk_verified": disk == layout,
        "isolated": base.resolve() != DATA_DIR.resolve(),
        "synced": False,
        "verified": False,
        "skipped": True,
    }
    if disk != layout:
        return {**result, "ok": False, "error": "disk_layout_mismatch"}
    if not _needs_live_room(base, sync_room, http_fn):
        return {**result, "ok": True}
    result["skipped"] = False
    try:
        reload_ep = "/sync_world" if (base / "world_index.json").exists() else "/reload_layout"
        if http_fn is not None:
            ack = http_fn("POST", reload_ep, {})
            state = http_fn("GET", "/state", None)
        else:
            ack = _http_post(reload_ep, {})
            state = _http_get("/state")
        if not isinstance(ack, dict) or not ack.get("ok"):
            return {**result, "ok": False, "error": "reload_rejected"}
        if not isinstance(state, dict) or not state.get("ok"):
            return {**result, "ok": False, "error": "live_state_unavailable"}
        live_rid = str(state.get("active_room_id") or "main_room")
        if state.get("module_errors"):
            return {**result, "ok": False, "error": "live_module_load_failed",
                    "module_errors": state["module_errors"]}
        if live_rid != room_id or state.get("room_layout") != layout:
            return {**result, "ok": False, "error": "live_layout_mismatch"}
    except Exception as exc:
        return {**result, "ok": False, "error": str(exc)}
    return {
        **result,
        "ok": True,
        "synced": True,
        "verified": True,
        "live_room_id": live_rid,
        "live_item_versions": {
            str(item["id"]): item["source_sha256"]
            for item in (state.get("room_layout") or {}).get("items", [])
            if item.get("source_sha256") and item.get("id")
        } if live_rid == room_id else {},
        "live_item_count": len(layout.get("items", [])),
    }


def retired_fixture(item: dict) -> bool:
    """Read old layouts without treating a retired built-in as editable furniture."""
    return item.get("type") == "toilet"


@room_commit.serialized
def move_item_validated(
    item_id: str,
    new_grid: list[int],
    rotation: int | None = None,
    expected_version: int | None = None,
    data_dir: Path | None = None,
    sync_room: bool = True,
    room_id: str | None = None,
    http_fn=None,
) -> dict:
    """Shared validated move: checks layout_version conflict, item lock, bounds, collisions, interact_cells, and BFS reachability."""
    base = data_dir or DATA_DIR
    try:
        rid, layout_path, _ = resolve_room_target(base, room_id)
    except KeyError as exc:
        return {"ok": False, "error": str(exc)}
    layout = json.loads(layout_path.read_text(encoding="utf-8"))
    cur_ver = int(layout.get("layout_version", 1))
    if expected_version is not None and int(expected_version) != cur_ver:
        return {
            "ok": False,
            "room_id": rid,
            "conflict": "version_mismatch",
            "expected_version": expected_version,
            "current_version": cur_ver,
            "error": f"Layout version changed ({expected_version} != {cur_ver}); re-evaluate before moving.",
        }
    items = layout.get("items", [])
    target = next((it for it in items if str(it.get("id", "")) == item_id), None)
    if target is None or retired_fixture(target):
        return {"ok": False, "room_id": rid, "error": f"Item not found in {rid}: {item_id}"}
    if target.get("locked") or target.get("owner_locked"):
        return {
            "ok": False,
            "room_id": rid,
            "conflict": "item_locked",
            "id": item_id,
            "error": f"Item {item_id} is locked and cannot be moved.",
        }
    fp = target.get("footprint", [1, 1])
    eff_rot = int(rotation) if rotation is not None else int(target.get("rotation", 0))
    check = check_placement_collision(
        new_grid,
        fp,
        layout=layout,
        ignore_id=item_id,
        rotation=eff_rot,
        voxels=target.get("voxels"),
        entrances=connection_cells(resolve_room_target(base, rid)[2], rid),
    )
    if not check.get("ok"):
        return check
    conflict = edit_conflict(base, rid, layout, sync_room, occupied=check["occupied_cells"], item_id=item_id)
    if conflict:
        return {"ok": False, "conflict": conflict, "room_id": rid}
    old_grid = list(target.get("grid", [0, 0]))
    undo_file = push_undo_checkpoint(f"move_{item_id}", data_dir=base, room_id=rid)
    target["grid"] = [int(new_grid[0]), int(new_grid[1])]
    target["interact_cell"] = check["interact_cell"]
    if rotation is not None:
        target["rotation"] = int(rotation)
    layout["layout_version"] = cur_ver + 1
    room_commit.seal(undo_file, layout)
    _atomic_write_text(layout_path, json.dumps(layout, ensure_ascii=False, indent=2))
    _sync_world_index_layout_version(base, rid, layout["layout_version"])
    reload_res = _confirm_layout(base, layout, sync_room, room_id=rid, layout_path=layout_path, http_fn=http_fn)
    return {
        "ok": reload_res["ok"],
        **({"conflict": "move_unconfirmed"} if not reload_res["ok"] else {}),
        "room_id": rid,
        "id": item_id,
        "old_grid": old_grid,
        "grid": target["grid"],
        "interact_cell": target["interact_cell"],
        "layout_version": layout["layout_version"],
        "live_reload": reload_res,
    }


def _http_get(path: str) -> dict:
    from resident_window import internal_view
    view = internal_view(DATA_DIR, BRIDGE_URL + path, 5.0)
    if view is not None:
        return view
    req = urllib.request.Request(
        BRIDGE_URL + path,
        headers={"Accept": "application/json"},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=5.0) as resp:
        return json.loads(resp.read().decode("utf-8"))


@room_commit.serialized
def remove_item_validated(
    item_id: str,
    expected_version: int | None = None,
    data_dir: Path | None = None,
    sync_room: bool = True,
    room_id: str | None = None,
    http_fn=None,
) -> dict:
    """Validated removal of an unlocked item with optimistic version lock, undo checkpoint, and live readback."""
    base = data_dir or DATA_DIR
    try:
        rid, layout_path, _ = resolve_room_target(base, room_id)
    except KeyError as exc:
        return {"ok": False, "error": str(exc)}
    layout = json.loads(layout_path.read_text(encoding="utf-8"))
    cur_ver = int(layout.get("layout_version", 1))
    if expected_version is not None and int(expected_version) != cur_ver:
        return {
            "ok": False,
            "room_id": rid,
            "conflict": "version_mismatch",
            "expected_version": expected_version,
            "current_version": cur_ver,
            "error": f"Layout version changed ({expected_version} != {cur_ver}); re-evaluate before removing.",
        }
    items = layout.get("items", [])
    target = next((it for it in items if str(it.get("id", "")) == item_id), None)
    if target is None or retired_fixture(target):
        return {"ok": False, "room_id": rid, "error": f"Item not found in {rid}: {item_id}"}
    if target.get("piece_id") or (layout.get("home_suite") and target.get("type") in ("computer","storage_box","archive_cabinet","display_case","reading_sofa")):
        return {"ok":False,"error":"Use workshop pack to preserve this piece"}
    if target.get("locked") or target.get("owner_locked"):
        return {
            "ok": False,
            "room_id": rid,
            "conflict": "item_locked",
            "id": item_id,
            "error": f"Item {item_id} is locked and cannot be removed.",
        }
    conflict = edit_conflict(base, rid, layout, sync_room, item_id=item_id)
    if conflict:
        return {"ok": False, "conflict": conflict, "room_id": rid}
    undo_file = push_undo_checkpoint(f"remove_{item_id}", data_dir=base, room_id=rid)
    layout["items"] = [it for it in items if str(it.get("id", "")) != item_id]
    layout["layout_version"] = cur_ver + 1
    room_commit.seal(undo_file, layout)
    _atomic_write_text(layout_path, json.dumps(layout, ensure_ascii=False, indent=2))
    _sync_world_index_layout_version(base, rid, layout["layout_version"])
    confirm = _confirm_layout(base, layout, sync_room, room_id=rid, layout_path=layout_path, http_fn=http_fn)
    return {
        "ok": confirm["ok"],
        **({"error": confirm["error"], "conflict": "remove_unconfirmed"} if not confirm["ok"] else {}),
        "room_id": rid,
        "id": item_id,
        "removed_name": target.get("name", item_id),
        "layout_version": layout["layout_version"],
        "undo_checkpoint": undo_file,
        "live_readback": confirm,
    }


@room_commit.serialized
def build_and_install_from_code(
    item_id: str,
    name: str,
    grid_xy: list[int],
    code: str,
    proposal: str = "",
    footprint: list[int] | None = None,
    rotation: int = 0,
    interact_label: str = "",
    interact_pose: str = "idle",
    walkable: bool = False,
    expected_version: int | None = None,
    preview_only: bool = False,
    data_dir: Path | None = None,
    sync_room: bool = True,
    room_id: str | None = None,
    http_fn=None,
    preview_binding: dict | None = None,
) -> dict:
    base = data_dir or DATA_DIR
    try:
        rid, layout_path, _ = resolve_room_target(base, room_id)
    except KeyError as exc:
        return {"ok": False, "stage": "room_check", "error": str(exc)}
    scripts_dir = base / "works" / "room_scripts"
    layout_doc = json.loads(layout_path.read_text(encoding="utf-8")) if layout_path.exists() else None
    cur_ver = int((layout_doc or {}).get("layout_version", 1))
    if expected_version is not None and int(expected_version) != cur_ver:
        return {
            "ok": False,
            "stage": "version_check",
            "conflict": "version_mismatch",
            "expected_version": expected_version,
            "current_version": cur_ver,
            "error": f"Layout version changed ({expected_version} != {cur_ver}); re-evaluate before installing.",
        }

    # Prevent overwriting a locked existing item
    if layout_doc:
        existing = next((it for it in layout_doc.get("items", []) if str(it.get("id", "")) == item_id), None)
        if existing and (existing.get("locked") or existing.get("owner_locked")):
            return {
                "ok": False,
                "stage": "lock_check",
                "conflict": "item_locked",
                "id": item_id,
                "error": f"Existing item {item_id} is locked and cannot be overwritten.",
            }

    voxels = compile_scene_code(code)
    stats = _voxel_stats(voxels)
    source_sha256 = hashlib.sha256(code.encode("utf-8")).hexdigest()[:16]
    fp = footprint or [1, 1]
    if preview_only:
        stats["model_metrics"] = model_metrics(voxels, fp)
    collision = check_placement_collision(
        grid_xy,
        fp,
        layout=layout_doc,
        ignore_id=item_id,
        rotation=int(rotation),
        voxels=voxels,
        entrances=connection_cells(resolve_room_target(base, rid)[2], rid),
    )
    if not collision.get("ok"):
        return {
            "ok": False,
            "stage": "collision_check",
            "id": item_id,
            "source_sha256": source_sha256,
            **stats,
            **collision,
        }
    stamp = room_commit.binding(base, rid)
    if room_commit.fingerprint(layout_doc) != stamp["layout_sha256"]:
        return {"ok": False, "conflict": "layout_changed_during_check"}
    placement = room_commit.fingerprint([item_id, name, grid_xy, fp, rotation, code, proposal,
                                         interact_label, interact_pose, walkable])
    receipt = {"room": stamp, "placement": placement, "geometry": room_commit.fingerprint(voxels)}
    # Old previews without a geometry fingerprint remain usable for unchanged operators.
    if preview_binding and "geometry" not in preview_binding and "rotate_y" not in code:
        receipt.pop("geometry")
    if preview_binding is not None and (preview_binding != receipt or
            not room_commit.unchanged(base, stamp, sync_room, http_fn)):
        return {"ok": False, "conflict": "preview_outdated", "error": "Re-preview before publishing"}
    if preview_only:
        # The room can show this exact geometry later without executing a draft again.
        from home_storage import atomic_write_json
        try:
            atomic_write_json(base / "showcase" / "geometry" / (source_sha256 + ".json"), {"voxels": voxels})
        except OSError:
            pass  # Optional display cache must not block modelling.
        return {
            "ok": True,
            "preview_only": True,
            "preview_binding": receipt,
            "id": item_id,
            "name": name,
            "grid": [int(grid_xy[0]), int(grid_xy[1])],
            "footprint": fp,
            "rotation": int(rotation),
            "interact_cell": collision["interact_cell"],
            "layout_version": cur_ver,
            "source_sha256": source_sha256,
            **stats,
            "sample_voxels": voxels[:8],
        }


    conflict = edit_conflict(base, rid, layout_doc, sync_room, occupied=collision["occupied_cells"], item_id=item_id)
    if conflict:
        return {"ok": False, "conflict": conflict, "error": conflict}
    # 2. Persist the restricted scene script itself inside base/works/room_scripts (strict isolation!)
    script_file = scripts_dir / "versions" / rid / re.sub(r"[^a-zA-Z0-9_-]", "_", item_id) / (source_sha256 + ".py")
    script_file.resolve().relative_to(scripts_dir.resolve())
    script_file.parent.mkdir(parents=True, exist_ok=True)
    if script_file.exists() and script_file.read_text() != code:
        return {"ok": False, "conflict": "script_archive_mismatch"}
    _atomic_write_text(script_file, code)

    undo_file = push_undo_checkpoint(item_id, data_dir=base, room_id=rid)
    # 3. Install into live 3D room (when sync_room=True and not isolated) or isolated layout file
    payload = {
        "id": item_id,
        "name": name,
        "grid": [int(grid_xy[0]), int(grid_xy[1])],
        "footprint": fp,
        "rotation": int(rotation),
        "interact_cell": collision["interact_cell"],
        "description": proposal or f"由矿泉水编写受限场景代码生成的体素物件（{len(voxels)} 体素）",
        "voxels": voxels,
    }
    if interact_label:
        payload["interact_label"] = str(interact_label)[:40]
    if interact_pose and interact_pose in ("idle", "work", "read", "paint", "sleep", "inspect_low"):
        payload["interact_pose"] = interact_pose
    if walkable:
        payload["walkable"] = True
    if preview_binding is None and base.resolve() == DATA_DIR.resolve() and sync_room and rid == "main_room" and not (base / "world_index.json").exists():
        # Legacy single-room path: let Godot preserve existing items and its own serialization.
        bridge_res = _http_post("/create_voxel_furniture", payload)
        if not bridge_res.get("ok"):
            return {"ok": False, "error": "create_rejected", "bridge_result": bridge_res}
        layout = json.loads(layout_path.read_text(encoding="utf-8"))
        found = next((it for it in layout.get("items", []) if it.get("id") == item_id), {})
        if any(found.get(key) != value for key, value in payload.items()):
            return {"ok": False, "error": "saved_item_mismatch", "bridge_result": bridge_res}
    else:
        layout = layout_doc or {"grid_size": [10, 10], "theme": "cozy_wood", "items": []}
        items = [it for it in layout.get("items", []) if it.get("id") != item_id]
        items.append({**payload, "type": "custom", "binding": "ai_created"})
        layout["items"] = items
        found = items[-1]
        bridge_res = {"ok": True, "disk_only": not _needs_live_room(base, sync_room, http_fn)}

    found["source_sha256"] = source_sha256
    layout["layout_version"] = cur_ver + 1
    room_commit.seal(undo_file, layout)
    _atomic_write_text(layout_path, json.dumps(layout, ensure_ascii=False, indent=2))
    _sync_world_index_layout_version(base, rid, layout["layout_version"])
    live_readback = _confirm_layout(base, layout, sync_room, room_id=rid, layout_path=layout_path, http_fn=http_fn)
    return {
        "ok": live_readback["ok"],
        **({"error": live_readback["error"], "conflict": "install_unconfirmed"}
           if not live_readback["ok"] else {}),
        "room_id": rid,
        "id": item_id,
        "name": name,
        "rotation": int(rotation),
        "layout_version": layout["layout_version"],
        "source_sha256": source_sha256,
        **stats,
        "interact_cell": collision["interact_cell"],
        "script_path": str(script_file),
        "undo_checkpoint": undo_file,
        "bridge_result": bridge_res,
        "live_readback": live_readback,
    }


def _local_bounds(fw, fd, voxels):
    # Union of declared footprint [0..fw] x [0..fd] and actual voxel local bounds [min_vx*0.1..(max_vx+1)*0.1]
    lx0, lx1 = 0.0, fw
    lz0, lz1 = 0.0, fd
    if isinstance(voxels, list) and voxels:
        try:
            xs = [float(v[0]) for v in voxels if isinstance(v, (list, tuple)) and len(v) >= 3]
            zs = [float(v[2]) for v in voxels if isinstance(v, (list, tuple)) and len(v) >= 3]
            if xs and zs:
                lx0 = min(lx0, min(xs) * 0.1)
                lx1 = max(lx1, (max(xs) + 1.0) * 0.1)
                lz0 = min(lz0, min(zs) * 0.1)
                lz1 = max(lz1, (max(zs) + 1.0) * 0.1)
        except Exception:
            pass
    return lx0, lx1, lz0, lz1


def _rotated_world_aabb_and_cells(
    grid_xy: list[int],
    footprint: list[int],
    rotation: int | float = 0,
    voxels: list | None = None,
) -> tuple[tuple[float, float, float, float], set[tuple[int, int]]]:
    """Computes exact center-pivot rotated world XZ AABB and occupied grid cells,
    preserving local voxel min/max offsets (0.1m/voxel) relative to Godot's mesh_pivot:
      wrapper.position = (gx + fw/2, 0, gz + fd/2), rotation_degrees.y = rot, mesh_pivot = (-fw/2, 0, -fd/2).
    """
    gx, gz = float(grid_xy[0]), float(grid_xy[1])
    fw, fd = float(footprint[0]), float(footprint[1])
    lx0, lx1, lz0, lz1 = _local_bounds(fw, fd, voxels)
    cx = gx + fw * 0.5
    cz = gz + fd * 0.5
    px = fw * 0.5
    pz = fd * 0.5
    rad = math.radians(float(rotation or 0))
    cos_r = math.cos(rad)
    sin_r = math.sin(rad)
    # Rotate all 4 local corners around pivot (fw/2, fd/2) using Godot right-handed Y-rotation:
    # x' = dx * cos + dz * sin, z' = -dx * sin + dz * cos
    corners = ((lx0, lz0), (lx1, lz0), (lx0, lz1), (lx1, lz1))
    wxs = []
    wzs = []
    for lx, lz in corners:
        dx = lx - px
        dz = lz - pz
        wxs.append(cx + dx * cos_r + dz * sin_r)
        wzs.append(cz - dx * sin_r + dz * cos_r)
    min_x, max_x = min(wxs), max(wxs)
    min_z, max_z = min(wzs), max(wzs)
    x0 = math.floor(min_x + 1e-6)
    x1 = math.ceil(max_x - 1e-6)
    z0 = math.floor(min_z + 1e-6)
    z1 = math.ceil(max_z - 1e-6)
    cells = {(x, z) for x in range(x0, x1) for z in range(z0, z1)}
    return (min_x, max_x, min_z, max_z), cells


def _solid_cells_of_item(it: dict) -> list[tuple[int, int]]:
    if bool(it.get("walkable", False)) or str(it.get("type", "")) in ("window", "photo_wall"):
        return []
    ig = it.get("grid", [0, 0])
    ifp = it.get("footprint", [1, 1])
    irot = it.get("rotation", 0)
    _, cells = _rotated_world_aabb_and_cells(ig, ifp, irot, voxels=it.get("voxels"))
    return sorted(cells)


def _navigation_cells(item: dict, gw: int, gd: int) -> set[tuple[int, int]]:
    """Match RoomGridPathfinder's inverse rotation at cell centres.

    The larger placement AABB remains useful for placing new objects. Using it
    here made all eight neighbours of the rotated cat impassable.
    """
    if item.get("walkable") or item.get("type") in ("window", "photo_wall"):
        return set()
    gx, gz = item.get("grid", [0, 0])
    width, depth = item.get("footprint", [1, 1])
    px, pz = width / 2, depth / 2
    cx, cz = gx + px, gz + pz
    angle = math.radians(float(item.get("rotation") or 0))
    cos_r, sin_r = math.cos(angle), math.sin(angle)
    left, right, top, bottom = _local_bounds(width, depth, item.get("voxels"))
    blocked = set()
    for x in range(gw):
        for z in range(gd):
            dx, dz = x + 0.5 - cx, z + 0.5 - cz
            u = px + dx * cos_r - dz * sin_r
            v = pz + dx * sin_r + dz * cos_r
            if left - 0.02 <= u <= right + 0.02 and top - 0.02 <= v <= bottom + 0.02:
                blocked.add((x, z))
    if not blocked and 0 <= cx < gw and 0 <= cz < gd:
        blocked.add((int(cx), int(cz)))
    return blocked


def _bfs_reachable(gw: int, gd: int, blocked: set[tuple[int, int]], start: tuple[int, int]) -> set[tuple[int, int]]:
    if start in blocked:
        # Find nearest walkable spawn cell
        found = None
        for r in range(1, max(gw, gd)):
            for dx in range(-r, r + 1):
                for dz in range(-r, r + 1):
                    c = (start[0] + dx, start[1] + dz)
                    if 0 <= c[0] < gw and 0 <= c[1] < gd and c not in blocked:
                        found = c
                        break
                if found:
                    break
            if found:
                break
        if found is None:
            return set()
        start = found
    visited = {start}
    q = deque([start])
    while q:
        cx, cz = q.popleft()
        for nx, nz in ((cx + 1, cz), (cx - 1, cz), (cx, cz + 1), (cx, cz - 1)):
            if 0 <= nx < gw and 0 <= nz < gd and (nx, nz) not in blocked and (nx, nz) not in visited:
                visited.add((nx, nz))
                q.append((nx, nz))
    return visited


def connection_cells(index, rid):
    return {tuple(edge[side + "_cell"]) for edge in index.get("connections", [])
            for side in ("from", "to") if edge.get(side + "_room") == rid}


def edit_conflict(base, rid, layout, sync_room, *, occupied=(), item_id="", restoring=None):
    """Called under the layout writer lock. Never displace a walker to apply an edit."""
    current, _, index = resolve_room_target(base)
    if (base / "world_index.json").exists() and not index:
        return "invalid_world_index"
    if not sync_room:
        return ""
    if current != rid:
        return "inactive_target_room"
    if base.resolve() != DATA_DIR.resolve():
        return ""
    try:
        live = _http_get("/state")
        if not live.get("ok") or live.get("active_room_id", "main_room") != rid or live.get("layout_dirty"):
            return "live_layout_changed"
        if restoring is not None and live.get("room_layout") == restoring:
            return ""
        if live.get("room_layout") != layout:
            return "live_layout_changed"
        if restoring is not None and live.get("activity_in_progress"):
            active = live.get("current_item_id")
            if any(it.get("id") == active and it not in restoring.get("items", []) for it in layout.get("items", [])):
                return "item_in_use"
        grid = live.get("character_grid")
        if not isinstance(grid, list) or len(grid) != 2 or not all(type(v) is int for v in grid):
            return "live_state_unavailable"
        if tuple(grid) in {tuple(c) for c in occupied}:
            return "character_cell_occupied"
        decision = live.get("active_decision") or {}
        if live.get("walking") or decision.get("status") == "in_transit":
            return "movement_in_progress"
        if item_id and live.get("activity_in_progress") and live.get("current_item_id") == item_id:
            return "item_in_use"
    except Exception:
        return "live_state_unavailable"
    return ""


# Local XZ points from RoomBuilder.get_item_interaction_point(item_id, "use").
# The curtained shower uses the footprint centre.
_FIXTURE_CONTACTS = {
    "stove": (0.5, 0.84), "dining_table": (0.5, 0.81),
    "kitchen_sink": (0.5, 0.82), "washbasin": (0.5, 0.82),
    "shower": (0.5, 0.5),
}


def _fixture_standing_cell(item, grid, footprint, rotation, available):
    """Match Godot's 1.05 reach limit after pivot rotation, from the open front."""
    tx, tz = _FIXTURE_CONTACTS[item["type"]]
    points = item.get("interact_points")
    custom = points.get("use") if isinstance(points, dict) else None
    if isinstance(custom, list) and len(custom) >= 3:
        tx, tz = float(custom[0]), float(custom[2])
    px, pz = footprint[0] / 2, footprint[1] / 2
    angle = math.radians(float(rotation or 0))
    cos_r, sin_r = math.cos(angle), math.sin(angle)
    choices = []
    for x, z in available:
        # Invert the wrapper transform. Even if a cell lies in the rotated
        # placement AABB its centre may be free in the actual walking grid.
        dx, dz = x + 0.5 - grid[0] - px, z + 0.5 - grid[1] - pz
        u = px + dx * cos_r - dz * sin_r
        v = pz + dx * sin_r + dz * cos_r
        distance = math.hypot(u - tx, v - tz)
        if v >= footprint[1] - 1e-6 and distance <= 1.05:
            choices.append((distance, abs(u - tx), x, z))
    return list(min(choices)[-2:]) if choices else None


def check_placement_collision(
    grid_xy: list[int],
    footprint: list[int],
    layout: dict | None = None,
    ignore_id: str = "",
    rotation: int | float = 0,
    voxels: list | None = None,
    entrances=(),
) -> dict:
    """
    Shared validator for preview, install, and move:
      1. Actual room bounds check (supports non-square gw x gd rooms AND center-pivot rotation!)
      2. Solid rotated footprint + voxel-scale collision check against all existing items
      3. Reserved interact_cell check (never cover any other item's interact_cell!)
      4. Exterior interact_cell selection (strictly outside rotated occupied cells & walkable)
      5. Full 2D BFS reachability check ensuring every interactive item & the new item remain reachable
    """
    if layout is None:
        layout = json.loads(LAYOUT_PATH.read_text(encoding="utf-8"))
    gs = layout.get("grid_size") or layout.get("room_size") or [10, 10]
    gw, gd = int(gs[0]), int(gs[1])
    (min_x, max_x, min_z, max_z), new_cells = _rotated_world_aabb_and_cells(
        grid_xy, footprint, rotation=rotation, voxels=voxels
    )

    if min_x < -1e-6 or min_z < -1e-6 or max_x > gw + 1e-6 or max_z > gd + 1e-6:
        return {
            "ok": False,
            "error": (
                f"Out of room bounds ({gw}x{gd}) after rotation={rotation}°: "
                f"grid={grid_xy}, footprint={footprint}, world_xz=[{min_x:.2f}..{max_x:.2f}, {min_z:.2f}..{max_z:.2f}]"
            ),
            "rotated_bounds_xz": [round(min_x, 3), round(max_x, 3), round(min_z, 3), round(max_z, 3)],
            "occupied_cells": [list(c) for c in sorted(new_cells)],
        }

    occupied: dict[tuple[int, int], str] = {}
    reserved_interact: dict[tuple[int, int], list[str]] = {}
    fixture = None
    for it in layout.get("items", []):
        iid = str(it.get("id", ""))
        if iid == ignore_id:
            if iid and it.get("type") in _FIXTURE_CONTACTS:
                fixture = it
            continue
        for cell in _solid_cells_of_item(it):
            occupied[cell] = iid
        ic = it.get("interact_cell")
        if isinstance(ic, list) and len(ic) == 2 and not bool(it.get("walkable", False)):
            key = (int(ic[0]), int(ic[1]))
            reserved_interact.setdefault(key, []).append(iid)

    conflicts = []
    for cell in sorted(new_cells):
        if cell in occupied:
            conflicts.append({"cell": list(cell), "item_id": occupied[cell], "kind": "footprint"})
        if cell in reserved_interact:
            for owner_id in reserved_interact[cell]:
                conflicts.append({"cell": list(cell), "item_id": owner_id, "kind": "interact_cell"})
    if conflicts:
        desc = ", ".join(f"{c['cell']}({c['kind']} of {c['item_id']})" for c in conflicts[:4])
        return {"ok": False, "error": f"Placement blocked by existing items/interact cells: {desc}", "conflicts": conflicts}

    # Preserve conservative collision checks above. Only walking uses cell centres.
    blocked_after = _navigation_cells({"grid": grid_xy, "footprint": footprint,
                                       "rotation": rotation, "voxels": voxels}, gw, gd)
    for it in layout.get("items", []):
        if it.get("id", "") != ignore_id:
            blocked_after.update(_navigation_cells(it, gw, gd))
    reachable = _bfs_reachable(gw, gd, blocked_after, (gw // 2, gd // 2))

    entrances = {tuple(c) for c in entrances}
    entrances.update(tuple(d["cell"]) for d in layout.get("doorways", []))
    for cell in entrances:
        if cell in new_cells or cell not in reachable:
            return {"ok": False, "conflict": "blocked_connection",
                    "error": f"Door or stairs would be unreachable at {list(cell)}"}

    # Verify all existing interactive items remain reachable via BFS
    unreachable_existing = []
    for cell, owners in reserved_interact.items():
        if cell not in reachable:
            for owner_id in owners:
                unreachable_existing.append({"item_id": owner_id, "interact_cell": list(cell)})
    if unreachable_existing:
        return {
            "ok": False,
            "error": f"Placement blocks walking path to existing items: {unreachable_existing}",
            "unreachable": unreachable_existing,
        }

    # Select an exterior adjacent interact_cell strictly outside rotated new_cells AND BFS-reachable
    bx0 = min(c[0] for c in new_cells)
    bx1 = max(c[0] for c in new_cells) + 1
    bz0 = min(c[1] for c in new_cells)
    bz1 = max(c[1] for c in new_cells) + 1
    candidates: list[tuple[int, int]] = []
    for x in range(bx0, bx1):
        candidates.append((x, bz1))
        candidates.append((x, bz0 - 1))
    for z in range(bz0, bz1):
        candidates.append((bx0 - 1, z))
        candidates.append((bx1, z))

    available = reachable - entrances
    if fixture is not None:
        interact_cell = _fixture_standing_cell(fixture, grid_xy, footprint, rotation, available)
        if interact_cell is None:
            return {"ok": False, "conflict": "fixture_out_of_reach",
                    "error": "No reachable standing cell within 1.05 of the fixture's front contact point"}
    else:
        interact_cell = next((list(c) for c in candidates if c in available and c not in new_cells), None)
    if interact_cell is None:
        return {"ok": False, "error": "No BFS-reachable exterior interact cell adjacent to placement"}

    return {
        "ok": True,
        "interact_cell": interact_cell,
        "occupied_cells": [list(c) for c in sorted(new_cells)],
        "rotated_bounds_xz": [round(min_x, 3), round(max_x, 3), round(min_z, 3), round(max_z, 3)],
    }


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False) as tf:
        tf.write(text)
        tf.flush()
        os.fsync(tf.fileno())
        tmp_name = tf.name
    os.replace(tmp_name, path)


def _atomic_copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="wb", dir=dst.parent, delete=False) as tf:
        tf.write(src.read_bytes())
        tf.flush()
        os.fsync(tf.fileno())
        tmp_name = tf.name
    os.replace(tmp_name, dst)


def _restore_world_modules_for_layout(base, current_layout, target_layout, room_id):
    """Undo only switches the layout. Never rewrite a legacy shared module in another room."""
    restored = []
    keys = {"model.glb": "glb_path", "surface.gdshader": "shader_path", "behavior.gd": "script_path"}
    for item in target_layout.get("items", []):
        if item.get("type") != "world_module":
            continue
        mod = item.get("module") or {}
        iid, sha = str(item.get("id", "")), str(mod.get("source_sha256", ""))
        if not re.fullmatch(r"[A-Za-z0-9_-]+", iid) or not re.fullmatch(r"[a-f0-9]{16}", sha):
            return {"ok": False, "errors": ["invalid_module_version"]}
        if mod.get("storage") == "room_version":
            if mod.get("room_id") != room_id:
                return {"ok": False, "errors": ["module_room_mismatch"]}
            folder = base / "works" / "room_modules" / room_id / iid / sha
        else:
            folder = base / "works" / "modules" / iid
        expected = mod.get("file_hashes") or {}
        if not expected or set(expected) != {n for n, key in keys.items() if mod.get(key)}:
            return {"ok": False, "errors": ["missing_module_evidence", iid]}
        for name, digest in expected.items():
            path = folder / name
            if (str(path) != mod[keys[name]] or not path.resolve().is_relative_to(base.resolve())
                    or path.is_symlink() or not path.is_file()
                    or hashlib.sha256(path.read_bytes()).hexdigest()[:16] != digest):
                return {"ok": False, "errors": ["module_snapshot_mismatch", iid]}
        restored.append({"id": iid, "source_sha256": sha, "files": list(expected)})
    return {"ok": True, "restored": restored, "errors": []}


@room_commit.serialized
def undo_last_change(data_dir: Path | None = None, sync_room: bool = True, http_fn=None, *, expected_checkpoint=None) -> dict:
    base = data_dir or DATA_DIR
    undo_dir = base / "undo_stack"
    if not undo_dir.exists():
        return {"ok": False, "error": "Undo stack is empty"}
    ckpts = sorted(undo_dir.glob("*.json"))
    if not ckpts:
        return {"ok": False, "error": "Undo stack is empty"}
    latest = ckpts[-1]
    if expected_checkpoint is not None and str(latest) != str(expected_checkpoint):
        return {"ok": False, "error": "undo_checkpoint_changed"}
    prev_text = latest.read_text(encoding="utf-8")
    previous = json.loads(prev_text)
    ckpt_rid = previous.pop("_undo_room_id", None) if isinstance(previous, dict) else None
    ckpt_rel = previous.pop("_undo_layout_file", None) if isinstance(previous, dict) else None
    rid, layout_path, _ = resolve_room_target(base, ckpt_rid)
    if ckpt_rel and layout_path != base / ckpt_rel:
        return {"ok": False, "error": "undo_room_mapping_changed"}
    after = previous.pop("_undo_after", "")
    before = previous.pop("_undo_before", "")
    current = json.loads(layout_path.read_text())
    if before and before != room_commit.fingerprint(previous):
        return {"ok": False, "error": "undo_checkpoint_damaged"}
    if not after or room_commit.fingerprint(current) not in (after, before):
        return {"ok": False, "error": "undo_unbound_or_layout_changed"}
    if _needs_live_room(base, sync_room, http_fn) and resolve_room_target(base)[0] != rid:
        return {"ok": False, "error": "undo_inactive_room"}
    gw, gd = map(int, previous.get("grid_size") or previous.get("room_size") or [10, 10])
    blocked = {cell for item in previous.get("items", []) for cell in _navigation_cells(item, gw, gd)}
    doors = connection_cells(resolve_room_target(base, rid)[2], rid)
    if doors and not doors.issubset(_bfs_reachable(gw, gd, blocked, (gw // 2, gd // 2))):
        return {"ok": False, "error": "undo_blocks_connection"}
    conflict = edit_conflict(base, rid, current, sync_room, occupied=blocked, restoring=previous)
    if conflict:
        return {"ok": False, "error": conflict}
    mod_restore = _restore_world_modules_for_layout(base, current, previous, rid)
    if not mod_restore["ok"]:
        return {
            "ok": False,
            "error": "Module artifact restore failed",
            "module_restore": mod_restore,
        }
    clean_prev_text = json.dumps(previous, ensure_ascii=False, indent=2)
    _atomic_write_text(layout_path, clean_prev_text)
    _sync_world_index_layout_version(base, rid, int(previous.get("layout_version", 1)))
    reload_res = _confirm_layout(base, previous, sync_room, room_id=rid, layout_path=layout_path, http_fn=http_fn)
    if reload_res["ok"]:
        latest.unlink()
    disk_items = previous.get("items", [])
    return {
        "ok": reload_res["ok"],
        "room_id": rid,
        "restored_from": latest.name,
        "restored_versions": {it["id"]: it.get("source_sha256", "") for it in disk_items if it.get("id")},
        "disk_item_count": len(disk_items),
        "module_restore": mod_restore,
        "live_reload": reload_res,
        "remaining_checkpoints": len(ckpts) - int(reload_res["ok"]),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="矿泉水的家 · 受限场景代码沙盒与撤销")
    parser.add_argument("--undo", action="store_true", help="撤销上一次房间改造")
    parser.add_argument("--id", default="custom_obj")
    parser.add_argument("--name", default="✨ 自制体素物件")
    parser.add_argument("--x", type=int, default=3)
    parser.add_argument("--z", type=int, default=4)
    parser.add_argument("--proposal", default="")
    parser.add_argument("--code", default="")
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()

    if args.undo:
        print(json.dumps(undo_last_change(), ensure_ascii=False, indent=2))
        return

    res = build_and_install_from_code(
        item_id=args.id,
        name=args.name,
        grid_xy=[args.x, args.z],
        code=args.code,
        proposal=args.proposal,
        preview_only=args.preview,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
