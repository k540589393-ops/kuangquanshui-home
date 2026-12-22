"""Synthetic workshop and life receipts only. No running home or model required."""
import unittest
import test_round70_receipts as receipts
from studio import workshop

event = receipts.event


class Furniture(unittest.TestCase):
    check = receipts.Receipts.check

    def setUp(self):
        self.make = event(1, "workshop", "workshop_make", design_id="oak",
                          design_version="v", source_sha256="a"*64)
        self.part = dict(design_id="oak", design_version="v", source_sha256="a"*16,
                         piece_id="p1", install_id="first", item_id="oak1", purpose="cabinet")
        self.place = self.deploy(2)
        self.use, self.done = self.receipt(6)
        self.rows = [self.make, self.place, self.use]

    def deploy(self, n, status="workshop_apply", **override):
        return event(n, "workshop", status, verified=True, layout_verified=True, room_id="studio",
                     placements=[dict(self.part, **override)])

    def receipt(self, n, op="put", token="first", pose="inspect_low"):
        target = dict(room_id="studio", piece_id="p1", install_id=token, facility_op=op)
        use = event(n, "daily_activity", "accepted", item_id="oak1", interaction_mode=pose,
                    fixture_visible=True, facility_checked=True, **target)
        done = dict(event_id="e"+str(n), decision_id=str(n), object_id="oak1", source="autonomous_studio",
                    status="completed", reached_target=True, source_sha256="a"*16, actual=pose,
                    contact=True, effect_verified=True, facility_uid="p1", started=use["timestamp"],
                    ended="2026-12-20T12:00:30", **target)
        return use, done

    def test_display_other_choice_missing_completion_and_approach(self):
        self.assertEqual(self.check([self.make, self.deploy(2, purpose="decor"), self.use], [self.done]), [])
        self.assertEqual(self.check(self.rows[:2] + [event(5,"keep_current")]), [])
        self.assertEqual(self.check(self.rows), [])
        self.assertEqual(self.rep["furniture_usage"]["unconfirmed_completion"], 1)
        for patch in (dict(status="accepted"), dict(status="interrupted"), dict(actual="idle"),
                      dict(reached_target=False), dict(contact=False), dict(contact=None),
                      dict(contact="unknown"), dict(contact=1), dict(effect_verified=False),
                      dict(facility_uid="other"), dict(ended=None), dict(started=7), dict(actual="work"),
                      dict(source="visitor"), dict(room_id="main_room"), dict(source_sha256="a"*15),
                      dict(install_id="second"), dict(piece_id="p2"), dict(isolated=True)):
            with self.subTest(patch=patch):
                self.assertEqual(self.check(self.rows, [dict(self.done, **patch)]), [])
        self.done.pop("contact")
        self.assertEqual(self.check(self.rows, [self.done]), [])
        self.assertEqual(self.rep["furniture_usage"]["unknown_contact"], 1)

    def test_visible_executable_and_inspection(self):
        for f in ("fixture_visible", "facility_checked"):
            changed = dict(self.use, outcome=dict(self.use["outcome"], **{f:False}))
            self.assertEqual(self.check(self.rows[:2]+[changed], [self.done]), [])
        look, seen = self.receipt(4, None)
        self.assertEqual(self.check(self.rows[:2]+[look], [seen]), [])
        self.assertEqual(self.rep["furniture_usage"]["inspection"], 1)
        self.assertEqual(self.check(self.rows[:2]+[look,self.use], [seen,self.done]), [3])
        for op in ("craft","switch_on","sit"):
            use, done = self.receipt(6, op)
            self.assertEqual(self.check(self.rows[:2]+[use], [done]), [])

    def test_single_credit_many_effects_and_restart(self):
        later, end = self.receipt(8, "take")
        restart = event(5, "keep_current", "no_op_respected")
        self.assertEqual(self.check([self.make,self.place,restart,self.use,self.use,later],
                                    [self.done,self.done,end]), [3])
        usage = self.rep["furniture_usage"]
        self.assertEqual((usage["functional"], usage["op_take"], usage["op_put"]), (2,1,1))
        self.assertEqual(list(self.rep["round55_natural_milestones"].values())[2]["natural_decision_ids"],["6"])
        for e in (dict(self.done, source_sha256="z"), dict(self.done, decision_id="8"),
                  dict(self.done, event_id="extra")):
            self.assertEqual(self.check(self.rows, [self.done,e]), [])
        self.assertEqual(self.check(self.rows,[self.done,dict(self.done,isolated=True,contact=False)]),[3])

    def test_mixed_sources_version_and_order(self):
        for i in range(3):
            for change in (dict(isolated=True),dict(trigger_source="manual"),dict(trigger_source="focus_continuation"),
                           dict(ok=False),dict(degraded=True)):
                rows = self.rows.copy()
                rows[i] = dict(rows[i], **change)
                self.assertEqual(self.check(rows, [self.done]), [])
        for place in (self.deploy(2, design_version="stale"),self.deploy(2, source_sha256="x"),self.deploy(8)):
            self.assertEqual(self.check([self.make,place,self.use],[self.done]),[])
        self.place["outcome"]["layout_verified"] = False
        self.assertEqual(self.check(self.rows,[self.done]),[])

    def test_pack_undo_move_reinstall(self):
        pack = event(3, "workshop", "workshop_apply", room_id="studio", verified=True,
                     layout_verified=True, removed_items=["oak1"])
        rows = self.rows[:2]+[pack]
        self.assertEqual(self.check(rows+[self.use],[self.done]),[])
        self.assertEqual(self.check(rows+[self.deploy(4,"workshop_undo"),self.use],[self.done]),[3])
        rows.append(self.deploy(5,install_id="second"))
        self.assertEqual(self.check(rows+[self.use],[self.done]),[])
        use, done = self.receipt(9,token="second")
        self.assertEqual(self.check(rows+[use],[done]),[3])

    def test_controls_and_seating(self):
        for role, op in (("display","show"), ("seat","sit"), ("seat","seat_read"), ("cabinet","open_door"),
                         ("lamp","switch_on"), ("lamp","switch_off"), ("cabinet","fetch_bowl")):
            use, done = self.receipt(7,op,pose="read" if op=="seat_read" else "inspect_low")
            self.assertEqual(self.check([self.make,self.deploy(2,purpose=role),use],[done]),[3])

    def test_mount_and_spec(self):
        for purpose in ("lamp","seat","display","decor"):
            with self.assertRaises(ValueError):
                workshop.spec(dict(purpose=purpose,front="door"))
        cfg = dict(footprint=[1,1],grid=[1,1],interact_cell=[1,2],rotation=0,voxels=[[5,5,9]])
        self.assertEqual(workshop.control_mount(cfg),[.55,.55,1.,0,1])
        with self.assertRaises(ValueError):
            workshop.control_mount(dict(cfg,voxels=[[4,15,1]]))


if __name__ == "__main__":
    unittest.main()
