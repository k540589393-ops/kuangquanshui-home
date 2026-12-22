"""The nine-room layout is an offline export. Never involve a running desktop."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "brain"))
import home_rooms
import room_sandbox
import world_graph


def center(room):
    return [n // 2 for n in room["grid_size"]]


def world_cell(meta, cell):
    x, _, z = meta["world_origin"]
    return x + cell[0], z + cell[1]


def sample():
    src = home_rooms.example_layout()
    src.update(layout_version=12, window_view="ocean")
    for i in src["items"]:
        if i["type"] == "rug":
            i["grid"] = [4.0, 4.0]
        elif i["type"] == "sunny_cat":
            i.update(grid=[6.0, 5.0], interact_cell=[5.0, 5.0])
        elif i["type"] == "easel":
            i.update(id="canvas_1", binding="art", pixel_grid=[["#7788ee"] * 8 for _ in range(8)])
    src["items"].extend([
        {"id": "lamp", "type": "custom", "grid": [6.0, 2.0], "footprint": [1, 1],
         "interact_cell": [6, 3], "voxels": [[1, 4, 5, "#aaffdd", True]],
         "observable_state": {"brightness": "low"}, "source_sha256": "fixture"},
        {"id": "postcard", "type": "custom", "grid": [8, 5], "footprint": [1, 2],
         "interact_cell": [8, 7], "interact_points": {"default": [0.5, 0.9, 0.0]}},
    ])
    return src


class HomeRoomsTests(unittest.TestCase):
    def test_preserves_source_objects_once_and_declares_appliances(self):
        source = sample()
        previous = copy.deepcopy(source)
        world, rooms = home_rooms.build_home(source)
        self.assertEqual(previous, source)
        self.assertEqual(9, len(world["rooms"]))
        self.assertEqual(12, len(world["connections"]))
        self.assertEqual(world["character_pose"]["grid"], center(rooms["main_room"]))
        self.assertEqual(rooms["main_room"]["window_view"], "ocean")
        self.assertEqual(rooms["main_room"]["layout_version"], 13)
        ids = [it["id"] for layout in rooms.values() for it in layout["items"]]
        self.assertCountEqual(ids, [it["id"] for it in previous["items"]]
                              + list(home_rooms.APPLIANCES) + list(home_rooms.FITTINGS))
        for it in previous["items"]:
            dest = home_rooms.FURNITURE[it["type"]][0] if it["type"] in home_rooms.FURNITURE else "main_room"
            found = next(x for x in rooms[dest]["items"] if x["id"] == it["id"])
            for key, value in it.items():
                if key not in ("grid", "interact_cell"):
                    self.assertEqual(found[key], value)
            if it["type"] == "custom":
                self.assertEqual([x-y for x, y in zip(it["interact_cell"], it["grid"])],
                                 [x-y for x, y in zip(found["interact_cell"], found["grid"])])
        self.assertEqual([6, 3], next(x for x in rooms["main_room"]["items"] if x["id"] == "sunny_cat")["grid"])
        expected = {
            "kitchen": {"stove": "cook", "dining_table": "eat", "kitchen_sink": "wash_food"},
            "bathroom": {"washbasin": "wash_hands", "shower": "shower"},
        }
        self.assertEqual("洗浴间", world["rooms"]["bathroom"]["name"])
        self.assertEqual({"washbasin": [0, 1], "shower": [3, 1], "linen_rack": [1, 1]},
                         {it["type"]: it["grid"] for it in rooms["bathroom"]["items"]})
        for room, fixtures in expected.items():
            self.assertEqual(fixtures, {it["id"]: it["interact_pose"] for it in rooms[room]["items"]
                                        if it["type"] in home_rooms.APPLIANCES})
            for item in rooms[room]["items"]:
                x, z = item["grid"]
                self.assertEqual([x, z + 1], item["interact_cell"])

    def test_washroom_upgrade_is_layout_only_and_refuses_changed_fixture(self):
        world, layouts = home_rooms.build_home(sample())
        world["active_room_id"] = "bathroom"
        world["character_pose"] = {"room_id": "bathroom", "grid": [3, 4], "yaw_deg": 90.0}
        world["rooms"]["bathroom"]["name"] = "卫生间"
        bath = layouts["bathroom"]
        bath["room_name"] = "卫生间"
        bath["items"].append({"id": "toilet", "type": "toilet", "name": "马桶", "grid": [3, 3],
                              "rotation": 0, "footprint": [1, 1], "interact_cell": [3, 4],
                              "interact_pose": "use_toilet", "interact_label": "如厕"})
        layouts["bathroom"] = json.loads(json.dumps(bath), parse_int=float)
        for room in layouts.values():
            for door in room["doorways"]:
                if door["room_id"] == "bathroom":
                    door["name"] = "卫生间"

        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "original", Path(tmp) / "new"
            home_rooms._publish(world, layouts, src)
            (src / "history.json").write_text("fixture")
            bath_path = src / world["rooms"]["bathroom"]["layout_file"]
            before = bath_path.read_bytes()
            self.assertFalse(room_sandbox.move_item_validated(
                "toilet", [1, 3], data_dir=src, room_id="bathroom", sync_room=False)["ok"])
            self.assertFalse(room_sandbox.remove_item_validated(
                "toilet", data_dir=src, room_id="bathroom", sync_room=False)["ok"])
            self.assertEqual(before, bath_path.read_bytes())
            original = {f: f.read_bytes() for f in src.rglob("*") if f.is_file()}
            updated = home_rooms.export_washroom(src, out)
            self.assertEqual(original, {f: f.read_bytes() for f in src.rglob("*") if f.is_file()})
            self.assertFalse((out / "history.json").exists())
            self.assertEqual(updated["character_pose"], world["character_pose"])
            self.assertEqual(updated["connections"], world["connections"])
            self.assertEqual(updated["rooms"]["bathroom"]["name"], "洗浴间")
            self.assertEqual(updated["world_version"], world["world_version"] + 1)
            for rid, meta in updated["rooms"].items():
                copied = world_graph.load_room_layout_by_meta(out, meta)
                if rid in ("kitchen", "workshop", "bathroom"):
                    self.assertEqual(copied["layout_version"], layouts[rid]["layout_version"] + 1)
                    self.assertEqual(meta["layout_version"], copied["layout_version"])
                    self.assertNotIn("卫生间", str(copied))
                    if rid == "bathroom":
                        self.assertIsInstance(copied["layout_version"], float)
                        self.assertEqual(copied["items"], bath["items"][:-1])
                        self.assertIn((3, 3), world_graph._walkable_set(copied))
                    else:
                        self.assertEqual(copied["items"], layouts[rid]["items"])
                else:
                    self.assertEqual(copied, layouts[rid])
            with self.assertRaises(FileExistsError):
                home_rooms.export_washroom(src, out)
            with self.assertRaises(ValueError):
                home_rooms.export_washroom(src, src / "child")
            bath["items"][-1]["source_sha256"] = "customized"
            world_graph.save_room_layout_by_meta(src, world["rooms"]["bathroom"], bath)
            other = Path(tmp) / "refused"
            with self.assertRaises(ValueError):
                home_rooms.export_washroom(src, other)
            self.assertFalse(other.exists())

    def test_each_room_has_one_inspectable_fitting(self):
        _, rooms = home_rooms.build_home(sample())
        expected = {
            "study": ("archive_cabinet", 2), "library": ("reading_sofa", 2),
            "studio": ("paint_bench", 2), "gallery": ("display_case", 2),
            "main_room": ("lounge_sofa", 3), "workshop": ("tool_wall", 2),
            "bedroom": ("wardrobe", 2), "kitchen": ("fridge", 1), "bathroom": ("linen_rack", 1),
        }
        for rid, layout in rooms.items():
            fittings = [it for it in layout["items"] if it["type"] in home_rooms.FITTINGS]
            kind, width = expected[rid]
            self.assertEqual([kind], [it["id"] for it in fittings])
            item = fittings[0]
            self.assertEqual(kind, item["type"])
            x, z = item["grid"]
            self.assertEqual([width, 1], item["footprint"])
            self.assertEqual(0, item["rotation"])
            self.assertFalse(item.get("walkable"))
            self.assertEqual([x, z + 1], item["interact_cell"])
            self.assertEqual("inspect_low", item["interact_pose"])
            self.assertEqual("查看" + item["name"], item["interact_label"])

    def test_floor_plan_has_nine_distinct_nonoverlapping_room_areas(self):
        world, rooms = home_rooms.build_home(sample())
        # Expected rectangles are measured from the plan's upper left corner.
        rectangles = {
            "study": (0, 1, 6, 5), "library": (6, 1, 7, 5), "studio": (13, 0, 7, 6),
            "gallery": (0, 6, 4, 7), "main_room": (4, 6, 10, 7), "workshop": (14, 6, 4, 6),
            "bedroom": (0, 13, 8, 6), "kitchen": (8, 13, 6, 6), "bathroom": (14, 12, 4, 5),
        }
        self.assertEqual(rectangles.keys(), rooms.keys())
        self.assertEqual(rectangles.keys(), world["rooms"].keys())
        areas, occupied = set(), set()
        for rid, layout in rooms.items():
            meta = world["rooms"][rid]
            left, top, width, depth = rectangles[rid]
            self.assertEqual([left - 4, 0, top - 6], meta["world_origin"])
            self.assertEqual([width, depth], meta["grid_size"])
            self.assertEqual(meta["grid_size"], layout["grid_size"])
            self.assertEqual(0, meta["floor"])
            cells = {world_cell(meta, (x, z)) for x in range(width) for z in range(depth)}
            self.assertFalse(occupied & cells, rid)
            occupied.update(cells)
            areas.add(len(cells))
            for item in layout["items"]:
                bounds, _ = room_sandbox._rotated_world_aabb_and_cells(
                    item["grid"], item["footprint"], item.get("rotation", 0), item.get("voxels"))
                x0, x1, z0, z1 = bounds
                self.assertTrue(-1e-6 <= x0 < x1 <= width + 1e-6, (rid, item["id"]))
                self.assertTrue(-1e-6 <= z0 < z1 <= depth + 1e-6, (rid, item["id"]))
        self.assertEqual(9, len(areas))

    def test_connected_doorways_touch_on_correct_sides_in_world_space(self):
        world, rooms = home_rooms.build_home(sample())
        directions = {"north": (0, -1), "east": (1, 0), "south": (0, 1), "west": (-1, 0)}
        rows = (("study", "library", "studio"), ("gallery", "main_room", "workshop"),
                ("bedroom", "kitchen", "bathroom"))
        expected = [frozenset(pair) for line in (*rows, *zip(*rows)) for pair in zip(line, line[1:])]
        self.assertCountEqual(expected, [frozenset((c["from_room"], c["to_room"])) for c in world["connections"]])
        self.assertEqual(12, len({c["connection_id"] for c in world["connections"]}))
        for conn in world["connections"]:
            self.assertEqual("door", conn["kind"])
            self.assertTrue(conn["bidirectional"])
            self.assertEqual(1, conn["width"])
            for a, b in (("from", "to"), ("to", "from")):
                start, end = conn[a + "_room"], conn[b + "_room"]
                cell = conn[a + "_cell"]
                local = [d for d in rooms[start]["doorways"] if d["room_id"] == end]
                self.assertEqual(1, len(local))
                door = local[0]
                self.assertEqual(cell, door["cell"])
                self.assertEqual(rooms[end]["room_name"], door["name"])
                x, z = world_cell(world["rooms"][start], cell)
                nx, nz = world_cell(world["rooms"][end], conn[b + "_cell"])
                self.assertEqual(1, abs(nx - x) + abs(nz - z))
                self.assertEqual(directions[door["side"]], (nx - x, nz - z))
                width, depth = rooms[start]["grid_size"]
                self.assertTrue(0 <= cell[0] < width and 0 <= cell[1] < depth)
                self.assertTrue({"west": cell[0] == 0, "east": cell[0] == width - 1,
                                 "north": cell[1] == 0, "south": cell[1] == depth - 1}[door["side"]])

    def test_every_door_and_every_interaction_is_reachable_both_ways(self):
        world, rooms = home_rooms.build_home(sample())
        self.assertEqual(24, sum(len(lay["doorways"]) for lay in rooms.values()))
        walkable = {rid: world_graph._walkable_set(layout) for rid, layout in rooms.items()}
        cross_room_routes = 0
        for start, layout in rooms.items():
            doors = room_sandbox.connection_cells(world, start)
            self.assertEqual(doors, {tuple(door["cell"]) for door in layout["doorways"]})
            self.assertEqual(len(doors), len(layout["doorways"]))
            for door in doors:
                self.assertTrue(world_graph._single_room_bfs(layout, tuple(center(layout)), door))
            for item in layout["items"]:
                if "interact_cell" not in item:
                    continue
                goal = tuple(item["interact_cell"])
                self.assertNotIn(goal, doors)
                for origin in doors:
                    self.assertTrue(world_graph._single_room_bfs(layout, origin, goal))
                    self.assertTrue(world_graph._single_room_bfs(layout, goal, origin))
            for end in rooms:
                path = world_graph.plan_cross_room_route(
                    None, start, center(layout), end, center(rooms[end]), world=world, layouts=rooms, verify_roundtrip=True)
                self.assertTrue(path["ok"], path)
                self.assertEqual(path["segments"][-1]["room_id"], end)
                self.assertEqual(center(layout), path["segments"][0]["cells"][0])
                self.assertEqual(center(rooms[end]), path["segments"][-1]["cells"][-1])
                cross_room_routes += start != end
                trail = []
                for seg in path["segments"]:
                    rid = seg["room_id"]
                    for cell in seg["cells"]:
                        self.assertIn(tuple(cell), walkable[rid])
                        trail.append(world_cell(world["rooms"][rid], cell))
                for (x, z), (nx, nz) in zip(trail, trail[1:]):
                    self.assertEqual(1, abs(nx - x) + abs(nz - z), (start, end))
        self.assertEqual(72, cross_room_routes)

    def test_disconnected_room_can_be_entered_from_another_side(self):
        world, rooms = home_rooms.build_home(sample())
        library = rooms["library"]
        south = next(door["cell"] for door in library["doorways"] if door["side"] == "south")
        # Keep the south and east doors connected while isolating the west door.
        self.assertGreater(south[0], 1)
        library["items"] = [{"type": "custom", "grid": [south[0] - 1, 0],
                             "footprint": [1, library["grid_size"][1]]}]
        start, end = center(rooms["study"]), center(rooms["studio"])
        path = world_graph.plan_cross_room_route(
            None, "study", start, "studio", end, world=world, layouts=rooms, verify_roundtrip=True)
        self.assertTrue(path["ok"], path)
        self.assertGreaterEqual(path["hops"], 4)
        # Enforce the second path via a different entrance to the first visited room.
        world["connections"] = [c for c in world["connections"]
                                if {c["from_room"], c["to_room"]} != {"workshop", "studio"}]
        path = world_graph.plan_cross_room_route(
            None, "study", start, "studio", end, world=world, layouts=rooms, verify_roundtrip=True)
        self.assertTrue(path["ok"], path)
        self.assertEqual(path["rooms_traversed"], ["study", "gallery", "main_room", "library", "studio"])

    def test_export_is_separate_and_can_be_loaded_and_extended(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "source.json"
            out = Path(tmp) / "data"
            src.write_text(json.dumps(sample()))
            before = src.read_bytes()
            home_rooms.export_home(src, out)
            self.assertEqual(src.read_bytes(), before)
            world = world_graph.load_world_index(out)
            self.assertEqual(len(world_graph.room_inventory(out)), 9)
            self.assertFalse((out / "studio_history.jsonl").exists())
            for rid, meta in world["rooms"].items():
                self.assertNotIn("expansion_sha256", meta)
                self.assertNotIn("generator_decision", meta)
                self.assertEqual(meta["origin_source"], "home_suite")
                saved = world_graph.load_room_layout_by_meta(out, meta)
                self.assertEqual(rid, saved["room_id"])
                self.assertEqual(meta["grid_size"], saved["grid_size"])
            with self.assertRaises(FileExistsError):
                home_rooms.export_home(src, out)
            with self.assertRaises(ValueError):
                home_rooms.export_home(out / "room_layout.json", Path(tmp) / "redo")
            for rid in ("kitchen", "bathroom", "studio", "study", "main_room"):
                moved = world_graph.move_character_room(out, rid)
                self.assertTrue(moved["ok"], moved)
                self.assertEqual(center(world["rooms"][rid]), moved["grid"])
                self.assertEqual(rid, world_graph.load_world_index(out)["active_room_id"])
            preview = world_graph.apply_world_expansion(
                out, dry_run=True, room_spec={"room_id": "loft", "floor": 1, "grid_size": [5, 5]},
                connection_spec={"kind": "stairs", "from_room": "gallery", "from_cell": center(world["rooms"]["gallery"]),
                                 "to_room": "loft", "to_cell": [1, 1]})
            self.assertTrue(preview["ok"], preview)

    def test_walking_is_exact_but_placements_still_reserve_clearance(self):
        world, rooms = home_rooms.build_home(sample())
        layout = rooms["main_room"]
        doors = room_sandbox.connection_cells(world, "main_room")
        cat = next(it for it in layout["items"] if it["id"] == "sunny_cat")
        lamp = next(it for it in layout["items"] if it["id"] == "lamp")
        self.assertEqual({(6, 3)}, room_sandbox._navigation_cells(cat, *layout["grid_size"]))
        self.assertEqual(9, len(room_sandbox._solid_cells_of_item(cat)))
        self.assertEqual(center(layout), cat["interact_cell"])
        self.assertIn(tuple(cat["interact_cell"]), world_graph._walkable_set(layout))

        def place(x, z):
            return room_sandbox.check_placement_collision([x, z], [1, 1], layout=layout, entrances=doors)

        self.assertTrue(place(1, 4)["ok"])
        self.assertFalse(place(1, 1)["ok"])  # Lounge sofa.
        self.assertIn((7, 3), world_graph._walkable_set(layout))
        self.assertFalse(place(7, 3)["ok"])  # In the rotated bounding box, walkable only.
        self.assertFalse(place(*cat["interact_cell"])["ok"])
        self.assertFalse(place(*lamp["interact_cell"])["ok"])
        for x, z in doors:
            self.assertFalse(place(x, z)["ok"])
        # A new wall must also not disconnect doors that it does not overlap.
        wall = room_sandbox.check_placement_collision(
            [4, 0], [1, layout["grid_size"][1]], layout=layout, entrances=doors)
        self.assertEqual(wall.get("conflict"), "blocked_connection")

    def test_moved_appliances_keep_front_contact_within_reach(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "source.json", Path(tmp) / "data"
            src.write_text(json.dumps(sample()))
            world = home_rooms.export_home(src, out)
            for name, (rid, grid, width, *_) in home_rooms.APPLIANCES.items():
                with self.subTest(item=name):
                    moved = room_sandbox.move_item_validated(
                        name, grid, rotation=180, data_dir=out, sync_room=False, room_id=rid)
                    self.assertTrue(moved["ok"], moved)
                    # The first station on the left becomes the rightmost after rotation.
                    expected = [grid[0] + width - 1, grid[1] - 1]
                    self.assertEqual(expected, moved["interact_cell"])
                    layout = world_graph.load_room_layout_by_meta(out, world["rooms"][rid])
                    saved = next(it for it in layout["items"] if it["id"] == name)
                    self.assertEqual(expected, saved["interact_cell"])
                    for door in room_sandbox.connection_cells(world, rid):
                        self.assertTrue(world_graph._single_room_bfs(layout, door, tuple(expected)))
            moved = room_sandbox.move_item_validated(
                "washbasin", [1, 4], rotation=90, data_dir=out, sync_room=False, room_id="bathroom")
            self.assertEqual([2, 4], moved["interact_cell"])

            # Facing a wall or the west door would leave no usable contact cell.
            kitchen = out / world["rooms"]["kitchen"]["layout_file"]
            before = kitchen.read_bytes()
            depth = world["rooms"]["kitchen"]["grid_size"][1]
            for grid in ([1, depth - 1], [0, 2]):
                result = room_sandbox.move_item_validated(
                    "stove", grid, rotation=0, data_dir=out, sync_room=False, room_id="kitchen")
                self.assertEqual("fixture_out_of_reach", result.get("conflict"), result)
                self.assertEqual(before, kitchen.read_bytes())

    def test_fixture_distance_is_measured_after_rotation(self):
        stove = {"id": "my_cooker", "type": "stove", "footprint": [2.0, 1.0]}
        layout = {"grid_size": [7.0, 7.0], "items": [stove]}
        # Quarter-turning a 2x1 around its centre leaves both adjacent
        # columns blocked by the engine, so the next free column is too far.
        for angle in (90, 270):
            result = room_sandbox.check_placement_collision(
                [3, 3], stove["footprint"], layout=layout, ignore_id=stove["id"], rotation=angle)
            self.assertEqual("fixture_out_of_reach", result.get("conflict"))
        # At 45 degrees the front cell is inside the enclosing rectangle
        # but clear of the rotated mesh in the walkable grid.
        result = room_sandbox.check_placement_collision(
            [3, 3], stove["footprint"], layout=layout, ignore_id=stove["id"], rotation=45)
        self.assertEqual([4, 4], result["interact_cell"])
        stove.update(grid=[3.0, 3.0], rotation=45.0)
        self.assertIn((4, 4), world_graph._walkable_set(layout))

    def test_door_and_stair_landings_are_never_interaction_candidates(self):
        _, rooms = home_rooms.build_home(sample())
        layout = rooms["kitchen"]
        west = next(door["cell"] for door in layout["doorways"] if door["side"] == "west")
        stairs = (0, west[1] + 2)
        result = room_sandbox.check_placement_collision(
            [0, west[1] + 1], [1, 1], layout=layout, entrances={stairs})
        self.assertTrue(result["ok"], result)
        self.assertNotIn(result["interact_cell"], [west, list(stairs)])
        # A solid object is not possible at the door itself either.
        result = room_sandbox.check_placement_collision(west, [1, 1], layout=layout)
        self.assertEqual("blocked_connection", result.get("conflict"))

    def test_prior_world_rollback_rejected_and_unrelated_room_preserved(self):
        def extend(base, start):
            origin = center(world_graph.load_world_index(base)["rooms"][start])
            preview = world_graph.apply_world_expansion(
                base, dry_run=True, room_spec={"room_id": "loft", "floor": 1, "grid_size": [6, 6]},
                connection_spec={"kind": "stairs", "from_room": start, "from_cell": origin,
                                 "to_room": "loft", "to_cell": [1, 1]})
            self.assertTrue(preview["ok"], preview)
            deployed = world_graph.apply_world_expansion(base, expansion_sha256=preview["expansion_sha256"])
            self.assertTrue(deployed["ok"], deployed)
            return deployed["rollback_snapshot_id"]

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "data"
            source = Path(tmp) / "single.json"
            source.write_text(json.dumps(sample()))
            world = home_rooms.export_home(source, base)
            old = Path(tmp) / "legacy"
            old.mkdir()
            (old / "room_layout.json").write_text('{"grid_size":[10,10],"items":[]}')
            stale_id = extend(old, "main_room")
            snapshot = Path("world_snapshots") / (stale_id + ".json")
            (base / snapshot).parent.mkdir()
            (base / snapshot).write_bytes((old / snapshot).read_bytes())
            before = (base / "world_index.json").read_bytes()
            self.assertFalse(world_graph.rollback_world_snapshot(base, stale_id)["ok"])
            self.assertEqual(before, (base / "world_index.json").read_bytes())
            current_id = extend(base, "gallery")
            landing = center(world["rooms"]["bathroom"])
            self.assertTrue(world_graph.move_character_room(base, "bathroom", landing)["ok"])
            rollback = world_graph.rollback_world_snapshot(base, current_id)
            self.assertTrue(rollback["ok"], rollback)
            self.assertEqual(rollback["removed_room_ids"], ["loft"])
            restored = world_graph.load_world_index(base)
            self.assertEqual(restored["active_room_id"], "bathroom")
            self.assertEqual(restored["character_pose"]["grid"], landing)
            self.assertEqual(world["rooms"], restored["rooms"])
            self.assertEqual(world["connections"], restored["connections"])

    def test_rejects_lossy_conversions_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "source.json"
            out = Path(tmp) / "data"
            for item in [
                {"id": "stove", "type": "custom", "grid": [1, 1]},
                {"id": "wardrobe", "type": "custom", "grid": [1, 1]},
                {"id": "lamp", "type": "custom", "grid": [1, 1]},
                {"id": "wide", "type": "custom", "grid": [1, 1], "footprint": [11, 1]},
                {"id": "deep", "type": "custom", "grid": [1, 1], "footprint": [1, 8]},
                {"id": "blocked", "type": "custom", "grid": [1, 1], "footprint": [10, 7]},
                {"id": "old", "type": "toilet", "grid": [1, 1]},
                {"id": "external", "type": "world_module", "grid": [1, 1]},
                {"id": "bad", "type": "custom", "grid": [1.1, 1]},
            ]:
                layout = sample()
                layout["items"].append(item)
                src.write_text(json.dumps(layout))
                with self.assertRaises(ValueError):
                    home_rooms.export_home(src, out)
                self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
