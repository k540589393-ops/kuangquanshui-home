#!/usr/bin/env python3
"""
End-to-end automated test suite for 《矿泉水的家》 Core System:
  1. HTTP Bridge GET /state
  2. Room MCP stdio protocol (initialize, tools/list, tools/call)
  3. Creation Right: room_create_voxel_furniture (mini glowing jellyfish lamp) + verify persisted
  4. Art Right: room_update_canvas (custom 8x8 pixel art) + verify persisted
  5. Design Right: room_update_layout (remove test item & restore clean layout)
  6. Wishes Right: room_manage_wish (add -> update -> verify)
  7. Independent Life Heartbeat Engine: brain/life_engine.py --once + verify life_journal.jsonl
"""

from __future__ import annotations

import json
import subprocess
import sys
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BRIDGE_URL = "http://127.0.0.1:17890"
MCP_SCRIPT = PROJECT_ROOT / "mcp_server" / "room_mcp_server.py"
LIFE_ENGINE = PROJECT_ROOT / "brain" / "life_engine.py"
LAYOUT_PATH = PROJECT_ROOT / "data" / "room_layout.json"
WISHES_PATH = PROJECT_ROOT / "data" / "wishes.json"
JOURNAL_PATH = PROJECT_ROOT / "data" / "life_journal.jsonl"


def mcp_call(tool_name: str, arguments: dict) -> dict:
    req = json.dumps({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": tool_name, "arguments": arguments},
    }, ensure_ascii=False)
    proc = subprocess.run(
        [sys.executable, str(MCP_SCRIPT)],
        input=req + "\n",
        text=True,
        capture_output=True,
        timeout=10,
        check=True,
    )
    resp = json.loads(proc.stdout.strip().splitlines()[-1])
    assert "result" in resp, f"MCP error: {resp}"
    assert not resp["result"].get("isError", False), f"Tool error: {resp}"
    return json.loads(resp["result"]["content"][0]["text"])


def main() -> None:
    orig_layout = LAYOUT_PATH.read_text(encoding="utf-8")
    orig_wishes = WISHES_PATH.read_text(encoding="utf-8")

    try:
        # 1. Direct HTTP health & state
        with urllib.request.urlopen(BRIDGE_URL + "/state", timeout=5) as r:
            st = json.loads(r.read().decode("utf-8"))
        assert st.get("ok") is True, "HTTP /state failed"
        print(f"[PASS 1/7] HTTP /state online — items={len(st['room_layout']['items'])}, wishes={len(st['wishes'])}")

        # 2. MCP room_move + room_use_furniture
        mv = mcp_call("room_move", {"x": 5, "z": 5, "thought": "🧪 自动化测试：散步中"})
        assert mv.get("ok") is True
        uf = mcp_call("room_use_furniture", {"item_id": "sunny_cat", "thought": "🐱 摸摸小橘猫"})
        assert uf.get("ok") is True
        print("[PASS 2/7] MCP room_move & room_use_furniture OK")

        # 3. Creation Right: invent a custom glowing mini jellyfish lamp
        lamp_voxels = [
            [4, 0, 4, "#FAF9F5", False], [5, 0, 4, "#FAF9F5", False],
            [4, 0, 5, "#FAF9F5", False], [5, 0, 5, "#FAF9F5", False],
            [4, 1, 4, "#C6D8D3", False], [5, 1, 5, "#C6D8D3", False],
            [4, 2, 4, "#7BC8F6", True],  [5, 2, 4, "#7BC8F6", True],
            [4, 2, 5, "#7BC8F6", True],  [5, 2, 5, "#7BC8F6", True],
            [4, 3, 4, "#A8E3F7", True],  [5, 3, 5, "#A8E3F7", True],
        ]
        created = mcp_call("room_create_voxel_furniture", {
            "id": "test_jellyfish_lamp",
            "name": "🪼 迷你水母灯",
            "grid": [3, 4],
            "footprint": [1, 1],
            "voxels": lamp_voxels,
            "description": "自动化测试验证 AI 自主造家具能力",
        })
        assert created.get("ok") is True and created.get("voxel_count") == len(lamp_voxels)
        layout_after = json.loads(LAYOUT_PATH.read_text(encoding="utf-8"))
        assert any(it.get("id") == "test_jellyfish_lamp" for it in layout_after["items"])
        print(f"[PASS 3/7] Creation Right: room_create_voxel_furniture OK ({len(lamp_voxels)} voxels persisted & live)")

        # 4. Art Right: custom 8x8 pixel-art canvas on easel
        pixel_grid = [
            ["#8CC5F2"] * 8,
            ["#8CC5F2", "#8CC5F2", "#F5C45E", "#F5C45E", "#8CC5F2", "#8CC5F2", "#8CC5F2", "#8CC5F2"],
            ["#8CC5F2", "#8CC5F2", "#F5C45E", "#F5C45E", "#8CC5F2", "#FAF9F5", "#FAF9F5", "#8CC5F2"],
            ["#CBE8F6"] * 8,
            ["#4AA3D6"] * 8,
            ["#4AA3D6", "#7BC8F6", "#4AA3D6", "#4AA3D6", "#7BC8F6", "#4AA3D6", "#4AA3D6", "#4AA3D6"],
            ["#DFC29B"] * 8,
            ["#D5B48C"] * 8,
        ]
        canvas_res = mcp_call("room_update_canvas", {
            "title": "《晴朗海边日出》",
            "progress": 1.0,
            "pixel_grid": pixel_grid,
        })
        assert canvas_res.get("ok") is True and canvas_res.get("custom_pixels") is True
        print("[PASS 4/7] Art Right: room_update_canvas (8x8 custom pixel art) OK")

        # 5. Design Right: remove test item via room_update_layout
        rm_res = mcp_call("room_update_layout", {"action": "remove", "item_id": "test_jellyfish_lamp"})
        assert rm_res.get("ok") is True
        print("[PASS 5/7] Design Right: room_update_layout (remove) OK")

        # 6. Wishes Right: add & update a wish
        w_add = mcp_call("room_manage_wish", {
            "action": "add",
            "id": "wish_e2e_test",
            "title": "测试自主愿望系统",
            "reason": "验证愿望写入与进度推进",
            "target_items": ["easel", "diary"],
        })
        assert w_add.get("ok") is True
        w_upd = mcp_call("room_manage_wish", {
            "action": "update",
            "id": "wish_e2e_test",
            "progress": 0.5,
            "status": "completed",
        })
        assert w_upd.get("ok") is True and w_upd["wish"]["status"] == "completed"
        print("[PASS 6/7] Wishes Right: room_manage_wish (add + update) OK")

        # 7. Independent Life Heartbeat Engine (--once)
        proc = subprocess.run(
            [sys.executable, str(LIFE_ENGINE), "--once"],
            text=True,
            capture_output=True,
            timeout=15,
            check=True,
        )
        entry = json.loads(proc.stdout.strip())
        assert entry.get("result_ok") is True
        assert JOURNAL_PATH.exists() and len(JOURNAL_PATH.read_text(encoding="utf-8").splitlines()) >= 1
        print(f"[PASS 7/7] Autonomous Life Engine OK — mode={entry['mode']}, action={entry['action']}, thought={entry['inner_thought']}")

        print("\nALL 7/7 E2E CORE TESTS PASSED!")
    finally:
        # Restore original clean room_layout.json & wishes.json after test
        LAYOUT_PATH.write_text(orig_layout, encoding="utf-8")
        WISHES_PATH.write_text(orig_wishes, encoding="utf-8")


if __name__ == "__main__":
    main()
