#!/usr/bin/env python3
"""
《矿泉水的家》真实逐笔像素画布与断点续画系统 (Real Brush-Stroke Canvas Studio)

借鉴 Texel Studio 的画笔工具与过程展示思路：
  - 题目、颜色、位置、笔触、擦改、暂停或完成均由运行中的矿泉水自主决定，零预设图案。
  - 按 artwork_id 独立持久化画布（data/works/canvases/<artwork_id>.json）与当前活跃画布指针
    （data/works/canvases/active_canvas.json）：
      * pixels: 按作品宽高保存的二维数组（兼容旧版 8×8），未上色格为 ""，已上色格为 "#RRGGBB"
      * strokes: 真实执行过的每一步工具操作（含单调递增 stroke_index: 1, 2, 3...、时间、op、参数）
      * next_stroke_index: 断点续画序号
      * status: "in_progress" | "paused" | "completed"
  - 画到一半离开再回来、或完整重启 Godot 后，画布内容、笔触序号与下一笔无缝延续，绝不重置或从头播放。
"""

from __future__ import annotations

import argparse
import hashlib
import datetime
import json
import math
from collections import Counter
import os
import re
import urllib.request
from pathlib import Path

from home_storage import atomic_write_json as _atomic_write_json

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
CANVASES_DIR = DATA_DIR / "works" / "canvases"
ACTIVE_CANVAS_FILE = CANVASES_DIR / "active_canvas.json"
BRIDGE_URL = os.environ.get("KQS_ROOM_URL", "http://127.0.0.1:17890").rstrip("/")
SIZE = 128
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def _now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def _canvas_dir(data_dir: Path | None = None) -> Path:
    return (data_dir or DATA_DIR) / "works" / "canvases"


def _canvas_path(artwork_id: str, data_dir: Path | None = None) -> Path:
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", artwork_id).strip("_") or "canvas_1"
    return _canvas_dir(data_dir) / f"{safe_id}.json"


def _rack(data_dir):
    path = (data_dir or DATA_DIR) / ".objects" / "state.json"
    try:
        if path.parent.is_symlink() or path.is_symlink():
            return None
        if not path.exists():
            return ""
        if path.stat().st_size > 8 * 1024 * 1024:
            return None
        # LoungeStore sorts keys. Remove its leading digest field without
        # reserializing user text or converting Godot's float representation.
        raw = path.read_bytes()
        prefix = re.match(rb'^\{"_checksum":"([0-9a-f]{64})",', raw)
        if not prefix or hashlib.sha256(b"{" + raw[prefix.end():]).hexdigest() != prefix[1].decode():
            return None
        state = json.loads(raw)
        if state.get("version") != 1:
            return None
        rack = state.get("sketch", {"rack": {}})["rack"]
        if rack == {}:
            return ""
        return rack["art"].casefold() or None
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return None


def _blocked(data_dir, path, canvas):
    held = _rack(data_dir)
    if held is None:
        return {"ok": False, "error_code": "rack_unavailable", "error": "Cannot read rack state"}
    if held and held in (path.stem.casefold(), canvas["artwork_id"].casefold()):
        return {"ok": False, "error_code": "on_rack", "error": "Take the draft from the clip first"}
    return None


def _sync_to_godot_easel(canvas: dict) -> dict:
    painted = sum(1 for row in canvas["pixels"] for cell in row if cell)
    payload = {
        "title": canvas["title"],
        "progress": 1.0,  # Render all actually painted pixels directly (empty "" cells remain blank canvas!)
        "pixel_grid": canvas["pixels"],
        "artwork_id": canvas["artwork_id"],
        "stroke_count": len(canvas["strokes"]),
        "next_stroke_index": canvas["next_stroke_index"],
        "painted_pixels": painted,
        "status": canvas["status"],
    }
    try:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            BRIDGE_URL + "/update_canvas",
            data=data,
            headers={"Content-Type": "application/json; charset=utf-8", "Accept": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _publish_sheet(cdir, canvas, sync_room):
    """A display failure must not undo a committed sheet or replay its strokes."""
    try:
        _atomic_write_json(cdir / "active_canvas.json", canvas)
        return _sync_to_godot_easel(canvas) if sync_room else {"skipped": True}
    except OSError as exc:
        return {"ok": False, "error": type(exc).__name__}


def create_canvas(
    artwork_id: str,
    title: str,
    wish_id: str = "",
    data_dir: Path | None = None,
    sync_room: bool = True,
    *, width: int = SIZE, height: int = SIZE, operations: list[dict] | None = None, meal: dict | None = None, tool: dict | None = None, source: dict | None = None,
) -> dict:
    if any(type(n) is not int or not 16 <= n <= 256 for n in (width, height)):
        return {"ok": False, "error_code": "invalid_canvas_dimensions"}
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", artwork_id).strip("_") or f"art_{int(datetime.datetime.now().timestamp())}"
    target = _canvas_path(safe_id, data_dir)
    if safe_id.lower() == "active_canvas" or target.exists() or target.is_symlink():
        return {"ok": False, "error_code": "canvas_exists", "error": "Choose a new artwork_id or explicitly reopen"}
    if error := _blocked(data_dir, target, {"artwork_id": safe_id}):
        return error
    now = _now_iso()
    canvas = {
        "schema_version": 2,
        "artwork_id": safe_id,
        "title": title.strip() or "无题",
        "wish_id": wish_id.strip(),
        "width": width,
        "height": height,
        "pixels": [["" for _ in range(width)] for _ in range(height)],
        "strokes": [],
        "next_stroke_index": 1,
        "status": "in_progress",
        "created_at": now,
        "updated_at": now,
    }
    if source:
        if not operations or set(source) not in ({"inspired_by"}, {"changed_topic"}):
            return {"ok": False, "error_code": "invalid_art_source"}
        canvas.update(source)
    if meal and not operations:
        return {"ok": False, "error_code": "meal_needs_new_marks"}
    if operations:
        return _paint(canvas, operations, target, data_dir, sync_room, False, meal=meal, tool=tool)
    cdir = _canvas_dir(data_dir)
    _atomic_write_json(target, canvas)
    room_res = _publish_sheet(cdir, canvas, sync_room)
    return {"ok": True, "canvas": canvas, "room_sync": room_res,
            "width": width, "height": height, "artwork_id":safe_id,
            "saved_version": hashlib.sha256(target.read_bytes()).hexdigest()}


def list_canvases(data_dir: Path | None = None) -> list[dict]:
    """Lists all persisted canvases with status so she never blindly tries to resume a completed canvas."""
    cdir = _canvas_dir(data_dir)
    if not cdir.exists():
        return []
    out: list[dict] = []
    held = _rack(data_dir)
    for p in sorted(cdir.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        if p.is_symlink() or p.name == "active_canvas.json" or held is None or held == p.stem.casefold():
            continue
        try:
            raw = p.read_bytes()
            c = json.loads(raw)
            if c.get("artwork_id") != p.stem:
                continue
            painted = sum(1 for row in c.get("pixels", []) for cell in row if cell)
            out.append({
                "artwork_id": c.get("artwork_id", p.stem),
                "title": c.get("title", ""),
                "status": c.get("status", "in_progress"),
                "stroke_count": len(c.get("strokes", [])),
                "version": hashlib.sha256(raw).hexdigest(),
                "next_stroke_index": c.get("next_stroke_index"),
                "meal_sketch": bool(c.get("meal_reference")),
                **({"inspired_by": c["inspired_by"]} if c.get("inspired_by") else {}),
                "width": len(c["pixels"][0]), "height": len(c["pixels"]),
                "painted_pixels": painted,
                "updated_at": c.get("updated_at", ""),
            })
        except Exception:
            continue
    return out[:12]


def read_canvas(artwork_id: str = "", data_dir: Path | None = None) -> dict:
    cdir = _canvas_dir(data_dir)
    target = _canvas_path(artwork_id, data_dir) if artwork_id else (cdir / "active_canvas.json")
    if not target.exists():
        return {"ok": False, "error": f"Canvas not found: {target.name}"}
    canvas = json.loads(target.read_text(encoding="utf-8"))
    if error := _blocked(data_dir, target, canvas):
        return error
    painted = sum(1 for row in canvas["pixels"] for cell in row if cell)
    palette = sorted({cell for row in canvas["pixels"] for cell in row if cell})
    return {
        "ok": True,
        "artwork_id": canvas["artwork_id"],
        "title": canvas["title"],
        "status": canvas["status"],
        "painted_pixels": painted,
        "width": len(canvas["pixels"][0]),
        "height": len(canvas["pixels"]),
        "total_pixels": len(canvas["pixels"]) * len(canvas["pixels"][0]),
        "stroke_count": len(canvas["strokes"]),
        "next_stroke_index": canvas["next_stroke_index"],
        "palette": palette,
        "pixels": canvas["pixels"],
        "last_stroke": canvas["strokes"][-1] if canvas["strokes"] else None,
    }


def preview(grid, side=32):
    """Bound text context even for a photograph. Preserve thin strokes on blank paper."""
    if not grid:
        return {}
    w, h = len(grid[0]), len(grid)
    n = max(w,h)
    step = max(1, math.ceil(n / side))
    rows = []
    for y in range(0, h, step):
        row = []
        for x in range(0, w, step):
            colors = Counter(c for line in grid[y:y+step] for c in line[x:x+step] if c)
            row.append(colors.most_common(1)[0][0] if colors else "")
        rows.append(row)
    keys = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdef"
    palette = [c for c, _ in Counter(c for line in rows for c in line if c).most_common(len(keys))]
    def rgb(c):
        return tuple(int(c[i:i+2], 16) for i in (1, 3, 5))
    values = list(map(rgb, palette))
    codes = dict(zip(palette, keys))
    codes[""] = "."
    for row in rows:
        for c in row:
            if c not in codes:
                color = rgb(c)
                codes[c] = keys[min(range(len(values)), key=lambda i: sum(
                    (a-b)**2 for a, b in zip(values[i], color)))]
    return {"side": n, "width": w, "height": h, "step": step, "palette": dict(zip(keys, palette)),
            "rows": ["".join(codes[c] for c in row) for row in rows]}


def canvas_context(c):
    if not c.get("ok"):
        return None
    if c["width"] == 8:
        return c
    result = {k:v for k,v in c.items() if k not in ("pixels", "palette", "last_stroke")}
    result["preview"] = preview(c["pixels"])
    if c.get("last_stroke"):
        result["last_stroke"] = {k:v for k,v in c["last_stroke"].items() if k not in ("cells", "runs")}
    return result


def _check_xy(x: int, y: int, width: int, height: int) -> tuple[int, int]:
    ix, iy = int(x), int(y)
    if not (0 <= ix < width and 0 <= iy < height):
        raise ValueError(f"Canvas coordinate out of bounds {width}x{height}: ({ix}, {iy})")
    return ix, iy


def _check_color(color: str) -> str:
    c = str(color).strip()
    if not HEX_RE.match(c):
        raise ValueError(f"Invalid hex color: {c}")
    return c.upper()


def apply_strokes(
    artwork_id: str,
    operations: list[dict],
    data_dir: Path | None = None,
    sync_room: bool = True,
    *, reopen: bool = False, complete: bool = False, expected_version: str | None = None, tool: dict | None = None,
) -> dict:
    """
    Executes real painter tool operations (dot / rect / line / ellipse / polygon / erase) onto artwork_id,
    advances next_stroke_index monotonically, persists atomically, and syncs to Godot easel.
    """
    cpath = _canvas_path(artwork_id, data_dir)
    if cpath.stem.lower() == "active_canvas" or cpath.is_symlink() or not cpath.exists():
        return {"ok": False, "error": f"Canvas not found: {artwork_id}"}
    raw = cpath.read_bytes()
    version = hashlib.sha256(raw).hexdigest()
    canvas = json.loads(raw)
    if error := _blocked(data_dir, cpath, canvas):
        return error
    if expected_version is not None and (expected_version != version or canvas["artwork_id"] != artwork_id):
        return {"ok": False, "error_code": "draft_changed"}
    if canvas.get("status") == "completed" and not reopen:
        return {
            "ok": False,
            "error_code": "canvas_already_completed",
            "artwork_id": artwork_id,
            "status": "completed",
            "allowed_next": ["new", "reopen"],
            "error": f"Canvas {artwork_id} is already completed; use mode='reopen' or mode='new' instead of 'resume'.",
        }
    if not operations:
        return {"ok": False, "error": "operations list cannot be empty"}

    return _paint(canvas, operations, cpath, data_dir, sync_room, complete, prior=version, tool=tool)


def _raster(op, item, width, height):
    size = max(width, height)
    def xy(x, y):
        return _check_xy(x, y, width, height)

    def disk(x, y, radius):
        if not 0 <= radius <= size:
            raise ValueError("invalid radius")
        for yy in range(max(0, y-radius), min(height, y+radius+1)):
            dx = math.isqrt(radius**2 - (y-yy)**2)
            for xx in range(max(0, x-dx), min(width, x+dx+1)):
                yield xx, yy

    def line(a, b, radius=0):
        x, y = a
        dx, dy = b[0]-x, b[1]-y
        steps = max(abs(dx), abs(dy), 1)
        for i in range(steps+1):
            yield from disk(round(x+dx*i/steps), round(y+dy*i/steps), radius)

    if op in ("dot", "erase", "circle"):
        yield from disk(*xy(item["x"], item["y"]), int(item.get("r", 0)))
    elif op == "ellipse":
        x, y = xy(item["x"], item["y"])
        rx, ry = int(item["rx"]), int(item["ry"])
        if not (1 <= rx <= size and 1 <= ry <= size):
            raise ValueError("invalid ellipse radii")
        for yy in range(max(0, y-ry), min(height, y+ry+1)):
            dx = math.isqrt(rx**2 * (ry**2 - (yy-y)**2) // (ry**2))
            for xx in range(max(0, x-dx), min(width, x+dx+1)):
                yield xx, yy
    elif op == "polygon":
        points = item["points"]
        if not 3 <= len(points) <= 64:
            raise ValueError("polygon requires 3..64 vertices")
        points = [xy(*pt) for pt in points]
        edges = list(zip(points, points[1:]+points[:1]))
        for a, b in edges:
            yield from line(a, b)
        for y in range(height):
            hits = sorted(x0+(y-y0)*(x1-x0)/(y1-y0) for (x0,y0),(x1,y1) in edges
                          if min(y0,y1) <= y < max(y0,y1))
            for left, right in zip(hits[::2], hits[1::2]):
                for x in range(math.ceil(left), math.floor(right)+1):
                    yield x, y
    elif op in ("rect", "line"):
        if "x0" in item or "x2" in item:
            first = 0 if "x0" in item else 1
            a, b = [xy(item[f"x{i}"], item[f"y{i}"]) for i in (first, first+1)]
        elif op == "line" and ("from" in item or "start" in item):
            a, b = [xy(*item[k]) for k in (("from","to") if "from" in item else ("start","end"))]
        else:
            a = b = xy(item["x"], item["y"])
            if op == "rect":
                w, h = int(item.get("w",1)), int(item.get("h",1))
                if min(w,h) < 1:
                    raise ValueError("rect requires positive width and height")
                b = xy(min(width-1,a[0]+w-1), min(height-1,a[1]+h-1))
        if op == "line":
            radius = int(item.get("r", 0))
            if radius > 12:
                raise ValueError("line radius exceeds 12")
            yield from line(a, b, radius)
        else:
            for y in range(min(a[1],b[1]), max(a[1],b[1])+1):
                for x in range(min(a[0],b[0]), max(a[0],b[0])+1):
                    yield x, y
    else:
        raise ValueError(f"Unsupported canvas op: {op}")


def _runs(cells):
    # One [x,y,length] per contiguous span, not thousands of JSON coordinate pairs.
    spans = []
    for x,y in sorted(cells, key=lambda p:(p[1],p[0])):
        if spans and spans[-1][1] == y and spans[-1][0]+spans[-1][2] == x:
            spans[-1][2] += 1
        else:
            spans.append([x,y,1])
    return spans


def _paint(canvas, operations, cpath, data_dir, sync_room, complete, *, prior=None, meal=None, tool=None):
    pixels = canvas["pixels"]
    original = [row[:] for row in pixels]
    first = canvas["next_stroke_index"]
    paused = canvas.get("status") == "paused" and bool(canvas["strokes"])
    height = len(pixels)
    width = len(pixels[0]) if pixels else 0
    size = max(width, height)
    if ((width, height) != (8,8) and not (16 <= min(width,height) <= size <= 256)
            or any(len(row) != width for row in pixels)
            or canvas.get("width", width) != width or canvas.get("height", height) != height
            or canvas["artwork_id"] != cpath.stem):
        raise ValueError("Unsupported canvas dimensions")
    if not isinstance(operations, list) or len(operations) > 256:
        raise ValueError("Use at most 256 operations per batch")
    path = []
    now = _now_iso()
    for item in operations:
        op = str(item.get("op", "dot")).strip().lower()
        color = "" if op == "erase" else _check_color(item["color"])
        cells = list(dict.fromkeys(_raster(op, item, width, height)))
        for x,y in cells:
            pixels[y][x] = color
        record = {"stroke_index": canvas["next_stroke_index"], "timestamp": now,
                  "op": op, "color": color, "note": str(item.get("note", ""))}
        if size == 8 or len(cells) <= 32:
            record["cells"] = cells
        else:
            record["runs"] = _runs(cells)
        if size != 8:
            record["bounds"] = [min(x for x,y in cells), min(y for x,y in cells),
                                max(x for x,y in cells), max(y for x,y in cells)]
        canvas["strokes"].append(record)
        canvas["next_stroke_index"] += 1
        contacts = cells if len(cells) <= 16 else [cells[round(i*(len(cells)-1)/15)] for i in range(16)]
        path.extend([x,y,color or "#FFF8EB"] for x,y in contacts)

    changed = pixels != original
    resumed = paused and changed and bool(prior)
    if paused and not changed:
        return {"ok": False, "error_code": "draft_unchanged"}
    new_subject = ""
    if not prior and ("changed_topic" in canvas or "inspired_by" in canvas):
        if not changed:
            return {"ok": False, "error_code": "source_needs_new_marks"}
        new_subject = "idea" if "changed_topic" in canvas else "other"
    if tool:
        # Only count a selected color if it survives this entire batch on the new sheet.
        if not changed:
            return {"ok": False, "error_code": "tool_left_no_marks"}
        if tool["kind"] == "sample":
            if prior or not any(c in tool["colors"] for row in pixels for c in row):
                return {"ok": False, "error_code": "sample_unused"}
        canvas["strokes"][-len(operations)]["tool_source"] = dict(
            tool, last_stroke=canvas["next_stroke_index"] - 1)
    if meal:
        if not changed or prior:
            return {"ok": False, "error_code": "meal_needs_new_marks"}
        canvas["meal_reference"] = dict(meal, first_stroke=first, last_stroke=canvas["next_stroke_index"]-1)
    if resumed:
        canvas["strokes"][-len(operations)]["continued_from"] = prior
    canvas["status"] = "completed" if complete else "in_progress"
    canvas["updated_at"] = now
    cdir = _canvas_dir(data_dir)
    if error := _blocked(data_dir, cpath, canvas):
        return error
    if cpath.is_symlink() or (cpath.exists() if prior is None else
            not cpath.is_file() or hashlib.sha256(cpath.read_bytes()).hexdigest() != prior):
        return {"ok": False, "error_code": "draft_changed"}
    _atomic_write_json(cpath, canvas)
    saved = cpath.read_bytes()
    if json.loads(saved) != json.loads(json.dumps(canvas)):
        return {"ok": False, "error_code": "canvas_readback_unknown"}
    room_res = _publish_sheet(cdir, canvas, sync_room)
    painted = sum(1 for row in pixels for cell in row if cell)
    return {
        "ok": True,
        "artwork_id": canvas["artwork_id"],
        "title": canvas["title"],
        "executed_strokes": len(operations),
        "saved_version": hashlib.sha256(saved).hexdigest(),
        "first_stroke": first,
        "continued": resumed,
        "meal_sketch": bool(meal),
        "new_subject": new_subject,
        "drawing_tool": tool["kind"] if tool else "",
        "brush_path": path,
        "width": width, "height": height,
        "pixel_version": hashlib.sha256(json.dumps(pixels).encode()).hexdigest()[:16],
        "stroke_count": len(canvas["strokes"]),
        "next_stroke_index": canvas["next_stroke_index"],
        "painted_pixels": painted,
        "status": canvas["status"],
        "room_sync": room_res,
    }


def set_canvas_status(
    artwork_id: str,
    status: str,
    data_dir: Path | None = None,
    sync_room: bool = True,
) -> dict:
    if status not in ("in_progress", "paused", "completed"):
        return {"ok": False, "error": f"Invalid status: {status}"}
    cpath = _canvas_path(artwork_id, data_dir)
    if cpath.stem.lower() == "active_canvas" or cpath.is_symlink() or not cpath.exists():
        return {"ok": False, "error": f"Canvas not found: {artwork_id}"}
    canvas = json.loads(cpath.read_text(encoding="utf-8"))
    if error := _blocked(data_dir, cpath, canvas):
        return error
    if canvas.get("artwork_id") != cpath.stem:
        return {"ok": False, "error_code":"canvas_id_mismatch"}
    if status == "paused" and canvas.get("status") == "completed":
        return {"ok": False, "error_code": "canvas_already_completed"}
    canvas["status"] = status
    canvas["updated_at"] = _now_iso()
    cdir = _canvas_dir(data_dir)
    if error := _blocked(data_dir, cpath, canvas):
        return error
    _atomic_write_json(cpath, canvas)
    room_res = _publish_sheet(cdir, canvas, sync_room)
    return {
        "ok": True,
        "artwork_id": canvas["artwork_id"],
        "status": status,
        "saved_version":hashlib.sha256(cpath.read_bytes()).hexdigest(),
        "stroke_count": len(canvas["strokes"]),
        "next_stroke_index": canvas["next_stroke_index"],
        "room_sync": room_res,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="矿泉水的家 · 真实逐笔像素画布工具")
    parser.add_argument("cmd", choices=["create", "read", "stroke", "status"])
    parser.add_argument("--id", default="")
    parser.add_argument("--title", default="无题")
    parser.add_argument("--wish-id", default="")
    parser.add_argument("--ops", default="[]")
    parser.add_argument("--status", default="paused")
    parser.add_argument("--no-room", action="store_true")
    args = parser.parse_args()

    if args.cmd == "create":
        print(json.dumps(create_canvas(args.id, args.title, args.wish_id, sync_room=not args.no_room), ensure_ascii=False, indent=2))
    elif args.cmd == "read":
        print(json.dumps(read_canvas(args.id), ensure_ascii=False, indent=2))
    elif args.cmd == "stroke":
        print(json.dumps(apply_strokes(args.id, json.loads(args.ops), sync_room=not args.no_room), ensure_ascii=False, indent=2))
    elif args.cmd == "status":
        print(json.dumps(set_canvas_status(args.id, args.status, sync_room=not args.no_room), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
