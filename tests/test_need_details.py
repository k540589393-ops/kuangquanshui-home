import unittest
from studio import kitchen, need_body


class Meals(unittest.TestCase):
    def test_snapshot(self):
        world = {"rooms":[dict(room_id="studio", reachable=True, items=[
            dict(id="t", type="dining_table", reachable=True),
            dict(id="f", type="fridge", reachable=True)])]}
        v = dict(available=True, plates=[], stored=[dict(id="cold")])
        def ops():
            return [o["cooking"] for o in kitchen.meal_options(v, world)]
        self.assertEqual(ops(), [dict(op="sit"), dict(op="simple"), dict(op="serve", id="cold")])
        v.update(plates=[dict(id="own"), dict(id="gift")], dining=dict(offer=dict(id="gift")))
        self.assertEqual(ops()[-1], dict(op="eat", id="own"))
        self.assertEqual(len(ops()), 3)
        choices = kitchen.meal_options(v, world)
        plan = dict(choices[-1], cooking=dict(op="eat", plate_id="own", halves=1))
        self.assertEqual(kitchen.resolve_meal(plan, choices)["cooking"], dict(op="eat", id="own", halves=1))
        for spec in [dict(op="eat"), dict(op="eat", dish="cold"), dict(op="eat", plate_id="gift"),
                     dict(op="eat", id="gift", dish="own")]:
            bad = dict(plan, cooking=spec)
            self.assertEqual(kitchen.resolve_meal(bad, choices), bad)
        world["rooms"][0]["reachable"] = False
        self.assertEqual(ops(), [])

    def test_capped_effect(self):
        st = dict(values=dict(satiety=93), policy=dict(mode="living"))
        need_body.credit(st, "satiety", 40, "eat", "2026-12-24T08:35:00")
        self.assertEqual(st["recent"]["eat"]["gain"], 7)


class Body(unittest.TestCase):
    def test_clock(self):
        import datetime as dt
        from studio import needs, need_details
        s = needs._blank(True)
        s.update(enabled=list(s["rates"]), values=dict.fromkeys(s["rates"], 60), policy={"mode":"living"})
        t = dt.datetime(2026,12,24,8)
        clock = dict(session="s", online_s=0, rest_s=0, room_visit=0, moving_s=0, focus_s=0, bed_s=0)
        live = dict(home_live=True, autonomy_paused=False, need_clock=clock)
        def step(seconds, **changes):
            clock.update(changes, online_s=seconds)
            need_body.advance(s, live, t+dt.timedelta(seconds=seconds), s["enabled"] + ["water"], "active")
        step(0)
        step(600, moving_s=200, focus_s=300)
        self.assertLess(s["values"]["energy"], 59)
        self.assertLess(s["details"]["satiety"]["water"], 85)
        before=s["values"].copy()
        step(1200, rest_s=600, bed_s=600)
        self.assertAlmostEqual(s["values"]["energy"]-before["energy"], 14/6)
        self.assertEqual(s["values"]["cleanliness"], before["cleanliness"])
        self.assertEqual(need_details.present(s,t+dt.timedelta(seconds=1200),live)["energy"]["bed_minutes"],10)
        step(7200, moving_s=3000)
        self.assertEqual(s["values"]["satiety"], before["satiety"])
        needs._select(s, ["energy"], t.isoformat())
        self.assertEqual(list(s["details"]), ["energy"])

    def test_room(self):
        from studio.need_details import environment
        home=dict(outside=dict(season="冬", weather="雨"), fixtures=[
            dict(room_id="here",role="sill"), dict(room_id="other", lit=True)])
        def observe():
            return environment(dict(facilities=home),dict(active_room_id="here", current_pose="read"),"2026-12-24T22:10:00")
        before=observe()
        self.assertEqual((before["light"],before["sound"]),("昏暗","雨声"))
        home.update(textiles=dict(blanket=dict(at="身上")))
        home["fixtures"][1]["room_id"]="here"
        self.assertGreater(observe()["comfort"], before["comfort"])


class Feelings(unittest.TestCase):
    def test_only_her_description(self):
        from studio import need_interests as own, needs
        from datetime import datetime, timedelta
        now = datetime(2026,12,24,9,0,0)
        s=needs._blank(True)
        s.update(enabled=["fun","company"],policy=dict(mode="living",allowed=["fun","company"]))
        t=dict(when=now.isoformat(), view=dict(mode="living",tracking=s["enabled"]))
        for _ in range(4):
            own.remember(s,dict(kind="scenery",timestamp=t["when"]),["fun"])
        x=own.describe(s,now)
        self.assertEqual(x,dict(fun=dict(last="scenery",repeated=4,count=4,variety=1,recent_kinds=["scenery"])))
        own.update(s,dict(feel=dict(boredom=0, solitude=72, security=True, belonging=110)),t)
        y=own.describe(s, now)
        self.assertEqual(y["fun"]["self"],{"boredom":0})
        self.assertEqual(y["company"]["self"],{"solitude":72})
        self.assertNotIn("self",s["experience"]["company"])
        own.update(s,dict(feel=dict(solitude=None)),t)
        self.assertNotIn("company",own.describe(s,now))
        self.assertFalse(own.describe(s, now+timedelta(hours=25)))

    def test_no_assignment(self):
        from studio import need_interests as own
        s=dict(enabled=["fun"],policy=dict(mode="living"))
        t=dict(view=dict(mode="living",tracking=["fun"]))
        view=dict(active=[dict(id="n1")], personal=dict(entries=[],practice={"coding":{"count":1}}))
        own.offer(t,dict(initiative=view))
        own.update(s,dict(pursuit="other"),t)
        self.assertNotIn("pursuit",s["details"]["fun"])
        own.update(s,dict(pursuit="n1"),t)
        self.assertEqual(s["details"]["fun"]["pursuit"],"n1")
        view["active"]=[]
        own.offer(t,dict(initiative=view))
        own.update(s,{},t)
        self.assertNotIn("pursuit",s["details"]["fun"])
        self.assertEqual(view["active"],[])
