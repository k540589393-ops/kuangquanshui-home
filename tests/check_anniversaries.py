"""Check proof extraction on fixtures, then simulate a private turn with a mock calendar."""
import datetime as dt
import hashlib
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from facility_home import setup
from check_room_roundtrip import server
from studio import anniversaries as dates


def proof(base):
    today = dt.date.today()
    origin = today.replace(year=today.year-4)
    stamp = f"{origin}T10:00:00"
    now = f"{today}T15:00:00"
    rows, events = [], []

    def add(key, action, status, **extra):
        out = dict(ok=True, action=action, execution_status=status, **extra)
        rows.append(dict(timestamp=stamp, decision_id=key, isolated=False, degraded=False,
                         decided_by="kuangquanshui_llm", trigger_source="scheduled_heartbeat",
                         ok=True, action=action, execution_status=status, outcome=out))

    def write(path, doc):
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(json.dumps(doc))

    def lines(path, records):
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text("".join(json.dumps(r)+"\n" for r in records))

    events.extend(dict(item="storage_box", room_id=room, event_id=room, landed=cell, status="completed",
                       source="local_idle_fallback", reached_target=True, ended=f"{origin}T09:00:{sec}")
                  for room, cell, sec in (("main_room",[8,7],"10"), ("workshop",[2,3],"25")))
    lines(base/".desktop_health.jsonl", [dict(at=f"{origin}T09:00:15",event="started")])
    write(base/"world_index.json",dict(home_suite=1,rooms={str(i):{} for i in range(9)}))
    add("design","workshop","workshop_make",operation_id="design",design_id="a",footprint=[1,1],voxel_count=16)
    add("art","paint_canvas","canvas_saved",mode="completed",artwork_id="a",
        canvas_receipt=dict(artwork_id="a",ok=True,status="completed",stroke_count=3))
    rows[-1]["work_id"]="a"
    write(base/"works/canvases/a.json", dict(artwork_id="a",strokes=[1,2,3],pixels=[[1]],
          changed_topic=dict(kind="card",request_id="req",token="a"*64)))
    for key, item, pose, op in (("chef","stove","cook",None),("box","storage_box","inspect_low","gift_send")):
        add(key,"daily_activity","accepted",item_id=item,room_id="here",interaction_mode=pose,facility_op=op,
            room_receipt=dict(ok=True,decision_id=key,item_id=item,active_room_id="here",target_interact_cell=[1,2]))
        events.append(dict(ended=stamp,decision_id=key,event_id="evt_"+key,status="completed",
                           source="autonomous_studio",item=item,object_id=item,room_id="here",
                           actual=pose,requested=pose,target=[1,2],landed=[1,2],reached_target=True,
                           contact=True,facility_op=op,trial_id="t1"))
    state=dict(trials=[dict(trial_id="t0",quality="失败"),dict(trial_id="t1",quality="成功")],
               used={hashlib.sha256(b"chef").hexdigest():True})
    write(base/".kitchen/state.json",state)
    lines(base/".home_life"/f"{origin}.jsonl",events)
    path=base/"studio_history.jsonl"
    lines(path,rows+rows)
    available=dates.due(base,False,now)
    assert len(available)==5 and not dates.due(base,True,now)
    assert not dates.due(base,False,f"{today+dt.timedelta(days=1)}T11:00:00")
    assert set(available).isdisjoint(dates.due(base,False,stamp))
    for flag in ("test","demo","synthetic","degraded","isolated","replay"):
        lines(path,[dict(r,**{flag:True}) for r in rows])
        assert len(dates.due(base,False,now))==1
    lines(path,rows+[dict(rows[0],ok=False)])
    assert not dates.due(base,False,now)
    lines(path,rows)
    state["trials"][0]["quality"]="成功"
    write(base/".kitchen/state.json",state)
    assert len(dates.due(base,False,now))==4
    return available


def check(root, calendar):
    data,env,room,visible,choose,completed,http=setup(root,"","gift_send")
    mark,letter,gift=list(calendar)[:3]
    def refresh():
        visible.clear()
        assert choose(action="keep_current")["ok"]
        return visible["market"]

    def use(role,op,pose="inspect_low",fail=False,**args):
        f=next(x for x in visible["fixtures"] if x["role"]==role and
               (role!="cabinet" or x["uid"]=="fixture_storage_box"))
        r=choose(action="daily_activity",room_id=f["room_id"],item_id=f["item_id"],
                 facility=dict(op=op,uid=f["uid"],market_rev=visible["market"]["rev"],**args))
        if fail:
            assert not r["ok"]
            return
        completed(r,pose)
        return refresh()

    with patch.object(dates,"due",return_value=calendar),server(root,env,room):
        refresh()
        assert len(visible["anniversaries"])==5
        use("gallery","celebrate_day",token="wrong",fail=True)
        use("gallery","celebrate_day","read",token=mark)
        use("journal","day_letter",token=mark,note="PRIVATE",fail=True)
        use("journal","day_letter","diary_write",token=letter,note="PRIVATE")
        m=use("cabinet","shop_buy",kind="木料",slot=2)
        m=use("cabinet","gift_wrap",wrap="薄荷",object_id=next(iter(m["items"])))
        send=dict(token=m["outgoing"]["id"],share=True)
        use("cabinet","gift_send",occasion=letter,fail=True,**send)
        use("cabinet","gift_send",occasion=gift,**send)
        assert len(visible["anniversaries"])==2
        assert "PRIVATE" not in json.dumps(http("GET","/state"))
        for path in data.rglob("*.jsonl"):
            assert b"PRIVATE" not in path.read_bytes()
    with patch.object(dates,"due",return_value=calendar),server(root,env,room):
        refresh()
        assert len(visible["anniversaries"])==2
        use("gallery","celebrate_day",token=gift,fail=True)
        print("ANNIV_OK")


with tempfile.TemporaryDirectory() as tmp:
    folder=Path(tmp)
    check(folder,proof(folder/"examples"))
