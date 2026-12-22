"""Offline tests. No NAS, live room, external model or user diary needed."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "brain"))
import life_engine as engine
import room_memory as m

DAY = "2026-12-16"


def row(text, **meta):
    return {
        "user_id": "muika",
        "role": "assistant",
        "memory": text,
        "metadata": dict({"kind": "diary", "day": DAY}, **meta),
    }


def state():
    return {
        "room_pid": 111,
        "current_item_id": "",
        "room_layout": {
            "items": [
                {"id": "easel", "type": "easel"},
                {"id": "bed", "type": "bed"},
                {"id": "storage_box", "type": "storage_box", "binding": "nas"},
                {"id": "photo", "type": "diary", "binding": "nas_photos"},
            ]
        },
        "wishes": [
            {
                "id": "wish_rimworld_painting",
                "title": "殖民地往事",
                "target_items": ["easel", "storage_box", "photo"],
                "status": "active",
            }
        ],
    }


class RoomMemoryTest(unittest.TestCase):
    def test_ownership_visibility_and_deduplication(self):
        records = [
            dict(row("猫"), user_id="zhao"),
            row("猫", kind="conversation"),
            row("猫", test=True),
            row("猫", visibility="private"),
            row("猫", deleted=True),
            row("猫", retracted=True),
            row("猫", day="2001-12-31"),
            dict(row("猫"), role="user"),
        ]
        self.assertEqual(m.summarize(records, [DAY]), [])
        a = dict(row("睡觉"), created_at="01")
        b = dict(
            row("私人原文 殖民地", intentions='[{"description":"想问某个人","status":"forming"}]'),
            created_at="02",
        )
        self.assertEqual(
            m.summarize([b, a], [DAY]),
            [{"day": DAY, "topics": ["殖民地往事"], "goals": ["牵挂和等待"]}],
        )

    def test_memory_changes_action_and_active_wish(self):
        s = state()

        def first(text):
            return m.candidates(s, m.summarize([row(text)], [DAY]), [])

        self.assertEqual(first("睡觉")[0]["item"], "bed")
        self.assertEqual([c["item"] for c in first("殖民地")], ["easel"])
        self.assertEqual(first("殖民地")[0]["wish_id"], "wish_rimworld_painting")
        s["wishes"][0]["status"] = "completed"
        self.assertFalse(first("殖民地")[0]["wish_id"])

    def test_no_nas_no_fiction(self):
        with (
            patch.object(m, "fetch", side_effect=TimeoutError),
            patch.object(m, "model_choice") as model,
        ):
            p = m.plan(state(), {"enabled": True}, [], True)
            self.assertEqual((p["choices"], p["memories"], p["mode"]), ([], [], "local_wishes"))
            model.assert_not_called()

    def test_model_failure_retains_memories(self):
        with (
            patch.object(m, "fetch", return_value=m.summarize([row("殖民地")], [DAY])),
            patch.object(m, "model_choice", side_effect=ValueError),
        ):
            p = m.plan(state(), {"enabled": True}, [], True)
            self.assertEqual((p["mode"], p["choices"][0]["item"]), ("local_memory", "easel"))

    def test_no_external_raw_content_or_arbitrary_model_commands(self):
        s = state()
        s["wishes"][0]["title"] = "私人名字"
        options = m.candidates(s, m.summarize([row("私人名字 殖民地")], [DAY]), [])
        with patch.object(m, "PLIST") as plist, patch.object(m.subprocess, "run") as run:
            import plistlib

            plist.read_bytes.return_value = plistlib.dumps({"ProgramArguments": ["node"]})
            run.return_value.stdout = '{"choice":99,"thought":"任意指令"}'
            self.assertRaises(ValueError, m.model_choice, options, [{"topic": "私人名字"}])
            self.assertNotIn("私人名字", str(json.loads(run.call_args.kwargs["input"])))

    def test_pause_and_session_change_cancel_publish(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(engine, "DATA_DIR", Path(tmp)),
            patch.object(m, "plan", return_value={}) as plan,
            patch.object(engine, "http_json") as http,
        ):
            cfg = {"enabled": True}
            self.assertFalse(
                engine.publish_life_plan(cfg, {"autonomy_paused": True}, True)["result_ok"]
            )
            plan.assert_not_called()
            for live in [{"room_pid": 111, "autonomy_paused": True}, {"room_pid": 112}]:
                http.return_value = live
                self.assertFalse(engine.publish_life_plan(cfg, state(), True)["result_ok"])
            self.assertFalse(list(Path(tmp).iterdir()))

    def test_model_budget_and_atomic_publish(self):
        s = state()
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(engine, "DATA_DIR", Path(tmp)),
            patch.object(m, "plan") as plan,
            patch.object(engine, "http_json", return_value=s),
        ):
            plan.side_effect = lambda *args: {
                "mode": "persona",
                "model": "ok",
                "choices": [],
                "status": "online",
            }
            for automatic, expected in [(True, True), (True, False), (False, True)]:
                self.assertTrue(
                    engine.publish_life_plan({"enabled": True}, s, automatic)["result_ok"]
                )
                self.assertEqual(plan.call_args.args[-1], expected)
            self.assertEqual((Path(tmp) / ".life_plan.json").stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
