"""Offline Godot with synthetic furniture and private local choices only."""
import tempfile
import json
import time
from pathlib import Path
from facility_home import setup
from check_room_roundtrip import server


PROBE = """
    var a=main.character
    var obj=main.objects
    for f in obj.fixtures().values():
        if f.role!="lamp": continue
        main.desktop_mode.set_mode(0)
        main._desktop_action(4)
        var browser=main.workshop_panel.browser
        browser.open(f.uid)
        assert(browser._f.lit and browser._results.text=="台灯亮着" and not browser._switch.visible)
        assert(browser.GLYPH.lamp=="lamp" and browser.Icons.ART.has("lamp"))
        await process_frame
        await process_frame
        main.workshop_panel.dismiss()
        root.size=Vector2i(1440,900)
        main._focus_zone(2+main.HouseView.ROOMS.find("studio"))
        main._sync_desktop_toolbar()
        obj.sync_wall(0)
        var b=main.fixture_bubble
        var prior=JSON.stringify(obj._state)
        var count=0
        for cfg in main._house.neighbors.layouts.studio.items:
            if cfg.type!="custom":continue
            assert(b.tap("studio",cfg) and b.visible,cfg.id)
            assert(b.actions[0][0]=="fit" and not b.detail.contains("PRIVATE"))
            var n=b.fitting
            assert(is_instance_valid(n),b.detail)
            var initial=b.original_level
            b.born=Time.get_ticks_msec()-600
            b.sync(main)
            assert(is_equal_approx(n.get_meta("level"),1.-initial))
            b.close()
            assert(is_equal_approx(n.get_meta("level"),initial))
            count+=1
        assert(count==3 and JSON.stringify(obj._state)==prior)
        FileAccess.open("res://preview_ok",FileAccess.WRITE).store_string("3")
    process_frame.connect(func():
        if a.facility_op.is_empty() or not a.facility_contact: return
        var op=a.facility_op
        var tag=preload("res://scripts/ui/bubble_content.gd").activity(a,main.autonomy,"custom")
        if tag.is_empty(): return
        assert(tag[1]==obj.label(op) and not str(tag).contains("PRIVATE"))
        if op in obj.Controls.LABELS:
            var n=a.fitting
            assert(is_instance_valid(n))
            var level=1. if op in ["switch_on","open_door","open_drawer"] else 0.
            assert(is_equal_approx(n.get_meta("level"),level))
            if op.begins_with("switch"):
                assert(tag[0]=="lamp")
                assert(n.get_node("Beacon").visible==(level>0))
                assert((n.get_node("Glow").light_energy>1.)==(level>0))
            if op.ends_with("door"): assert(absf(n.get_node("Joint").rotation.y+1.15*level)<.001)
            if op.ends_with("drawer"): assert(absf(n.get_node("Joint").position.z-.035-.21*level)<.001)
        var out=FileAccess.open("res://seen_"+op,FileAccess.WRITE)
        out.store_string(tag[1])
        out.close()
    )
"""


def check(root):
    data, env, room, v, choose, completed, http = setup(root, PROBE, "open_drawer")
    from studio import workshop
    import funnel_report

    def refresh():
        assert choose(action="keep_current")["ok"]

    def work(op, **args):
        r = choose(action="workshop", op=op, **args)
        assert r["ok"], (op, r["outcome"])
        return r["outcome"]

    def apply(rid, edits):
        token = work("preview", room_id=rid, edits=edits)["plan_id"]
        result = work("apply", plan_id=token)
        assert result["verified"] and result["layout_verified"]
        refresh()
        return result

    def place(rid, **options):
        layout = workshop.target(data, rid)[0]
        for cell in workshop.survey(layout)["free"]:
            edit = dict(options, grid=cell)
            try:
                sample = workshop.build(data, layout, dict(edits=[edit]))
                workshop.check_cells(sample, http("GET","/state")["character_grid"] if rid=="workshop" else None)
            except ValueError:
                continue
            return apply(rid, [edit])["placements"][0]
        raise AssertionError("no cell")

    def use(p, op, fail=False, mode="", **fields):
        f = next(s for s in v["fixtures"] if s["uid"] == p["piece_id"])
        r = choose(action="daily_activity", room_id=f["room_id"], item_id=f["item_id"],
                   facility=dict(uid=f["uid"], op=op, **fields), thought="PRIVATE",
                   **({"interaction_mode": mode} if mode else {}))
        assert not r.get("thought")
        if fail:
            assert not r["ok"], op
            return
        assert r["ok"], (op,r["outcome"])
        assert r["outcome"]["fixture_visible"] and r["outcome"]["facility_checked"]
        print("accepted", op,flush=True)
        completed(r,"inspect_low")
        assert (root / ("seen_" + op)).exists()
        event = http("GET","/state")["last_completed"]
        assert event["facility_op"] == op and event["contact"] is True
        assert event["piece_id"] == f["uid"] and event["install_id"] == p["install_id"]
        if op != "craft":
            assert event["effect_verified"], event
        refresh()

    with server(root, env, room):
        completed(choose(action="daily_activity", room_id="workshop", item_id="tool_wall",
                         interaction_mode="inspect_low"),"inspect_low")
        for did, options in [("oak",dict(purpose="cabinet",front="drawer")),
                             ("teal",dict(purpose="cabinet",front="door")),
                             ("lamp",dict(purpose="lamp"))]:
            code = ("box(1,0,1,8,6,8,'#A86F4B')\nbox(0,7,0,9,7,9,'#FFE198')" if did!="lamp"
                    else "box(2,0,2,7,1,7,'#174F68')\nbox(4,2,4,5,6,5,'#976042')\nbox(2,7,2,7,9,7,'#F9D575')")
            work("make", design_id=did, name=did, code=code, **options)
        time.sleep(1.05)  # History timestamps have one-second resolution.
        oak = place("studio", item_id="oak", design_id="oak", rotation=90)
        teal = place("studio", item_id="teal", design_id="teal")
        lamp = place("studio", item_id="lamp", design_id="lamp")
        use(oak,"open_door",True,mode="inspect_low")
        use(oak,"open_drawer",True,mode="read")
        use(oak,"craft",True,mode="inspect_low",name="PRIVATE",kind="书签")
        use(oak,"open_drawer",mode="inspect_low")
        use(oak,"open_drawer",True)
        use(oak,"craft",name="PRIVATE",kind="书签")
        oid = next(k for k,val in v["objects"].items() if val["at"]=="hand")
        use(oak,"put",object_id=oid,slot=2)
        assert v["objects"][oid]["at"] == oak["piece_id"]
        use(oak,"close_drawer")
        use(oak,"take",True,object_id=oid)
        use(teal,"open_door")
        use(lamp,"switch_on")
        use(lamp,"switch_on",True)
        assert "SCRIPT ERROR" not in (root/"run.log").read_text()

    with server(root, env, room):
        refresh()
        by_id = {f["item_id"]: f for f in v["fixtures"]}
        assert (root/"preview_ok").read_text()=="3"
        assert by_id["lamp"]["lit"] and by_id["teal"]["opened"] and not by_id["oak"]["opened"]
        use(lamp,"switch_off")
        use(teal,"close_door")
        apply("studio",[dict(item_id="oak",pack=True)])
        completed(choose(action="daily_activity", room_id="workshop",item_id="tool_wall",
                         interaction_mode="inspect_low"),"inspect_low")
        moved = place("library",item_id="returned",piece_id=oak["piece_id"],rotation=180)
        assert moved["install_id"] != oak["install_id"] and moved["piece_id"] == oak["piece_id"]
        time.sleep(1.05)
        use(moved,"open_drawer")
        use(moved,"take",object_id=oid)
        assert v["objects"][oid]["at"] == "hand"
        assert "SCRIPT ERROR" not in (root/"run.log").read_text()
        rep=funnel_report.generate_funnel_report(data,root/"workspace")
        assert not any(m["passed"] for m in rep["round55_natural_milestones"].values())
        assert not rep["furniture_usage"]
        # Independently check real receipt fields on the synthetic chain. No journal is rewritten.
        proof = funnel_report.FurnitureEvidence()
        installs, times, matches = {}, {}, []
        events = dict(funnel_report._activities(data))
        for h in funnel_report._read_jsonl(data / "studio_history.jsonl"):
            did = h["decision_id"]
            times[did] = h["timestamp"]
            assert h["isolated"] and "PRIVATE" not in h.get("thought", "")
            if h["action"] == "workshop":
                proof.workshop(h, installs, True)
            elif h["outcome"].get("facility_op") and h["outcome"]["facility_op"] != "craft":
                e = events[did]
                sha, deploy = installs[e["room_id"], e["object_id"]]
                assert sha == e["source_sha256"]
                verdict = proof.classify(h, e, deploy, times[deploy])
                assert verdict == "functional", (verdict, h["outcome"]["facility_op"])
                matches.append(e["facility_op"])
        assert matches == ["open_drawer","put","close_drawer","open_door","switch_on",
                           "switch_off","close_door","open_drawer","take"]
        print("CONTROLS_OK", flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
