"""Isolated nine-room decisions. The bridge, planner and all save data are local fixtures."""
from __future__ import annotations

import datetime
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "brain"))

import autonomous_studio
import home_life
import home_rooms
import sleep_schedule
import world_graph
from studio import rooms


class RoomFixture(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name) / "data"
        sample = Path(folder.name) / "fixture.json"
        layout = home_rooms.example_layout()
        for it in layout["items"]:
            if it["type"] in ("easel", "computer", "bed"):
                it["id"] = "my_" + it["type"]
        sample.write_text(json.dumps(layout))
        self.index = home_rooms.export_home(sample, self.base)
        self.rid = self.index["active_room_id"]
        self.grid = self.index["character_pose"]["grid"]
        self.assertEqual(self.rid, "main_room")
        self.posts, self.payloads = [], []
        self.fault = ""
        self.decision = ""

    def state(self):
        idx = world_graph.load_world_index(self.base)
        room = rooms.read_layout(self.base, self.rid, idx["rooms"][self.rid])
        state = {
            "ok": True, "room_pid": 11, "active_room_id": self.rid, "character_grid": self.grid,
            "room_layout": room, "world_version": idx["world_version"], "room_count": len(idx["rooms"]),
            "walking": False, "autonomy_paused": False, "activity_in_progress": False,
            "decision_id": self.decision, "item_ids": [it["id"] for it in room["items"]],
        }
        if self.fault in ("walking", "autonomy_paused", "activity_in_progress"):
            state[self.fault] = True
        if self.rid == "bathroom" and self.fault == "different_process":
            state["room_pid"] += 1
        return state

    def bridge(self, method, path, body):
        if method == "GET":
            self.assertIn(path, ("/state", "/travel_status"))
            state = self.state()
            if path == "/travel_status" and self.fault == "interrupted":
                state["autonomy_paused"] = True
            return state
        self.assertEqual(method, "POST")
        self.posts.append((path, body))
        if path == "/walk_segment":
            self.assertEqual(body["active_room_id"], self.rid)
            self.assertEqual(body["start"], self.grid)
            if self.fault.startswith("reject:"):
                return {"ok": False, "error": self.fault.split(":", 1)[1]}
            self.decision = body["decision_id"]
            self.grid = body["grid"]
            return {"ok": True, "execution_status": "in_transit"}
        if path == "/sync_world":
            idx = world_graph.load_world_index(self.base)
            self.rid, self.grid = idx["active_room_id"], idx["character_pose"]["grid"]
            rb = self.state()
            if self.rid == "bathroom":
                if self.fault == "missing_grid":
                    rb.pop("character_grid")
                if self.fault == "missing_item":
                    rb["item_ids"] = []
            return rb
        if path == "/use_furniture":
            self.assertEqual(body["expected_room_id"], self.rid)
            self.assertIn(body["item_id"], self.state()["item_ids"])
            return {"ok": self.fault != "declined", "active_room_id": self.rid, "item_id": body["item_id"],
                    "decision_id": body["decision_id"], "arrived": False, "execution_status": "in_transit"}
        self.assertEqual(path, "/hold_decision")
        return {"ok": True}

    def decide(self, action="daily_activity", **fields):
        def choose(prompt, payload):
            self.payloads.append(payload)
            return {"action": action, "thought": "我的选择", **fields}
        self.posts.clear()
        return autonomous_studio.step(
            data_dir=self.base, apply_to_room=True, http_callable=self.bridge,
            llm_callable=choose, trigger="synthetic_test", now_iso_override="2026-12-20T10:30:00",
        )


class RoomFreedomTests(RoomFixture):

    def test_rest_options_and_target_validation(self):
        self.assertTrue(self.decide("world_expand", op="enter_room", room_id="bathroom")["ok"])
        self.assertTrue(self.decide("keep_current")["ok"])
        options = self.payloads[-1]["rest_options"]
        self.assertEqual(options["beds"], [dict(action="rest",room_id="bedroom",item_id="my_bed")])
        self.assertTrue(self.decide(**options["here"])["ok"])
        self.assertEqual(self.rid,"bathroom")
        self.assertFalse(self.decide("rest",item_id="my_bed")["ok"])
        self.assertFalse(self.posts)
        self.assertFalse(self.decide("rest",room_id="bedroom",item_id="stale")["ok"])
        self.assertFalse(self.posts)
        self.assertTrue(self.decide(**options["beds"][0],sleep_until="11:30")["ok"])
        self.assertEqual(self.rid,"bedroom")
        self.assertEqual(self.posts[-1][1]["interaction_mode"],"sleep")
        self.assertIn("wake_at",sleep_schedule.load_sleep_schedule(self.base))

    def test_explicit_daily_bed_sleep_keeps_schedule(self):
        result = self.decide(room_id="bedroom",item_id="my_bed",interaction_mode="sleep",sleep_minutes=30)
        self.assertTrue(result["ok"])
        self.assertEqual(self.rid,"bedroom")
        gate = sleep_schedule.check_wake_gate(self.base,live_state=self.state(),
                                             now_dt=datetime.datetime(2026,12,20,10,40))
        self.assertFalse(gate["should_run"])

    def test_walk_rejection_retains_only_known_reasons_without_retry(self):
        for error, expected in (("room_busy", "room_busy"), ("door_changed", "door_changed"),
                                ("untrusted details", "walk_rejected")):
            self.fault = "reject:" + error
            result = self.decide("world_expand", op="enter_room", room_id="kitchen")
            self.assertFalse(result["ok"])
            self.assertEqual(result["execution_status"], expected)
            self.assertEqual([path for path, _ in self.posts], ["/walk_segment"])
            self.assertEqual(world_graph.load_world_index(self.base)["active_room_id"], "main_room")

    def test_door_only_then_inventory_and_return(self):
        result = self.decide("world_expand", op="enter_room", room_id="bathroom")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["outcome"]["transition_mode"], "walked_doors")
        self.assertEqual([p for p, b in self.posts], ["/walk_segment", "/sync_world"] * 2)
        overview = self.payloads[-1]["world_overview"]
        self.assertEqual(overview["room_count"], 9)
        for room in overview["rooms"]:
            self.assertTrue(room["reachable"] and room["items"])
            for item in room["items"]:
                self.assertTrue(item["reachable"])
                self.assertNotIn("voxels", item)
        result = self.decide("keep_current")
        self.assertTrue(result["ok"])
        self.assertEqual([p for p, b in self.posts], ["/hold_decision"])
        self.assertEqual(self.rid, "bathroom")
        self.assertCountEqual([it["id"] for it in self.payloads[-1]["existing_items"]], self.state()["item_ids"])
        self.assertTrue(self.decide("world_expand", op="enter_room", room_id="main_room")["ok"])
        self.assertEqual(self.rid, "main_room")

    def test_each_amenity_uses_its_own_mode_and_never_counts_arrival_as_use(self):
        for iid, (rid, _, _, _, mode, _) in home_rooms.APPLIANCES.items():
            with self.subTest(iid=iid):
                origin = self.rid
                result = self.decide(room_id=rid, item_id=iid)
                self.assertTrue(result["ok"], result)
                self.assertEqual(result["action"], "daily_activity")
                self.assertEqual(result["execution_status"], "accepted")
                self.assertFalse(result["outcome"]["room_receipt"]["arrived"])
                self.assertEqual(result["work_id"], "")
                self.assertEqual(self.rid, rid)
                self.assertEqual(self.posts[-1][0], "/use_furniture")
                self.assertEqual(self.posts[-1][1]["interaction_mode"], mode)
                if iid == "shower":
                    self.assertEqual(self.posts[-1][1]["thought"], "")
                if origin == rid:
                    self.assertEqual(len(self.posts), 1)
                else:
                    self.assertEqual(self.posts[-2][0], "/sync_world")
                    self.assertEqual(result["outcome"]["room_entry"]["sync_state"], "synced")
        result = self.decide(room_id="main_room", item_id="sunny_cat", interaction_mode="pet_cat")
        self.assertTrue(result["ok"])
        self.assertEqual(self.posts[-1][1]["interaction_mode"], "pet_cat")

    def test_private_shower_remains_private_with_a_different_id(self):
        path = self.base / self.index["rooms"]["bathroom"]["layout_file"]
        layout = json.loads(path.read_text())
        next(it for it in layout["items"] if it["type"] == "shower")["id"] = "stall"
        path.write_text(json.dumps(layout))
        result = self.decide(room_id="bathroom", item_id="stall")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["outcome"]["item_type"], "shower")
        self.assertEqual(self.posts[-1][1]["thought"], "")

    def test_godot_integer_float_coordinates_are_usable_but_never_rounded(self):
        path = self.base / self.index["rooms"]["kitchen"]["layout_file"]
        kitchen = json.loads(path.read_text())
        stove = next(it for it in kitchen["items"] if it["id"] == "stove")
        x, z = stove["interact_cell"]
        for invalid in ([x + 0.25, float(z)], [bool(x), z], [x, str(z)]):
            stove["interact_cell"] = invalid
            path.write_text(json.dumps(kitchen))
            self.assertFalse(self.decide(room_id="kitchen", item_id="stove")["ok"])
            self.assertFalse(self.posts)
        stove["interact_cell"] = [float(x), float(z)]
        path.write_text(json.dumps(kitchen))
        self.assertTrue(self.decide(room_id="kitchen", item_id="stove")["ok"])
        self.assertEqual(self.posts[-1][0], "/use_furniture")

    def test_old_layout_keeps_its_fingerprint_but_offers_no_retired_action(self):
        path = self.base / self.index["rooms"]["bathroom"]["layout_file"]
        layout = json.loads(path.read_text())
        legacy = {"id": "toilet", "type": "toilet", "grid": [3, 3], "interact_cell": [3, 4],
                  "footprint": [1, 1], "interact_pose": "use_toilet"}
        self.index["rooms"]["bathroom"]["name"] = "卫生间"
        world_graph.save_world_index(self.base, self.index)
        layout["items"].append(legacy)
        path.write_text(json.dumps(layout))
        before = path.read_bytes()
        self.assertEqual([], rooms.modes(legacy))
        self.assertFalse(rooms.retired({"id": "toilet", "type": "custom"}))
        self.assertFalse(self.decide(room_id="bathroom", item_id="toilet")["ok"])
        self.assertFalse(self.posts)
        self.assertTrue(self.decide("world_expand", op="enter_room", room_id="bathroom")["ok"])
        overview = self.payloads[-1]["world_overview"]
        bath = next(r for r in overview["rooms"] if r["room_id"] == "bathroom")
        self.assertEqual("洗浴间", bath["name"])
        self.assertEqual(3, bath["item_count"])
        self.assertNotIn("toilet", [it["id"] for it in bath["items"]])
        self.assertTrue(self.decide("keep_current")["ok"])
        self.assertNotIn("toilet", [it["id"] for it in self.payloads[-1]["existing_items"]])
        self.assertEqual(before, path.read_bytes())

    def test_invalid_requests_never_start_walking(self):
        for plan in (
            {"item_id": "stove"}, {"item_id": "stove", "room_id": "bathroom"},
            {"item_id": "stove", "room_id": "kitchen", "interaction_mode": "pet_cat"},
            {"item_id": "sunny_cat", "interaction_mode": "cook"},
            {"item_id": "toilet", "room_id": "bathroom", "interaction_mode": "shower"},
            {"item_id": "washbasin", "room_id": "not_a_room"},
        ):
            with self.subTest(plan=plan):
                self.assertFalse(self.decide(**plan)["ok"])
                self.assertEqual(self.posts, [])
        idx = world_graph.load_world_index(self.base)
        idx["connections"] = []
        world_graph.save_world_index(self.base, idx)
        self.assertFalse(self.decide(room_id="kitchen", item_id="stove")["ok"])
        self.assertEqual(self.posts, [])

    def test_no_movement_when_busy_or_paused_and_no_retry_after_decline(self):
        for fault in ("autonomy_paused", "walking", "activity_in_progress"):
            self.fault = fault
            self.assertFalse(self.decide(item_id="washbasin", room_id="bathroom")["ok"])
            self.assertEqual(self.posts, [])
        self.fault = "declined"
        result = self.decide(item_id="sunny_cat")
        self.assertFalse(result["ok"])
        self.assertFalse(result["target_item"])
        self.assertEqual([p for p, b in self.posts], ["/use_furniture"])

    def test_no_use_without_final_readback(self):
        for fault in ("interrupted", "missing_grid", "missing_item", "different_process"):
            with self.subTest(fault=fault):
                self.fault = fault
                result = self.decide(item_id="washbasin", room_id="bathroom")
                self.assertFalse(result["ok"], result)
                self.assertNotIn("/use_furniture", [p for p, b in self.posts])
                self.fault = ""
                if self.rid != "main_room":
                    self.assertTrue(self.decide("world_expand", op="enter_room", room_id="main_room")["ok"])

    def test_crossing_requires_fresh_completion_before_another_door_or_item(self):
        bridge = self.bridge

        def cross(method, path, body):
            result = bridge(method, path, body)
            if path == "/walk_segment":
                result["crossing_id"] = "door-step"
            elif path == "/sync_world":
                self.assertEqual(body, {"crossing_id": "door-step", "decision_id": self.decision, "room_pid": 11})
                result.update(execution_status="crossing_door", crossing_id="door-step",
                              walking=True, crossing_complete=False)
            elif path == "/travel_status" and self.rid != "main_room":
                if fault == "disconnected":
                    raise ConnectionError("lost readback")
                result.update(crossing_id="door-step", crossing_complete=True)
                result.update(fault)
            return result

        for fault in ("disconnected", {"crossing_complete": False}, {"crossing_id": "previous-step"},
                      {"room_pid": 12}, {"autonomy_paused": True}, {"decision_id": "other"}):
            with self.subTest(fault=fault):
                self.bridge = cross
                result = self.decide(item_id="washbasin", room_id="bathroom")
                self.assertFalse(result["ok"], result)
                self.assertEqual([p for p, _ in self.posts], ["/walk_segment", "/sync_world"])
                self.assertNotIn(self.rid, ("main_room", "bathroom"))
                self.bridge = bridge
                self.assertTrue(self.decide("world_expand", op="enter_room", room_id="main_room")["ok"])

    def test_rest_requires_explicit_room_before_travel_and_uses_arrival_baseline(self):
        self.assertTrue(self.decide("rest")["ok"])
        self.assertEqual([p for p, b in self.posts], ["/hold_decision"])
        self.assertEqual(self.rid, "main_room")
        result = self.decide("rest", room_id="bedroom", sleep_minutes=30)
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.posts[-1][1]["item_id"], "my_bed")
        gate = sleep_schedule.check_wake_gate(
            self.base, live_state=self.state(), now_dt=datetime.datetime(2026, 12, 20, 10, 40))
        self.assertFalse(gate["should_run"], gate)

    def test_workspace_and_painting_never_move_to_another_room(self):
        result = self.decide("paint_canvas", mode="new", artwork_id="test_art")
        self.assertTrue(result["ok"])
        self.assertEqual(result["execution_status"], "canvas_saved")
        self.assertFalse(result["target_item"])
        self.assertEqual(self.posts, [])

        def free_cell():
            layout = self.state()["room_layout"]
            reserved = {tuple(d["cell"]) for d in layout["doorways"]}
            reserved.update(tuple(it["interact_cell"]) for it in layout["items"] if "interact_cell" in it)
            return list(min(world_graph._walkable_set(layout) - reserved - {tuple(self.grid)}))

        result = self.decide("propose_project", id="sample", grid=free_cell())
        self.assertTrue(result["ok"])
        self.assertFalse(result["target_item"])
        self.assertEqual(self.posts, [])
        self.assertTrue(self.decide("world_expand", op="enter_room", room_id="studio")["ok"])
        result = self.decide("paint_canvas", mode="resume", artwork_id="test_art",
                             operations=[{"op": "dot", "x": 1, "y": 2, "color": "#55CCDD"}])
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.posts[-1][1]["item_id"], "my_easel")
        self.assertTrue(self.decide("world_expand", op="enter_room", room_id="study")["ok"])
        result = self.decide("propose_project", id="sample2", grid=free_cell())
        self.assertTrue(result["ok"])
        self.assertEqual(result["target_item"], "my_computer")
        self.assertEqual(self.posts[-1][1]["item_id"], "my_computer")

    def test_disk_and_bridge_disagree_no_planning_or_travel(self):
        self.rid = "study"
        result = self.decide(room_id="kitchen", item_id="stove")
        self.assertEqual(result["execution_status"], "room_sync_pending")
        self.assertEqual(self.payloads, [])
        self.assertEqual(self.posts, [])

    def test_broken_active_room_does_not_fall_back_to_main(self):
        self.assertTrue(self.decide("world_expand", op="enter_room", room_id="kitchen")["ok"])
        (self.base / self.index["rooms"]["kitchen"]["layout_file"]).unlink()
        result = autonomous_studio.step(data_dir=self.base, apply_to_room=False,
            llm_callable=lambda *_: self.fail("must not plan with the wrong inventory"))
        self.assertEqual(result["execution_status"], "room_layout_unavailable")

    def test_private_activities_are_local_only(self):
        path = self.base / "2026-12-20.jsonl"
        path.write_text("".join(json.dumps({"item": iid, "source": "autonomous_studio",
            "started": "2026-12-20T10:30:00", "ended": "2026-12-20T10:30:10"}) + "\n"
            for iid in ("shower", "toilet", "stove")))
        rows, _ = home_life.read_events(path, 0)
        self.assertEqual([row["item"] for row in rows], ["stove"])


if __name__ == "__main__":
    unittest.main()
