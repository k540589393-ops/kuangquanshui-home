"""Read-only context for a normal decision. No travel, retries, or room writes."""
from __future__ import annotations

import datetime as dt
import re

import home_life
import world_graph
from . import need_body, workshop

PROMPT = """
initiative.home 是当前可达物件的局部索引。installed 是已摆放的自制物，benches 是工具台。
使用物件时 room_id 与 item_id 取同一条，异地也要明确选房间。只想看可用 inspect_low，实际使用按 facilities 的 role 和 uid 选操作。packed 是收起的家具，preview 只是假设布局，不能当作已安装使用。
at_bench 表示当前站位，制作必须在工具台。试摆后愿意实施才用 action=workshop、op=apply 和当前 plan_id，另做一次相同试摆不会安装。
last_block 是近期一次受阻的原因和现有位置，不会自动重试。daily 是现场余量、锅和需求变化，可自行取舍，无需回应或照办。不要把这些私有信息写入公开内容。
"""

_KEY = re.compile(r"[\w.-]{1,80}")


def ident(value):
    return isinstance(value, str) and bool(_KEY.fullmatch(value))


def _block(history, now, isolated):
    for row in reversed(history[-24:]):
        if (not isinstance(row, dict) or row.get("isolated", False) is not isolated
                or row.get("trigger_source") not in ("scheduled_heartbeat", "focus_continuation")
                or row.get("decided_by") != "kuangquanshui_llm" or row.get("degraded")
                or row.get("test") or row.get("is_test")):
            continue
        if row.get("action") in ("keep_current", "rest", "do_nothing"):
            continue
        out = row.get("outcome") or {}
        if (row.get("ok") is not False or home_life.private_activity(row)
                or not isinstance(out, dict) or home_life.private_activity(out)
                or out.get("room_id") == "bathroom"):
            return
        stamp = dt.datetime.fromisoformat(row["timestamp"])
        if not dt.timedelta(0) <= now - stamp <= dt.timedelta(hours=1):
            return
        if (row.get("action") == "daily_activity" and row.get("execution_status") == "rejected_invalid_item"
                and ident(out.get("item_id"))):
            return {"reason":"check_room_and_item", "item_id":out["item_id"]}
        if row.get("action") == "workshop" and row.get("execution_status") == "workshop_rejected":
            reason = out.get("error", "")
            if reason in ("visit_workbench","visit_workbench_or_target","nothing_changed",
                          "preview_outdated","plan_changed","design_changed"):
                return {"reason":reason}
            if isinstance(reason, str) and reason.startswith("Placement blocked by existing items/interact cells"):
                return {"reason":"occupied_or_interaction_cell"}
        return


def home(payload, live, history, isolated):
    world = payload["world_overview"]
    here = world.get("active_room_id")
    layout = live.get("room_layout", {})
    if not here or world.get("navigation_error") or here != live.get("active_room_id"):
        return {}
    at = (layout.get("room_id") == here and not live.get("walking")
          and not live.get("activity_in_progress") and workshop.bench(layout, live))
    info = {"at_bench":bool(at), "installed":[], "benches":[]}
    block = _block(history, dt.datetime.fromisoformat(payload["now"]), isolated)
    functions = {}
    for fixture in payload.get("facilities", {}).get("fixtures", []):
        if (not isinstance(fixture, dict) or not ident(fixture.get("uid"))
                or fixture.get("role") not in ("cabinet","display","seat","lamp","table")):
            continue
        pair = (fixture.get("room_id"), fixture.get("item_id"))
        # Never choose between conflicting descriptors for a single placement.
        functions[pair] = None if pair in functions else fixture
    for room in world.get("rooms", []):
        rid = room.get("room_id")
        if not ident(rid) or rid == "bathroom" or room.get("reachable") is not True:
            continue
        for it in room.get("items", []):
            uid = it.get("id")
            if (it.get("reachable") is not True or not ident(uid)
                    or home_life.private_activity(dict(item_id=uid, item_type=it.get("type")))):
                continue
            dest = {"room_id":rid, "item_id":uid}
            fixture = functions.get((rid,uid))
            if it.get("type") == "custom" and fixture:
                dest.update(role=fixture["role"], uid=fixture["uid"])
            if it.get("type") in ("custom","tool_wall"):
                key = "installed" if it["type"]=="custom" else "benches"
                if len(info[key]) < 16:
                    info[key].append(dest)
                else:
                    info["partial"] = True
            if block and uid == block.get("item_id") and len(block.get("matches", [])) < 12:
                block.setdefault("matches", []).append(dest)
    if block:
        info["last_block"] = block
    shop = payload.get("workshop", {})
    info["packed"] = [x["piece_id"] for x in shop.get("packed", []) if ident(x.get("piece_id"))][:12]
    preview = shop.get("preview") or {}
    rid = preview.get("room_id")
    if ident(rid) and rid != "bathroom" and ident(preview.get("plan_id")):
        info["preview"] = dict(room_id=rid, plan_id=preview["plan_id"], at_target=here==rid,
                               item_ids=[x["item_id"] for x in preview.get("edits", [])
                                         if ident(x.get("item_id"))][:12])
    return info


def daily(payload, seen, previous):
    """Retain only the aggregate state, never names, recipes, letters or times of absence."""
    snapshot = {}
    kitchen = payload.get("kitchen", {})
    if kitchen.get("available") is True and not kitchen.get("pending_readback"):
        for key in ("plates","stored"):
            dishes = kitchen.get(key)
            if isinstance(dishes, list) and all(isinstance(d,dict) and type(d.get("halves")) in (int,float)
                                                and d["halves"] in (1,2) for d in dishes):
                snapshot[key+"_halves"] = int(sum(d["halves"] for d in dishes))
        pot = kitchen.get("pot")
        if pot == {}:
            snapshot["pot"] = "empty"
        elif isinstance(pot,dict) and pot.get("stage") in ("烹饪中","已关火"):
            snapshot["pot"] = pot["stage"]
    needs = payload.get("life_needs", {})
    for key, value in needs.get("levels", {}).items():
        if key in ("satiety","energy","cleanliness") and type(value) in (float,int) and 0 <= value <= 100:
            snapshot[key] = need_body.band(value)
    prior = previous.get("daily", {})
    seen["daily"] = snapshot
    return {"now":snapshot, "changed":[k for k in snapshot if k in prior and prior[k]!=snapshot[k]]}


def enrich(ticket, payload, live, history, isolated):
    if not ticket:
        return False
    prior, seen = ticket[:2]
    view = payload["initiative"]
    try:
        places = home(payload, live, history, isolated)
        view["daily"] = daily(payload, seen, prior["seen"])
        view["home"] = places
    except (ValueError, TypeError, KeyError, AttributeError, IndexError, OverflowError):
        # A broken observation must not veto the underlying decision.
        return False
    return True



SURFACE_PROMPT = """
surface_view 只是此刻能走到的台面和空位，steps 从当前格算到操作位，nearby_free 是两步内的空位数。没有空位并不代表需要改变。可按自己意愿使用、移动或设计家具，也可保持现状。code_workspace 显式附 read_surfaces=true 才可从 KQS_SURFACES 读当次快照，不能通过它改房间。
"""


def surface_view(layout, live, objects):
    """Read-only affordances, no suggestion queue or synthetic needs."""
    rid = live.get("active_room_id")
    here = live.get("character_grid")
    if (not ident(rid) or rid == "bathroom" or layout.get("room_id") != rid
            or home_life.private_activity(live) or not world_graph._pair(here)
            or live.get("walking") or live.get("autonomy_paused")
            or (live.get("silent_mode") or {}).get("active")):
        return None
    free = (objects.get("keepsakes") or {}).get("free")
    if not isinstance(free, dict) or tuple(here) not in world_graph._walkable_set(layout):
        return None
    cells = {it["id"]: it.get("interact_cell") for it in layout["items"] if ident(it.get("id"))}
    surfaces = []
    for f in objects.get("fixtures", []):
        uid, key = f.get("uid"), f.get("item_id")
        if f.get("room_id") != rid or not ident(uid) or uid not in free or not ident(key):
            continue
        cell = cells.get(key)
        if not world_graph._pair(cell) or not isinstance(free[uid], list):
            continue
        route = world_graph._single_room_bfs(layout, tuple(here), tuple(cell))
        if route:
            slots = [n for n in (1, 2) if n in free[uid]]
            surfaces.append(dict(uid=uid, item_id=key, steps=len(route)-1, free=slots))
    surfaces.sort(key=lambda r: (r["steps"], r["uid"]))
    return dict(room_id=rid, nearby_free=sum(len(s["free"]) for s in surfaces if s["steps"]<=2),
                surfaces=surfaces[:24], partial=len(surfaces)>24)
