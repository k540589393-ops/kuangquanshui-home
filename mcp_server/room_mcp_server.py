#!/usr/bin/env python3
"""
Zero-dependency MCP (Model Context Protocol) Server for 矿泉水的家 (Kuangquanshui's Home).
Speaks standard MCP JSON-RPC 2.0 over stdio and bridges directly to the running
Godot 4 desktop wallpaper HTTP control server (default: http://127.0.0.1:17890).

Tools exposed (see TOOLS for schemas):
  1. room_get_state            — Observe room layout, character position, activity, wishes, Mac/Mem0/NAS status
  2. room_move                 — Walk Kuangquanshui to grid (x, z) with optional thought bubble
  3. room_use_furniture        — Walk to and interact with a furniture item
  4. room_stop                 — Pause or resume autonomous life loop
  5. room_create_voxel_furniture — Design & build brand-new 3D voxel furniture from raw voxel coordinates
  6. room_update_layout        — Move, remove, or replace furniture, or switch room theme
  7. room_update_canvas        — Update painting title, progress, and custom 8x8 pixel art on the easel
  8. room_manage_wish          — List, add, or update long-term wishes (「她的小打算」) in data/wishes.json
  9. room_save_snapshot        — Save today's room state snapshot for Time Rewind
 10. room_send_suggestion      — Submit a visitor suggestion
 11. room_run_scene_code       — Preview or install a voxel object
 12. room_undo_layout          — Restore a layout checkpoint
 13. room_canvas_tool          — Work on a persistent canvas
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "brain"))

import canvas_studio  # noqa: E402
import room_sandbox  # noqa: E402
import visitor_agency  # noqa: E402

BRIDGE_URL = os.environ.get("KQS_ROOM_URL", "http://127.0.0.1:17890").rstrip("/")

TOOLS = [
    {
        "name": "room_get_state",
        "description": "Observe Kuangquanshui's 3D room: current layout, theme, her grid position, current activity, active wishes (「她的小打算」), recent logs, and Mac/Mem0/NAS integration status.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "room_move",
        "description": "Walk Kuangquanshui to a specific grid cell (x, z) inside the 10x10 room, optionally updating her floating thought bubble.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "x": {"type": "integer", "minimum": 0, "maximum": 9},
                "z": {"type": "integer", "minimum": 0, "maximum": 9},
                "thought": {"type": "string", "description": "Optional floating thought text"},
            },
            "required": ["x", "z"],
        },
    },
    {
        "name": "room_use_furniture",
        "description": "Walk Kuangquanshui to a furniture item by its id (e.g., computer, easel, bookshelf, diary, storage_box, photo_wall, bed, window, sunny_cat, or custom items) and activate its visual state.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "item_id": {"type": "string"},
                "thought": {"type": "string", "description": "Optional custom thought bubble shown while using it"},
            },
            "required": ["item_id"],
        },
    },
    {
        "name": "room_stop",
        "description": "Pause or resume Kuangquanshui's autonomous wandering loop.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paused": {"type": "boolean", "default": True},
                "thought": {"type": "string"},
            },
        },
    },
    {
        "name": "room_create_voxel_furniture",
        "description": "Creation Right: invent and place a brand-new 3D voxel furniture piece from raw voxel coordinates [[x, y, z, '#RRGGBB', emissive], ...]. Persists to data/room_layout.json and hot-reloads live in 3D!",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "description": "Unique furniture ID (e.g. 'mini_aquarium')"},
                "name": {"type": "string", "description": "Display name with emoji (e.g. '🐠 迷你水母灯')"},
                "grid": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "minItems": 2,
                    "maxItems": 2,
                    "description": "[x, z] tile coordinate (0..9)",
                },
                "footprint": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "minItems": 2,
                    "maxItems": 2,
                    "default": [1, 1],
                },
                "rotation": {"type": "integer", "default": 0},
                "description": {"type": "string"},
                "voxels": {
                    "type": "array",
                    "description": "List of [vx, vy, vz, '#RRGGBB'] or [vx, vy, vz, '#RRGGBB', true] (1 tile = 10x10 voxels)",
                    "items": {"type": "array"},
                },
            },
            "required": ["id", "name", "grid", "voxels"],
        },
    },
    {
        "name": "room_update_layout",
        "description": "Design Right: switch room theme ('cozy_wood', 'underwater_cabin', 'space_station') or move/remove/replace any existing furniture item in data/room_layout.json.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "theme": {"type": "string", "enum": ["cozy_wood", "underwater_cabin", "space_station"]},
                "action": {"type": "string", "enum": ["move", "remove", "replace_type"]},
                "item_id": {"type": "string"},
                "grid": {"type": "array", "items": {"type": "integer"}, "minItems": 2, "maxItems": 2},
                "rotation": {"type": "integer"},
                "new_type": {"type": "string", "description": "For replace_type, e.g. 'giant_fish_tank', 'bed', 'potted_plant'"},
                "name": {"type": "string"},
                "description": {"type": "string"},
            },
        },
    },
    {
        "name": "room_update_canvas",
        "description": "Art Right: update Kuangquanshui's 3D easel painting title, completion progress (0.0..1.0), and optionally an 8x8 custom pixel_grid of '#RRGGBB' hex colors.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "progress": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                "pixel_grid": {
                    "type": "array",
                    "description": "Optional 8x8 array of '#RRGGBB' hex strings (top row to bottom row)",
                    "items": {"type": "array", "items": {"type": "string"}},
                },
            },
            "required": ["progress"],
        },
    },
    {
        "name": "room_manage_wish",
        "description": "Manage Kuangquanshui's long-term wishes & plans (「她的小打算」 in data/wishes.json), which drive her autonomous daily behavior.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "add", "update"]},
                "id": {"type": "string"},
                "title": {"type": "string"},
                "reason": {"type": "string"},
                "source": {"type": "string"},
                "target_items": {"type": "array", "items": {"type": "string"}},
                "progress": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                "status": {"type": "string", "enum": ["active", "completed", "abandoned"]},
            },
            "required": ["action"],
        },
    },
    {
        "name": "room_save_snapshot",
        "description": "Save today's room state snapshot to data/snapshots/YYYY-MM-DD.json for the Time Rewind timeline.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "room_send_suggestion",
        "description": "Send a visitor/human suggestion (e.g. '画只猫') to Kuangquanshui's suggestion inbox. Does NOT force execution; she decides independently to accept, defer, or refuse based on her current state, wishes, and boundary memories.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Suggestion text, e.g. '画只猫'"},
                "sender": {"type": "string", "default": "visitor"},
            },
            "required": ["text"],
        },
    },
    {
        "name": "room_run_scene_code",
        "description": "Compile and install a voxel furniture object from Kuangquanshui's restricted scene code (AST-validated: only box/voxel/clear allowed). Automatically creates an undo checkpoint and persists across restarts.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string"},
                "name": {"type": "string"},
                "grid": {"type": "array", "items": {"type": "integer"}, "minItems": 2, "maxItems": 2},
                "code": {"type": "string", "description": "Restricted Python voxel DSL using box(), voxel(), clear()"},
                "proposal": {"type": "string", "description": "Her own reason/proposal for this room modification"},
                "preview_only": {"type": "boolean", "default": False},
            },
            "required": ["id", "name", "grid", "code"],
        },
    },
    {
        "name": "room_undo_layout",
        "description": "Roll back the most recent room modification from data/undo_stack/ and hot-reload the 3D room.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "room_canvas_tool",
        "description": "Real brush-stroke pixel canvas tool (Texel Studio style): create a blank canvas, read current pixels & next_stroke_index, apply real dot/rect/line/erase strokes, or pause/complete. Persists per artwork_id across restarts.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "cmd": {"type": "string", "enum": ["create", "read", "stroke", "status"]},
                "artwork_id": {"type": "string"},
                "title": {"type": "string"},
                "wish_id": {"type": "string"},
                "operations": {"type": "array", "items": {"type": "object"}},
                "status": {"type": "string", "enum": ["in_progress", "paused", "completed"]},
            },
            "required": ["cmd"],
        },
    },
]

TOOL_ROUTES = {
    "room_get_state": ("GET", "/state"),
    "room_move": ("POST", "/move"),
    "room_use_furniture": ("POST", "/use_furniture"),
    "room_stop": ("POST", "/stop"),
    "room_create_voxel_furniture": ("POST", "/create_voxel_furniture"),
    "room_update_layout": ("POST", "/update_layout"),
    "room_update_canvas": ("POST", "/update_canvas"),
    "room_manage_wish": ("POST", "/manage_wish"),
    "room_save_snapshot": ("POST", "/save_snapshot"),
}


def call_godot_bridge(method: str, path: str, payload: dict | None = None) -> dict:
    url = BRIDGE_URL + path
    data = json.dumps(payload or {}, ensure_ascii=False).encode("utf-8") if method == "POST" else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            return json.loads(raw)
        except Exception:
            return {"ok": False, "error": f"HTTP {e.code}: {raw}"}
    except Exception as e:
        return {"ok": False, "error": f"Cannot reach Kuangquanshui's Home at {BRIDGE_URL}: {e}"}


def send_rpc(msg: dict) -> None:
    line = json.dumps(msg, ensure_ascii=False)
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def handle_rpc(req: dict) -> None:
    req_id = req.get("id")
    method = req.get("method", "")
    params = req.get("params") or {}

    if method == "initialize":
        send_rpc({
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "kuangquanshui-room-mcp", "version": "1.0.0"},
            },
        })
    elif method.startswith("notifications/"):
        return
    elif method == "tools/list":
        send_rpc({"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}})
    elif method == "tools/call":
        tool_name = params.get("name", "")
        args = params.get("arguments") or {}
        if tool_name == "room_send_suggestion":
            result = visitor_agency.submit_suggestion(
                text=str(args.get("text", "")),
                sender=str(args.get("sender", "visitor")),
            )
            send_rpc({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}],
                    "isError": not bool(result.get("ok", True)),
                },
            })
            return
        if tool_name == "room_run_scene_code":
            try:
                result = room_sandbox.build_and_install_from_code(
                    item_id=str(args.get("id", "custom_obj")),
                    name=str(args.get("name", "✨ 自制物件")),
                    grid_xy=list(args.get("grid", [3, 4])),
                    code=str(args.get("code", "")),
                    proposal=str(args.get("proposal", "")),
                    preview_only=bool(args.get("preview_only", False)),
                )
            except Exception as e:
                result = {"ok": False, "error": str(e)}
            send_rpc({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}],
                    "isError": not bool(result.get("ok", True)),
                },
            })
            return
        if tool_name == "room_undo_layout":
            result = room_sandbox.undo_last_change()
            send_rpc({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}],
                    "isError": not bool(result.get("ok", True)),
                },
            })
            return
        if tool_name == "room_canvas_tool":
            cmd = str(args.get("cmd", "read"))
            aid = str(args.get("artwork_id", ""))
            try:
                if cmd == "create":
                    result = canvas_studio.create_canvas(aid, str(args.get("title", "无题")), str(args.get("wish_id", "")))
                elif cmd == "read":
                    result = canvas_studio.read_canvas(aid)
                elif cmd == "stroke":
                    result = canvas_studio.apply_strokes(aid, list(args.get("operations") or []))
                elif cmd == "status":
                    result = canvas_studio.set_canvas_status(aid, str(args.get("status", "paused")))
                else:
                    result = {"ok": False, "error": f"Unknown cmd: {cmd}"}
            except Exception as e:
                result = {"ok": False, "error": str(e)}
            send_rpc({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}],
                    "isError": not bool(result.get("ok", True)),
                },
            })
            return
        if tool_name not in TOOL_ROUTES:
            send_rpc({
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Unknown tool: {tool_name}"},
            })
            return
        http_method, route_path = TOOL_ROUTES[tool_name]
        result = call_godot_bridge(http_method, route_path, args)
        send_rpc({
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}],
                "isError": not bool(result.get("ok", True)),
            },
        })
    elif req_id is not None:
        send_rpc({
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        })


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        handle_rpc(req)


if __name__ == "__main__":
    main()
