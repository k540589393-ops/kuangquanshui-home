"""Read only local, verified, allowlisted summaries from synthetic logs."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE = """extends SceneTree
func _initialize():
    call_deferred("check")
func check():
    var side = preload("res://life_sidebar.gd").new()
    root.add_child(side)
    var r = side.history
    var n={"author":"resident","until":8,"status":"pending","note":"SECRET"}
    var k={"dining":{"invite":n},"market":{"outgoing":{"state":"draft","note":"SECRET"}}}
    var l={"invite":n.duplicate()}
    assert(side._waiting(k,l,2)==["同桌","客厅"])
    k.market.outgoing.state="delivered"
    assert(side._waiting(k,l,2)==["同桌","客厅","礼物"])
    n.author="guest"
    assert(side._waiting(k,l,2)==["客厅","礼物"])
    assert(side._waiting(k,l,8)==["礼物"])
    side._letters=["她的请求","她的分享","同桌","客厅","礼物"]
    assert(side._letter_rect(4).end.x<=300 and side._letter_rect(0).size.x>=45)
    side._letters=[]
    var expiry = "2026-12-22T11:03:00"
    var now = "2026-12-22T11:01:00"
    var feed = {"schema_version":5,"privacy_veil":false,"decision_id":"a","mind_decision_id":"a",
        "updated_at":"2026-12-22T11:00:00","mind_expires_at":expiry,"thought":"SECRET",
        "mind_card":{"decision_id":"a","expires_at":expiry,"intent":"我想看看木纹","next_plan":"画个小样","private":"SECRET"}}
    var shared = side._public_lines(feed,now,"")
    assert(shared.size()==2 and shared[1].text=="画个小样" and not str(shared).contains("SECRET"))
    assert(side._public_lines(feed,expiry,"").is_empty() and side._public_lines(feed,now,now).is_empty())
    for key in ["decision_id","privacy_veil","mind_expires_at","mind_card","schema_version"]:
        var invalid = feed.duplicate(true)
        invalid.erase(key)
        assert(side._public_lines(invalid,now,"").is_empty())
    feed.privacy_veil=true
    assert(side._public_lines(feed,now,"").is_empty())
    feed.privacy_veil=false
    feed.decision_id="b"
    assert(side._public_lines(feed,now,"").is_empty())
    side._set_shared(shared)
    side._set_shared([])
    assert(side._shared.is_empty())
    var cups={"ended":"2026-12-22T00:00:00","actual":"wash_hands","item":"washbasin","topic":"SECRET",
        "source":"autonomous_studio","status":"completed","contact":true,"reached_target":true,"room_id":"bathroom"}
    assert(r._event(cups,false).is_empty())
    for op in ["swap_cups","rinse_tip","fresh_rinse"]:
        cups.facility_op=op
        var event=r._event(cups,false)
        assert(event.place=="画具" and not str(event).contains("bathroom") and not str(event).contains("SECRET"))
    cups.contact=false
    assert(r._event(cups,false).is_empty())
    cups.contact=true
    cups.item="shower"
    assert(r._event(cups,false).is_empty())
    assert(r.refresh() and not r.refresh())
    assert(r.rows.size()==3,str(r.rows))
    assert(r.rows[0].text=="看小橘猫" and r.rows[0].count==2)
    assert(r.rows[1].text=="画了 8 笔" and r.rows[2].text=="喝了茶")
    assert(not str(r.rows).contains("SECRET"))
    var rest = {"timestamp":"2026-12-21T14:00:00","ok":true,"action":"rest","execution_status":"no_op_respected",
                "decided_by":"kuangquanshui_llm","trigger_source":"scheduled_heartbeat","outcome":{}}
    assert(r._event(rest,true).is_empty())
    rest.outcome.voluntary_sleep = {"duration_minutes":40,"wake_note":"SECRET"}
    var row = r._event(rest,true)
    assert(row.text=="选择休息" and not str(row).contains("SECRET"))
    var art={"ended":"2026-12-21T14:00:00","source":"autonomous_studio","status":"completed",
            "room_id":"gallery","actual":"paint_inspect","facility_op":"reply_art","contact":true,
            "reached_target":true,"response":"SECRET"}
    assert(r._event(art,false).text=="回复观展留言" and not str(r._event(art,false)).contains("SECRET"))
    art.facility_op="recipe_cover"
    art.room_id="kitchen"
    art.actual="read"
    assert(r._event(art,false).text=="装饰食谱卡")
    art.status="partial"
    assert(r._event(art,false).is_empty())
    var cabinet={"ended":"2026-12-21T14:00:00","source":"autonomous_studio","status":"completed",
            "room_id":"studio","actual":"inspect_low","item":"custom","contact":true,
            "reached_target":true,"name":"SECRET","object_id":"SECRET"}
    assert(r._event(cabinet,false).text=="查看自制家具")
    cabinet.facility_op="open_drawer"
    assert(r._event(cabinet,false).is_empty())
    cabinet.effect_verified=true
    assert(r._event(cabinet,false).text=="拉开抽屉" and not str(r._event(cabinet,false)).contains("SECRET"))
    var use=rest.duplicate(true)
    use.action="code_workspace"
    use.execution_status="tool_reused"
    use.work_id="PRIVATE"
    use.outcome={"source_sha256":"v","run":{"reused_tools":[]}}
    assert(r._event(use,true).is_empty())
    use.outcome.run.reused_tools=[{"id":"PRIVATE","invoked":true,"loaded_from_tools":true,"verified":true,"actual_sha256":"v"}]
    assert(r._event(use,true).text=="复用了自制工具" and not str(r._event(use,true)).contains("PRIVATE"))
    use.execution_status="tool_call_failed"
    use.ok=false
    assert(r._event(use,true).text=="工具检查未通过")
    side._last_rect=Rect2(24,24,80,40)
    var image = Image.create(240,240,false,Image.FORMAT_RGB8)
    root.size=Vector2i(240,240)
    image.fill(Color.RED)
    side.mask_preview(image)
    assert(image.get_pixel(50,42)!=Color.RED and image.get_pixel(5,5)==Color.RED)
    side._count=2
    side._turn(1)
    assert(side._page==1)
    side._turn(-1)
    assert(side._page==0)
    var f = FileAccess.open("res://data/studio_history.jsonl",FileAccess.WRITE)
    f.store_line("invalid")
    f.close()
    assert(r.refresh() and r.rows.size()==2)
    side.show()
    side._count=1
    side._page=1
    side._folded=true
    var event={"ended":"2026-12-21T17:31:00","actual":"read","room_id":"main_room",
        "source":"autonomous_studio","status":"completed","reached_target":true}
    var log="res://data/.home_life/2026-12-22.jsonl"
    f=FileAccess.open(log,FileAccess.WRITE)
    f.store_line("水".repeat(100000))
    f.store_line(JSON.stringify(event))
    f.close()
    side._process(2.)
    assert(r.rows.size()==2)
    side._folded=false
    side._process(2.)
    assert(side._page==2 and r.rows[2].text=="喝了茶")
    event.ended="2026-12-21T17:32:00"
    f=FileAccess.open(log,FileAccess.WRITE)
    f.store_line("水".repeat(100000))
    f.store_line(JSON.stringify(event))
    f.close()
    side._process(2.)
    assert(side._page==2 and r.rows[0].stamp==event.ended)
    DirAccess.remove_absolute(ProjectSettings.globalize_path(log))
    side._process(2.)
    assert(side._page==1 and r.rows.size()==2)
    print("HISTORY_OK")
    quit()
"""


class SidebarTest(unittest.TestCase):
    def test_local_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            data = p/"data"
            local = data/".home_life"
            local.mkdir(parents=True)
            (p/"project.godot").write_text("config_version=5\n")
            (p/"probe.gd").write_text(PROBE)
            for name in ("history_reader.gd","life_sidebar.gd"):
                (p/name).write_bytes((ROOT/"scripts/ui"/name).read_bytes())
            base = dict(ended="2026-12-21T16:55:00", actual="watch_cat", topic="SECRET",
                        room_id="main_room", source="autonomous_studio", status="completed", reached_target=True)
            events = [base, dict(base,ended="2026-12-21T16:51:00"),
                      dict(base,actual="tea_sip",ended="2026-12-21T15:10:00"),
                      dict(base,actual="SECRET"),dict(base,room_id="bathroom"),dict(base,is_test=True),
                      dict(base,status="partial"),dict(base,reached_target=False),dict(base,source="local_idle_fallback")]
            (local/"2026-12-21.jsonl").write_text("\n".join(map(json.dumps,events)))
            paint = dict(timestamp="2026-12-21T15:30:00",action="paint_canvas",ok=True,thought="SECRET",
                         execution_status="canvas_saved",decided_by="kuangquanshui_llm",
                         trigger_source="scheduled_heartbeat",outcome=dict(canvas_receipt=dict(ok=True,executed_strokes=8)))
            work = [paint,dict(paint,isolated=True),dict(paint,ok=False),dict(paint,degraded=True),
                    dict(paint,trigger_source="manual"),dict(paint,action="daily_activity",execution_status="accepted")]
            (data/"studio_history.jsonl").write_text("\n".join(map(json.dumps,work)))
            result = subprocess.run(["godot","--headless","--script","probe.gd","--quit-after","10"],
                    cwd=tmp,env={"HOME":tmp,"PATH":os.environ["PATH"]},capture_output=True,text=True,timeout=20)
            self.assertNotIn("ERROR:",result.stderr)
            self.assertIn("HISTORY_OK",result.stdout)
