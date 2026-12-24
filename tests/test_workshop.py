"""Synthetic floor plans only. No running household, scheduler or model."""

import json
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "brain"))
import home_rooms
import room_sandbox
from studio import workshop as w


class WorkshopTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        seed = Path(tmp.name).resolve() / "seed.json"
        seed.write_text(json.dumps(home_rooms.example_layout()))
        self.data = seed.parent / "data"
        home_rooms.export_home(seed, self.data)
        self.code = "box(0,0,0,8,2,8,'#207767')"
        w.make(self.data, dict(design_id="seat", code=self.code), "now")
        self.room = w.target(self.data, "studio")[0]

    def place(self, room, *edits):
        candidate = w.build(self.data, room, dict(edits=list(edits)))
        w.check_cells(candidate)
        return candidate

    def add(self, cell, iid="one"):
        return dict(item_id=iid, design_id="seat", grid=cell)

    def test_cat_surface_and_retrofit(self):
        room = w.target(self.data,"main_room")[0]
        w.make(self.data, dict(design_id="soft", purpose="cat_bed",code=self.code), "now")
        doc = w.design(self.data,"soft")
        self.assertIn([4,3],w.survey(room,doc)["fits"]["origins"])
        before = self.place(room, dict(design_id="soft",item_id="honey",grid=[4,3]))
        placed = next(i for i in before["items"] if i["id"]=="honey")
        self.assertEqual(placed["purpose"],"cat_bed")
        self.assertTrue(placed["piece_id"])
        with self.assertRaisesRegex(ValueError,"cat_spot_height"):
            self.place(room, dict(design_id="seat",item_id="short",grid=[4,3],purpose="cat_perch"))
        for code, reason in [
            ("box(0,0,0,3,1,3,'#112233')", "flat_surface"),
            (self.code+"\nbox(0,3,0,0,7,0,'#112233')", "spot_height"),
            (self.code+"\nbox(8,0,8,11,2,8,'#112233')", "one_cell"),
        ]:
            with self.assertRaisesRegex(ValueError,reason):
                w.make(self.data, dict(design_id="bad",purpose="cat_bed",code=code),"now")
        self.assertFalse((w.root(self.data)/"bad.json").exists())

    def test_cat_requires_an_accessible_takeoff_cell(self):
        # Three walls and a reserved door cell leave no feline approach.
        items = [dict(id="sunny_cat",type="sunny_cat",grid=[0,2]),
                 dict(id="nest",type="custom",purpose="cat_bed",grid=[2,2])]
        layout=dict(items=items,doorways=[dict(cell=[2,3])])
        for x,z in ((2,1),(3,2),(1,2)):
            items.append(dict(id=f"block{x}{z}",type="custom",grid=[x,z],walkable=True))
        with self.assertRaisesRegex(ValueError,"cat_path_blocked"):
            w.check_cat_routes(layout,5,5)
        items.pop()
        w.check_cat_routes(layout,5,5)
        items[1]["interact_cell"]=[1,2]
        with self.assertRaisesRegex(ValueError,"cat_path_blocked"):
            w.check_cat_routes(layout,5,5)

    def test_restored_bench_checks_physical_contact(self):
        layout = w.target(self.data, "workshop")[0]
        bench = next(i for i in layout["items"] if i["type"] == "tool_wall")
        live = dict(
            current_pose="idle",
            active_room_id="workshop",
            character_grid=bench["interact_cell"],
            active_decision=dict(restore_status="expired_or_empty", status="idle", locked=False),
        )
        self.assertTrue(w.bench(layout, live))
        for fields in [
            dict(character_grid=[-1, -1]),
            dict(current_item_id="other"),
            dict(active_room_id="studio"),
            dict(active_decision={}),
            dict(current_pose="walk"),
        ]:
            self.assertFalse(w.bench(layout, dict(live, **fields)))

    def test_nine_rooms(self):
        for rid in home_rooms.PLAN:
            with self.subTest(rid=rid):
                old, _, path = w.target(self.data, rid)
                for cell in w.survey(old)["free"]:
                    try:
                        layout = self.place(old, self.add(cell))
                    except ValueError:
                        continue
                    self.assertEqual(old, json.loads(path.read_bytes()))
                    self.assertEqual(layout["items"][-1]["grid"], cell)
                    with self.assertRaises(ValueError):
                        w.check_cells(layout, cell)
                    break
                else:
                    self.fail("No working placement")

    def test_survey_validates_full_size(self):
        w.make(self.data, dict(design_id="wide", code=self.code, footprint=[2, 2]), "now")
        view = w.survey(self.room, w.design(self.data, "wide"))
        self.assertTrue(view["fits"]["origins"])
        for x, z in view["fits"]["origins"]:
            self.assertLess(x + 1, view["grid_size"][0])
            self.assertLess(z + 1, view["grid_size"][1])
            self.place(self.room, dict(item_id="wide", design_id="wide", grid=[x, z]))

    def test_pack_identity_and_limits(self):
        room = self.place(
            self.room,
            dict(self.add([0, 0]), purpose="cabinet", shared=True),
            dict(self.add([0, 1], "two"), purpose="cabinet"),
        )
        first, second = room["items"][-2:]
        uid = first["piece_id"]
        self.assertNotEqual(uid, second["piece_id"])
        after = self.place(room, dict(item_id="one", pack=True))
        self.assertEqual(w.design_only(room, after), [])
        w.preserve(self.data, room, after)
        edit = dict(item_id="returned", piece_id=uid, grid=[0, 0])
        with self.assertRaisesRegex(ValueError, "duplicate_piece"):
            self.place(after, edit, dict(edit, item_id="again"))
        restored = self.place(after, edit)
        self.assertEqual(restored["items"][-1]["piece_id"], uid)
        w.target(self.data, "studio")[2].write_text(json.dumps(restored))
        self.assertNotIn(uid, w.packed(self.data))
        for bad in (
            dict(purpose="seat", shared=True),
            dict(purpose="display", slots=9),
            dict(purpose="desk"),
        ):
            with self.assertRaises(ValueError):
                w.spec(bad)

    def test_swap_and_pack(self):
        room = self.place(self.room, self.add([0, 0]), self.add([0, 1], "two"))
        swapped = self.place(
            room, dict(item_id="one", grid=[0, 1], rotation=90), dict(item_id="two", grid=[0, 0])
        )
        self.assertEqual(swapped["items"][-1]["grid"], [0, 0])
        packed = self.place(swapped, dict(item_id="one", pack=True))
        self.assertEqual(len(packed["items"]), len(room["items"]) - 1)
        self.assertEqual(w.design_only(room, swapped), [])
        self.assertEqual(w.design_only(swapped, packed), [dict(item_id="one", design_id="seat")])
        self.assertEqual(w.design(self.data, "seat")["code"], self.code)
        with self.assertRaises(ValueError):
            self.place(room, dict(item_id=room["items"][0]["id"], pack=True))

    def test_rejected_changes(self):
        room = self.room
        fixtures = room["items"]
        fixtures[0]["owner_locked"] = True
        old = deepcopy(room)
        for change in (
            self.add(room["doorways"][0]["cell"]),
            self.add(fixtures[0]["grid"]),
            self.add(fixtures[0]["interact_cell"]),
            self.add([100, 0]),
            self.add([True, 1]),
            self.add([0, 0], "../invalid"),
            dict(item_id=fixtures[0]["id"], grid=[0, 0]),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.place(room, change)
        with self.assertRaises(ValueError):
            self.place(room, self.add([0, 0]), self.add([0, 0], "two"))
        self.assertEqual(old, room)
        room["locked"] = True
        with self.assertRaises(ValueError):
            w.build(self.data, room, dict(room_name="other"))

    def test_model_limits_and_immutable_source(self):
        code = "box(0,0,0,19,7,9,'#66aa88')"
        with self.assertRaises(ValueError):
            room_sandbox.compile_scene_code(code)
        stats = w.make(self.data, dict(design_id="case", code=code), "later")
        self.assertEqual(stats["voxel_count"], 1600)
        for plan in (
            dict(code=code, design_id="seat"),
            dict(code=code, design_id="bad", footprint=[1, 1]),
            dict(code="import os", design_id="bad"),
            dict(code=code, design_id="../seat"),
            dict(code="box(0,0,0,19,20,19,'#ffffff')", design_id="bad"),
        ):
            with self.assertRaises(ValueError):
                w.make(self.data, plan, "later")
        self.assertEqual(w.design(self.data, "seat")["code"], self.code)
        path = w.root(self.data) / "seat.json"
        path.write_text(path.read_text().replace("207767", "aaaaaa"))
        with self.assertRaises(ValueError):
            self.place(self.room, self.add([0, 0]))
