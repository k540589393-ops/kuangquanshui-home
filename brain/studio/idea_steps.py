"""Optional work surfaces and verified, non-verbal samples for a normal studio turn."""
from __future__ import annotations

from collections import Counter
from datetime import datetime

import home_life
from .daily_context import ident
from .need_experiences import _unique

PROMPT = """
initiative.trials 供你自己选择，愿望不是指令。refs 仅按原愿望列出的物件匹配，visit 只到现场，不代表创作；try 是另一次可选的实际操作，fields 要自己填写。想动手时可以只试一笔、写一个短程序或做一个草模，想继续可用已有 focus_mode，也可暂停、改变或忽略，不用为此再去观察。没有成果回执不能声称已完成。
samples 只记录自己最近完成过的动作，ago_min 为距今分钟，no_change 只指该次没有观察到变化，不是连续测量。仅 code_workspace 明确附 read_observations=true 时，本次程序才可从环境变量 KQS_OBSERVATIONS 读取这组 JSON 样本，不含对话、原始记录或位置。无需保存、分享或执行。
"""
TOOLS = {
    "computer": ("computer_observe", "code_workspace", ["path","content","run_argv"]),
    "easel": ("paint_inspect", "paint_canvas", ["mode","artwork_id","operations"]),
    "tool_wall": ("inspect_low", "workshop", ["design_id","name","purpose","code"]),
}
# Only literal public action enums may leave the planner. No object IDs or free text.
OBSERVABLE = {
    "sunny_cat": ("watch_cat","cat_play","pet_cat","cat_feed"),
    "window": ("window_gaze","watch_bird"),
    "giant_fish_tank": ("window_gaze",),
    "bookshelf": ("read",),
    "easel": ("paint_inspect",),
    "lounge_sofa": ("tea_sip","lounge_sit"),
}


def _samples(payload, history, isolated):
    facts = payload.get("recent_room_facts", {})
    recent = [r for r in facts.get("recent_local_experiences", []) if isinstance(r,dict)]
    rows = _unique((r for r in history if isinstance(r,dict)), "decision_id")
    now = datetime.fromisoformat(payload["now"])
    results = []
    used = set()
    for eid, event in _unique(recent,"event_id").items():
        if event.get("same_as") == "last_execution_fact":
            event = facts.get("last_execution_fact",{})
            if event.get("event_id") != eid:
                continue
        did = event.get("decision_id")
        if not ident(did) or did in used:
            continue
        row = rows.get(did,{})
        out = row.get("outcome") or {}
        receipt = out.get("room_receipt") or {}
        if any(not isinstance(r,dict) or home_life.private_activity(r) or
               r.get("visibility") in ("private","local") or r.get("record_eligible") is False
               or r.get("isolated",isolated) is not isolated or any(r.get(k) for k in
               ("test","is_test","demo","is_demo","synthetic","is_synthetic","replay","degraded",
                "private_period","deleted","retracted","readback_conflict"))
               for r in (event,row,out,receipt)):
            continue
        op = event.get("actual")
        target = event.get("target")
        kind = event.get("item")
        if not (row.get("isolated") is isolated and row.get("trigger_source")=="scheduled_heartbeat"
                and row.get("decided_by")=="kuangquanshui_llm" and row.get("degraded") is False
                and event.get("source")=="autonomous_studio"
                and row.get("action")==out.get("action")=="daily_activity"
                and row.get("ok") is True and out.get("ok") is True and receipt.get("ok") is True
                and row.get("execution_status")==out.get("execution_status")=="accepted"
                and out.get("room_id")==receipt.get("active_room_id") and ident(out.get("room_id"))
                and out["room_id"]!="bathroom" and kind==out.get("item_type")
                and ident(event.get("object_id")) and event["object_id"]==out.get("item_id")==receipt.get("item_id")
                and did==receipt.get("decision_id") and op in OBSERVABLE.get(kind,())
                and op==event.get("requested")==out.get("interaction_mode")
                and event.get("status")=="completed" and event.get("outcome")=="reached"
                and event.get("reached_target", True) is True
                and event.get("room_id", out["room_id"]) == out["room_id"]
                and isinstance(target,list) and len(target)==2 and all(type(x) is int for x in target)
                and target==event.get("landed")==receipt.get("target_interact_cell")):
            continue
        try:
            elapsed = (now-datetime.fromisoformat(event["ended"])).total_seconds()
        except (TypeError,ValueError,KeyError):
            continue
        if 0 <= elapsed <= 86400:
            used.add(did)
            sample = dict(action=op,ago_min=int(elapsed//60))
            if event.get("effect")=="no_change":
                sample["effect"]="no_change"
            results.append(sample)
    return results[-6:]


def prepare(ticket,payload,history,live):
    if (not ticket or live.get("walking") or live.get("activity_in_progress")
            or live.get("pending_owner_interaction") or live.get("autonomy_paused") is not False
            or live.get("silent_mode",{}).get("active") or live.get("active_room_id")=="bathroom"
            or home_life.private_activity(live) or payload.get("observation",{}).get("closed")
            or payload.get("owner_presence",{}).get("mode")=="dnd"):
        return None
    state,_,_,_=ticket
    view=payload["initiative"]
    world=payload.get("world_overview",{})
    if world.get("navigation_error") or world.get("active_room_id")!=live.get("active_room_id"):
        return None
    excluded=set(state.get("dismissed",[]))
    excluded.update(n.get("source") for n in state["notes"].values() if n["paused"])
    interests={}
    for w in payload.get("wishes",[]):
        if not isinstance(w,dict) or w.get("status")!="active" or not ident(w.get("id")):
            continue
        ref="wish:"+w["id"]
        if ref not in excluded and isinstance(w.get("target_items"),list):
            interests[ref]={i for i in w["target_items"] if ident(i)}
    if not interests and not view.get("active"):
        return None
    stations=[]
    for room in world.get("rooms",[]):
        rid=room.get("room_id")
        if not ident(rid) or rid=="bathroom" or room.get("reachable") is not True:
            continue
        counts=Counter(it.get("id") for it in room.get("items",[]))
        for it in room.get("items",[]):
            kind,uid=it.get("type"),it.get("id")
            if (kind not in TOOLS or it.get("reachable") is not True or not ident(uid)
                    or counts[uid]!=1):
                continue
            mode,action,fields=TOOLS[kind]
            if mode not in it.get("interaction_modes",[]):
                continue
            refs=[ref for ref,targets in interests.items() if uid in targets or kind in targets]
            if not refs and not view.get("active"):
                continue
            visit=dict(action="daily_activity",room_id=rid,item_id=uid,interaction_mode=mode)
            trial = {"action":action,"fields":list(fields)}
            if kind=="tool_wall":
                trial.update(op="make",at_bench=bool(view.get("home",{}).get("at_bench") and
                                                     rid==live["active_room_id"]))
            stations.append({"refs":refs[:6],"visit":visit,"try":trial})
    if not stations:
        return None
    samples=_samples(payload,history,state["isolated"])
    view["trials"]={"stations":stations[:8],"samples":samples}
    return [dict(s) for s in samples]
