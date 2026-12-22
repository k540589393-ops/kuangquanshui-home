"""Local, deterministic tests. Never use the user's QQ, real model or live room."""
import datetime as dt
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "brain"))
import autonomous_studio
import qq_trial
import work_showcase as ws


class Showcase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.work = self.base / "mac_ws/workspace"
        self.latest = self.base / "showcase/latest.json"
        self.time = dt.datetime(2026, 12, 17, 10, 0).astimezone()
        (self.base / "room_layout.json").write_text('{"grid_size":[10,10],"items":[]}')

    def create(self, action, **fields):
        return autonomous_studio.step(data_dir=self.base, apply_to_room=False,
            trigger="scheduled_heartbeat", llm_callable=lambda *_:dict(action=action, **fields))

    def paint(self):
        self.create("paint_canvas", mode="new", artwork_id="dew", title="晨露",
                    operations=[dict(op="dot", x=2, y=1, color="#3399AA")])

    def show(self, callback=lambda *_:{"pick":0}, allowed=lambda:True):
        return ws.present(self.base, self.work, lambda:self.time, allowed, callback)

    def test_clock(self):
        hours = [h for h in range(24) if ws.slot(self.time.replace(hour=h).astimezone(dt.timezone.utc))]
        self.assertEqual(hours, [10, 12, 14, 16, 18, 20, 22])
        self.assertFalse(ws.slot(self.time.replace(minute=15)))

    def test_decline_busy_and_changed(self):
        self.paint()
        self.assertEqual(self.show(allowed=lambda:False), "inactive")
        self.assertFalse(self.latest.exists())
        self.assertEqual(self.show(callback=lambda *_:{"pick":None}), "declined")
        self.assertEqual(self.show(), "duplicate")
        self.time += dt.timedelta(hours=2)
        def finish(*args):
            self.create("paint_canvas", mode="complete", artwork_id="dew")
            return {"pick":0}
        self.assertEqual(self.show(finish), "changed")
        self.assertEqual(self.show(), "empty")

    def test_unchanged_restart_and_next_version(self):
        self.paint()
        self.assertEqual(self.show(), "ready")
        self.assertEqual(ws.read(self.latest)["card"]["pixels"][1][2].upper(), "#3399AA")
        self.assertEqual(self.show(), "duplicate")
        self.time += dt.timedelta(hours=2)
        self.assertEqual(self.show(), "empty")
        self.create("paint_canvas", mode="resume", artwork_id="dew",
                    operations=[dict(op="dot", x=3, y=4, color="#878788")])
        self.time += dt.timedelta(hours=2)
        self.assertEqual(self.show(), "ready")
        self.assertEqual(ws.read(self.latest)["card"]["changes"], "上次 1 笔")
        self.assertEqual(len(list((self.latest.parent/"archive").glob("*.json"))), 2)

    def test_legacy_draft_replay_and_non_automatic_filter(self):
        self.paint()
        history = self.base / "studio_history.jsonl"
        row = ws.read(history)
        row["outcome"]["canvas_receipt"].pop("pixel_version")
        history.write_text(json.dumps(row))
        self.assertEqual(len(ws.candidates(self.base, self.work, {})), 1)
        row["trigger_source"] = "manual"
        history.write_text(json.dumps(row))
        self.assertEqual(self.show(), "empty")

    def test_scene_cache(self):
        self.create("propose_project", id="tile", name="样片", grid=[4,4])
        self.create("write_scene_code", code="box(0,0,0,1,1,1,'#12AABB')")
        self.assertEqual(self.show(), "ready")
        self.assertEqual(len(ws.read(self.latest)["card"]["voxels"]), 8)

    def test_edited_or_unattributed_pixels(self):
        self.paint()
        path = self.base / "works/canvases/dew.json"
        canvas = ws.read(path)
        canvas["pixels"][1][2] = "#FFFFFF"
        path.write_text(json.dumps(canvas))
        self.assertEqual(self.show(), "empty")

    def test_code_structure_only_and_source_match(self):
        self.create("code_workspace", path="study.py", content="def move():\n    return 'private specimen'")
        self.assertEqual(self.show(), "ready")
        self.assertEqual(ws.read(self.latest)["card"]["symbols"], ["move"])
        self.assertNotIn("private specimen", self.latest.read_text())
        (self.work / "study.py").write_text("print('tampered')")
        self.assertFalse(ws.candidates(self.base, self.work, {}))

    def test_only_verified_qq_proposal(self):
        def model(*_):
            return {"action":"send_text", "text":"test"}
        ui = dict(own_account=True, owner_dm=True, empty_editor=True)
        self.assertEqual(qq_trial.propose(ui, [], model)["action"], "send_text")
        for key in ui:
            self.assertEqual(qq_trial.propose({**ui,key:False}, [], model)["action"], "wait")
        self.assertEqual(qq_trial.propose(ui, [], lambda *_:{"action":"wait"})["action"], "wait")
