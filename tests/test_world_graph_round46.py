import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "brain"))

import world_graph


class TestRound46MultiRoomAndFloors(unittest.TestCase):
    def _make_legacy_home(self, tmp: str) -> Path:
        base = Path(tmp) / "data"
        base.mkdir(parents=True)
        (base / "room_layout.json").write_text(json.dumps({
            "schema_version": 1,
            "grid_size": [10, 10],
            "theme": "cozy_wood",
            "layout_version": 3,
            "items": [
                {"id": "easel", "type": "easel", "grid": [7, 4], "footprint": [1, 1]},
                {"id": "blocker", "type": "custom", "grid": [9, 2], "footprint": [1, 1]},
            ],
        }, ensure_ascii=False), encoding="utf-8")
        return base

    def test_resume_exact_expansion_after_index_interruption(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            base = self._make_legacy_home(tmp)
            prev = world_graph.apply_world_expansion(
                base, dry_run=True, room_spec={"room_id": "annex", "room_size": [6, 6]},
                connection_spec={"kind": "door", "from_cell": [9, 5], "to_cell": [0, 3]})
            self.assertTrue(prev["ok"], prev)
            def publish():
                return world_graph.apply_world_expansion(base, expansion_sha256=prev["expansion_sha256"])
            with patch.object(world_graph, "save_world_index", side_effect=OSError("interrupted")):
                with self.assertRaises(OSError):
                    publish()
            room = base / "rooms" / "annex.json"
            original = room.read_bytes()
            room.write_text("{}")
            self.assertEqual(publish()["execution_status"], "expansion_recovery_conflict")
            self.assertEqual(room.read_text(), "{}")
            room.write_bytes(original)
            with patch.object(world_graph, "save_room_layout_by_meta", side_effect=AssertionError("rewrite")):
                result = publish()
            self.assertTrue(result["ok"], result)
            self.assertTrue(result["resumed_room_write"])
            self.assertEqual(publish()["execution_status"], "expansion_preview_stale")
            import room_sandbox
            blocked = room_sandbox.check_placement_collision([0, 3], [1, 1], layout=json.loads(room.read_text()),
                entrances=room_sandbox.connection_cells(world_graph.load_world_index(base), "annex"))
            self.assertEqual(blocked["conflict"], "blocked_connection")
            save = world_graph.save_world_index
            def stop_after_index(*args):
                save(*args)
                raise OSError("interrupted before cleanup")
            sid = result["rollback_snapshot_id"]
            with patch.object(world_graph, "save_world_index", side_effect=stop_after_index):
                with self.assertRaises(OSError):
                    world_graph.rollback_world_snapshot(base, sid)
            self.assertTrue(room.exists())
            room.write_text("{}")
            self.assertFalse(world_graph.rollback_world_snapshot(base, sid)["ok"])
            self.assertEqual(room.read_text(), "{}")
            room.write_bytes(original)
            self.assertEqual(world_graph.rollback_world_snapshot(base, sid)["removed_room_ids"], ["annex"])
            self.assertFalse(room.exists())

    def test_backward_compatible_with_single_room_legacy_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = self._make_legacy_home(tmp)
            ov = world_graph.summarize_world(base)
            self.assertEqual(ov["room_count"], 1)
            self.assertEqual(ov["active_room_id"], "main_room")
            self.assertEqual(ov["rooms"][0]["grid_size"], [10, 10])
            self.assertEqual(ov["rooms"][0]["item_count"], 2)
            # Lazy load must NOT create world_index.json until an expansion/move happens
            self.assertFalse((base / "world_index.json").exists())

    def test_two_rooms_bidirectional_door_move_persist_and_group_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = self._make_legacy_home(tmp)
            # 1. Dry-run preview first
            prev = world_graph.apply_world_expansion(
                base,
                room_spec={"room_id": "sample_annex", "name": "示例侧间", "floor": 0, "grid_size": [6, 6]},
                connection_spec={"connection_id": "door_east", "kind": "door", "from_room": "main_room", "from_cell": [9, 5], "to_room": "sample_annex", "to_cell": [0, 3]},
                expected_world_version=1,
                origin_source="developer_isolated_sample",
                dry_run=True,
            )
            self.assertTrue(prev["ok"], prev)
            self.assertTrue(prev["dry_run"])
            self.assertFalse((base / "rooms" / "sample_annex.json").exists())

            # 2. Actual transactional expansion
            exp = world_graph.apply_world_expansion(base, expansion_sha256=prev["expansion_sha256"])
            self.assertTrue(exp["ok"], exp)
            self.assertEqual(exp["world_version"], 2)
            self.assertTrue((base / "rooms" / "sample_annex.json").exists())

            # 3. Cross-room move & restart persistence
            mv = world_graph.move_character_room(base, "sample_annex", [3, 3])
            self.assertTrue(mv["ok"], mv)
            self.assertEqual(mv["route"]["hops"], 1)
            reloaded = world_graph.load_world_index(base)
            self.assertEqual(reloaded["character_pose"]["room_id"], "sample_annex")
            self.assertEqual(reloaded["character_pose"]["grid"], [3, 3])

            # 4. Return to main_room works cleanly
            mv_back = world_graph.move_character_room(base, "main_room", [5, 5])
            self.assertTrue(mv_back["ok"], mv_back)
            self.assertEqual(mv_back["room_id"], "main_room")

            # 5. Atomic full-group rollback removes sample_annex & preserves legacy room_layout.json
            rb = world_graph.rollback_world_snapshot(base, exp["rollback_snapshot_id"])
            self.assertTrue(rb["ok"], rb)
            self.assertEqual(rb["restored_rooms"], ["main_room"])
            self.assertFalse((base / "rooms" / "sample_annex.json").exists())
            self.assertTrue((base / "room_layout.json").exists())

    def test_second_floor_stairs_and_rejection_of_blocked_or_mismatched_connections(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = self._make_legacy_home(tmp)
            # Blocked exit cell [9, 2] (occupied by `blocker`) must be safely rejected!
            bad_block = world_graph.apply_world_expansion(dry_run=True, data_dir=base,
                room_spec={"room_id": "blocked_room", "floor": 0, "grid_size": [6, 6]},
                connection_spec={"connection_id": "c_bad", "kind": "door", "from_room": "main_room", "from_cell": [9, 2], "to_room": "blocked_room", "to_cell": [0, 2]},
            )
            self.assertFalse(bad_block["ok"])
            self.assertIn("blocked_connection_entry", bad_block["error"])

            # Door across different floors must be rejected!
            bad_floor = world_graph.apply_world_expansion(dry_run=True, data_dir=base,
                room_spec={"room_id": "loft", "floor": 1, "grid_size": [6, 6]},
                connection_spec={"connection_id": "c_floor", "kind": "door", "from_room": "main_room", "from_cell": [8, 8], "to_room": "loft", "to_cell": [1, 1]},
            )
            self.assertFalse(bad_floor["ok"])
            self.assertIn("door_requires_same_floor", bad_floor["error"])

            # Stairs to floor 1 succeeds & supports cross-floor roundtrip!
            candidate = world_graph.apply_world_expansion(
                base, dry_run=True,
                room_spec={"room_id": "loft", "name": "二层露台样例", "floor": 1, "grid_size": [6, 6]},
                connection_spec={"connection_id": "stairs_up", "kind": "stairs", "from_room": "main_room", "from_cell": [8, 8], "to_room": "loft", "to_cell": [1, 1]},
                expected_world_version=1,
                origin_source="developer_isolated_sample",
            )
            self.assertTrue(candidate["ok"], candidate)
            ok_stairs = world_graph.apply_world_expansion(base, expansion_sha256=candidate["expansion_sha256"])
            self.assertTrue(ok_stairs["ok"], ok_stairs)
            mv_up = world_graph.move_character_room(base, "loft", [3, 3])
            self.assertTrue(mv_up["ok"], mv_up)
            self.assertEqual(mv_up["floor"], 1)

            # Version conflict must be rejected!
            stale_ver = world_graph.apply_world_expansion(dry_run=True, data_dir=base,
                room_spec={"room_id": "extra", "floor": 0, "grid_size": [5, 5]},
                expected_world_version=1,
            )
            self.assertFalse(stale_ver["ok"])
            self.assertEqual(stale_ver["execution_status"], "world_version_conflict")


if __name__ == "__main__":
    unittest.main()
