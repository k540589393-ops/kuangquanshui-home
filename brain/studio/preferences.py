"""Private self-description. Receipts can establish practice, never a feeling."""
from __future__ import annotations

from collections import Counter
import datetime as dt
import re

import home_life
from . import need_experiences as evidence

PROMPT = """
initiative.personal 仅供你自己参考，不必回应或转述。practice 是近期核实的绘画、编程、手作记录或厨房已有等级，不代表喜欢、熟练或必须继续。entries 是自己的原话，recent 初记、familiar 跨日重提、fading 久未提起、resting 只留索引。没有自动加分、目标或公开展示。
自愿时可在原决定顶层附 initiative={"op":"reflect","kind":"interest|taste|habit|skill|object","text":"自己的感受，60字以内"}。skill 另带 about=practice 中的键，object 另带 about=fixture:家具uid、pocket:随身物品id 或 item:实物id，只用本轮 facilities 中确有的物品。只在想改变时用 {"op":"reflect","id":"…","text":"新的看法"}。可用 {"op":"reaffirm|review|retire","id":"…"} 重提、只回看一次或删除。可改变、淡忘，物品不在现场时不要猜它的位置。
"""
KINDS = ("interest", "taste", "habit", "object", "skill")
SKILLS = ("drawing", "coding", "woodwork", "cooking")
LIMIT = 12
IDENT = re.compile(r"[\w.-]{1,80}")
REF = re.compile(r"(?:fixture|pocket|item):[\w.-]{1,80}")
FLAGS = ("demo", "is_demo", "test", "is_test", "replay", "synthetic", "is_synthetic", "degraded")


def valid(entries, text, days):
    if not isinstance(entries, dict) or len(entries)>LIMIT:
        return False
    for key, entry in entries.items():
        if not isinstance(entry, dict) or not re.fullmatch(r"p[0-9]+",key):
            return False
        kind = entry.get("kind")
        if (kind not in KINDS or not text(entry.get("text")) or not entry.get("days")
                or not days(entry["days"]) or set(entry) != {"kind","text","days","about"}):
            return False
        about = entry["about"]
        if not isinstance(about, str):
            return False
        if kind == "object":
            if not REF.fullmatch(about):
                return False
        elif kind == "skill":
            if about not in SKILLS:
                return False
        elif about:
            return False
    return True


def _objects(payload):
    facilities = payload.get("facilities", {})
    keys = ["fixture:"+v["uid"] for v in facilities.get("fixtures",[])
            if isinstance(v,dict) and isinstance(v.get("uid"),str)
            and IDENT.fullmatch(v["uid"]) and v.get("room_id")!="bathroom"]
    for group, source in [("market","item:"),("keepsakes","pocket:")]:
        keys.extend(source+k for k,v in facilities.get(group,{}).get("items",{}).items()
                    if isinstance(v,dict) and IDENT.fullmatch(k))
    return {k for k,n in Counter(keys).items() if n==1}


def _proof(row, isolated):
    out=row.get("outcome")
    if (not isinstance(out,dict) or row.get("isolated") is not isolated
            or row.get("trigger_source")!="scheduled_heartbeat"
            or row.get("decided_by")!="kuangquanshui_llm" or row.get("degraded") is not False
            or row.get("ok") is not True or out.get("ok") is not True
            or row.get("action")!=out.get("action")
            or row.get("execution_status")!=out.get("execution_status")
            or home_life.private_activity(row) or home_life.private_activity(out)):
        return None
    for part in (row,out,out.get("canvas_receipt",{}),out.get("room_receipt",{})):
        if (not isinstance(part,dict) or any(part.get(k) for k in FLAGS)
                or part.get("isolated",isolated) is not isolated):
            return None
    if evidence._painting(row):
        return "drawing"
    if (row["action"]=="code_workspace" and row["execution_status"]=="executed_passed"
            and out.get("tested") is True and out.get("test_passed") is True):
        return "coding"
    if (row["action"]=="workshop" and row["execution_status"]=="workshop_make"
            and out.get("operation_id")==row["decision_id"] and out.get("design_id")
            and type(out.get("voxel_count")) is int and out["voxel_count"]>0
            and isinstance(out.get("footprint"),list) and len(out["footprint"])==2
            and all(type(x) is int and x>0 for x in out["footprint"])):
        return "woodwork"
    return None


def _practice(history, payload, isolated):
    # Reuse the bounded history already in memory. No extra archive reads.
    now = dt.datetime.fromisoformat(payload["now"])
    result = {}
    rows = evidence._unique((r for r in history if isinstance(r,dict)), "decision_id")
    for row in rows.values():
        try:
            at = dt.datetime.fromisoformat(row["timestamp"])
            if not 0 <= (now-at).total_seconds() < 30*86400:
                continue
            domain = _proof(row,isolated)
        except (KeyError,ValueError,TypeError,AttributeError,OverflowError):
            continue
        if domain:
            item=result.setdefault(domain,{"count":0,"last":""})
            item["count"]+=1
            item["last"]=max(item["last"],at.date().isoformat())
    kitchen=payload.get("kitchen",{})
    level=kitchen.get("level")
    if kitchen.get("available") is True and type(level) is int and level>0:
        result["cooking"]={"level":level}
    return result


def offer(ticket,payload,history):
    if not ticket or payload.get("owner_presence",{}).get("mode")=="dnd":
        return None
    state,_,_,today=ticket
    objects=_objects(payload)
    practice=_practice(history,payload,state["isolated"])
    entries=[]
    shown=set()
    for key,entry in state.get("preferences",{}).items():
        gap=(dt.date.fromisoformat(today)-dt.date.fromisoformat(entry["days"][-1])).days
        row={"id":key,"kind":entry["kind"],"phase":"resting"}
        entries.append(row)
        if gap<0 or (gap>30 and state.get("review")!=key):
            continue
        shown.add(key)
        row.update(text=entry["text"],last=entry["days"][-1],days=len(entry["days"]))
        row["phase"]="fading" if gap>7 else ("familiar" if len(entry["days"])>1 else "recent")
        if entry["about"]:
            row["about"]=entry["about"]
        if entry["kind"]=="object":
            row["present"]=entry["about"] in objects
    payload["initiative"]["personal"]={"entries":entries,"practice":practice}
    return {"objects":objects,"skills":set(practice),"shown":shown}


def apply(state,change,offer,day,text):
    if offer is None:
        return
    state.pop("review",None)
    if not isinstance(change,dict):
        return
    key=change.get("id")
    op=change.get("op")
    entries=state.get("preferences",{})
    if "id" in change:
        if not isinstance(key,str) or key not in entries:
            return
        row=entries[key]
        if op=="reflect" and set(change)=={"op","id","text"} and text(change["text"]):
            if key not in offer["shown"] or row["text"]==change["text"]:
                return
            row.update(text=change["text"],days=[day])
        elif set(change)=={"op","id"}:
            if op=="retire":
                del entries[key]
            elif op=="review" and key not in offer["shown"]:
                state["review"]=key
            elif op=="reaffirm" and key in offer["shown"]:
                if row["kind"]=="object" and row["about"] not in offer["objects"]:
                    return
                row["days"]=sorted(set(row["days"]+[day]))[-12:]
        return
    if (op!="reflect" or set(change)-{"op","kind","about","text"} or len(entries)>=LIMIT
            or not text(change.get("text")) or change.get("kind") not in KINDS):
        return
    kind=change["kind"]
    about=change.get("about","")
    if not isinstance(about,str):
        return
    if kind=="object":
        if about not in offer["objects"]:
            return
    elif kind=="skill":
        if about not in offer["skills"]:
            return
    elif about:
        return
    for prior in entries.values():
        if prior["kind"]==kind and prior["about"]==about and (about or prior["text"]==change["text"]):
            return
    key="p"+str(state["rev"]+1)
    if key not in entries:
        state.setdefault("preferences",{})[key]=dict(text=change["text"],kind=kind,about=about,days=[day])
