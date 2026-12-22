import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "brain"))

import autonomous_studio
import mac_workspace


class TestRound44Interactions(unittest.TestCase):
    def _make_env(self, tmp: str):
        base = Path(tmp) / "data"
        ws = Path(tmp) / "ws"
        base.mkdir(parents=True)
        (base / "room_layout.json").write_text(json.dumps({
            "grid_size": [10, 10],
            "layout_version": 1,
            "items": [
                {"id": "sunny_cat", "type": "sunny_cat", "name": "小橘猫", "grid": [5, 5], "footprint": [1, 1], "rotation": 220},
                {"id": "easel", "type": "easel", "name": "画架", "grid": [7, 4], "footprint": [1, 1], "rotation": 270},
                {"id": "computer", "type": "computer", "name": "电脑", "grid": [2, 2], "footprint": [1, 1]},
            ],
        }, ensure_ascii=False), encoding="utf-8")
        mac_workspace.ensure_workspace(ws)
        return base, ws

    def test_cat_defaults_to_watch_and_honors_explicit_pet_choice(self):
        with tempfile.TemporaryDirectory() as tmp:
            base, ws = self._make_env(tmp)
            sent = []

            def fake_http(method, path, payload):
                if path == "/state":
                    return {"ok": True, "room_layout": json.loads((base / "room_layout.json").read_text())}
                sent.append((path, payload))
                return {"ok": True}

            r_watch = autonomous_studio.step(
                apply_to_room=True, data_dir=base, workspace_root=ws,
                http_callable=fake_http,
                llm_callable=lambda _s, _p: {"action": "daily_activity", "item_id": "sunny_cat", "thought": "看看小猫"},
            )
            self.assertTrue(r_watch["ok"])
            self.assertEqual(sent[-1][1]["interaction_mode"], "watch_cat")

            r_pet = autonomous_studio.step(
                apply_to_room=True, data_dir=base, workspace_root=ws,
                http_callable=fake_http,
                llm_callable=lambda _s, _p: {"action": "daily_activity", "item_id": "sunny_cat", "interaction_mode": "pet_cat", "thought": "轻轻摸摸它"},
            )
            self.assertTrue(r_pet["ok"])
            self.assertEqual(sent[-1][1]["interaction_mode"], "pet_cat")

    def test_paint_passes_real_stroke_cells_and_pause_uses_paint_inspect(self):
        with tempfile.TemporaryDirectory() as tmp:
            base, ws = self._make_env(tmp)
            sent = []

            def fake_http(method, path, payload):
                if path == "/state":
                    return {"ok": True, "room_layout": json.loads((base / "room_layout.json").read_text())}
                sent.append((path, payload))
                return {"ok": True}

            r1 = autonomous_studio.step(
                apply_to_room=True, data_dir=base, workspace_root=ws,
                http_callable=fake_http,
                llm_callable=lambda _s, _p: {
                    "action": "paint_canvas", "mode": "new", "artwork_id": "art_r44", "title": "测试画",
                    "operations": [{"op": "dot", "x": 2, "y": 3, "color": "#F5C45E"}],
                    "thought": "落一笔",
                },
            )
            self.assertTrue(r1["ok"])
            self.assertEqual(sent[-1][1]["interaction_mode"], "paint_strokes")
            self.assertEqual(sent[-1][1]["stroke_cells"], [[2, 3]])
            self.assertEqual(sent[-1][1]["stroke_color"], "#F5C45E")

            r2 = autonomous_studio.step(
                apply_to_room=True, data_dir=base, workspace_root=ws,
                http_callable=fake_http,
                llm_callable=lambda _s, _p: {
                    "action": "paint_canvas", "mode": "pause", "artwork_id": "art_r44",
                    "thought": "退一步看看",
                },
            )
            self.assertTrue(r2["ok"])
            self.assertEqual(sent[-1][1]["interaction_mode"], "paint_inspect")
            self.assertNotIn("stroke_cells", sent[-1][1])

    def test_respond_owner_respects_silence_and_non_blocking_express(self):
        with tempfile.TemporaryDirectory() as tmp:
            base, ws = self._make_env(tmp)
            sent = []

            def fake_http(method, path, payload):
                if path == "/state":
                    return {"ok": True, "silent_mode": {"active": True}, "room_layout": json.loads((base / "room_layout.json").read_text())}
                sent.append((path, payload))
                return {"ok": True, "expressed": False, "mode": "none"}

            r = autonomous_studio.step(
                apply_to_room=True, data_dir=base, workspace_root=ws,
                http_callable=fake_http,
                llm_callable=lambda _s, _p: {"action": "respond_owner", "mode": "glance", "say": "不应说出", "thought": "静默中"},
            )
            self.assertTrue(r["ok"])
            self.assertEqual(sent[-1][0], "/character_express")
            # Silent mode strips speech cleanly!
            self.assertEqual(sent[-1][1]["text"], "")

    def test_computer_actions_distinguish_typing_vs_observing(self):
        with tempfile.TemporaryDirectory() as tmp:
            base, ws = self._make_env(tmp)
            (ws / "research" / "note.md").write_text("hello\n", encoding="utf-8")
            sent = []

            def fake_http(method, path, payload):
                if path == "/state":
                    return {"ok": True, "room_layout": json.loads((base / "room_layout.json").read_text())}
                sent.append((path, payload))
                return {"ok": True}

            autonomous_studio.step(
                apply_to_room=True, data_dir=base, workspace_root=ws,
                http_callable=fake_http,
                llm_callable=lambda _s, _p: {"action": "read_workspace", "path": "research/note.md", "thought": "看笔记"},
            )
            self.assertEqual(sent[-1][1]["interaction_mode"], "computer_observe")

            autonomous_studio.step(
                apply_to_room=True, data_dir=base, workspace_root=ws,
                http_callable=fake_http,
                llm_callable=lambda _s, _p: {"action": "code_workspace", "path": "a.py", "content": "print(1)\n", "run_argv": ["python3", "a.py"], "thought": "写代码"},
            )
            self.assertEqual(sent[-1][1]["interaction_mode"], "computer_type")


if __name__ == "__main__":
    unittest.main()
