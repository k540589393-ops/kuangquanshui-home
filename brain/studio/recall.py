"""Optional recall on ordinary planning turns. No model, clock, room or archive writes."""
from __future__ import annotations

from datetime import datetime
import re

import home_life
from .experience_links import add_readback_context
from .planning import _MAX_RELEVANT_MEMORIES

PROMPT = """
recent_room_facts.recall 是旧经历的线索，正文在 relevant_memories。相同物件编号不保证实物或现状相同，历史结果也不代表你的喜好。可忽略，未找到只表示本次没查到。
若自己想再看看某件物品的往事，可在原决定顶层附 recall={"object_id":"当前 existing_items 的 id"}，或 recall={"event_id":"本轮 relevant_memories 的事件编号"} 翻找同一物件更早的经历。下次普通思考时再看，不用改变行动、发言或引用。只想回想也可以照常休息。
"""
_ID = re.compile(r"[a-zA-Z0-9_.:-]{1,100}")
_RESULTS = ("status", "actual", "outcome", "effect", "contact")


def _id(value):
    return value if isinstance(value, str) and _ID.fullmatch(value) else ""


def _object(row):
    value = _id(row.get("object_id") or row.get("item"))
    return "" if value in ("custom", "shower", "toilet", "use_toilet") else value


def _time(value):
    try:
        return datetime.fromisoformat(value).timestamp()
    except (ValueError, TypeError, OSError, OverflowError):
        return None


def _stamp(row):
    return _time(row.get("ended") or row.get("started") or row.get("day"))


def _usable(row):
    return (isinstance(row, dict) and not home_life._is_excluded_source(row)
            and row.get("visibility") not in ("local", "private")
            and row.get("record_eligible") is not False and not row.get("readback_conflict")
            and not row.get("isolated") and not row.get("private_period")
            and _id(row.get("event_id")) and _object(row)
            and any(row.get(k) not in (None, "") for k in _RESULTS))


def _request(choice, payload):
    if not isinstance(choice, dict) or len(choice) != 1:
        return None
    obj = _id(choice.get("object_id"))
    if obj:
        for it in payload.get("existing_items", []):
            if obj == it.get("id") and not home_life.private_activity({"item_type": it.get("type")}) and _object({"item": obj}):
                return {"object_id": obj}
    event = _id(choice.get("event_id"))
    if event:
        for f in payload["recent_room_facts"]["relevant_memories"]:
            if f.get("event_id") == event and _usable(f) and _stamp(f) is not None:
                return {"object_id": _object(f), "before": _stamp(f), "anchor": event}
    return None


def receipt(payload, choice):
    """Only a validated pivot and a delivery receipt, never a citation or copied prose."""
    view = payload["recent_room_facts"]["recall"]
    result = {"shown": view["event_ids"], "mode": view["mode"]}
    if view.get("object_id"):
        result["object_id"] = view["object_id"]
    req = _request(choice, payload)
    if req:
        result["request"] = req
    return result


def _previous(history, isolated, now):
    recent = []
    for row in reversed(history):
        if (not isinstance(row, dict) or row.get("trigger_source") != "scheduled_heartbeat"
                or row.get("decided_by") != "kuangquanshui_llm" or row.get("degraded")
                or bool(row.get("isolated")) != isolated):
            continue
        refs = row.get("references")
        r = refs.get("recall") if isinstance(refs, dict) else None
        if not isinstance(r, dict) or not isinstance(r.get("shown"), list) or len(r["shown"]) > 2:
            continue
        if not all(_id(eid) for eid in r["shown"]) or (r.get("object_id") and not _id(r["object_id"])):
            continue
        when = _time(row.get("timestamp"))
        if when is None or not 0 <= now-when <= 86400:
            continue
        recent.append((when, r))
        if len(recent) == 12:
            break
    return recent


def _cues(payload, recent, now):
    facts = payload["recent_room_facts"]
    # Never keep a finished activity alive just because its last pose lingers.
    if payload.get("activity_in_progress") and payload.get("current_item_id"):
        yield _id(payload["current_item_id"]), "current_object"
    for f in reversed(facts["recent_local_experiences"]):
        if (_usable(f) and f.get("actual") != "watch_cat" and _stamp(f) is not None
                and 0 <= now-_stamp(f) < 1200 and (not recent or _stamp(f) > recent[0][0])):
            yield _object(f), "recent_encounter"
            break
    for wish in payload.get("wishes") or []:
        if (isinstance(wish, dict) and wish.get("status", "active") == "active"
                and isinstance(wish.get("target_items"), list)):
            for obj in (wish.get("target_items") or [])[:4]:
                yield _id(obj), "active_wish"
    for p in payload.get("long_term_projects") or []:
        if (isinstance(p, dict) and p.get("status") == "active"
                and isinstance(p.get("linked_experience_ids"), list)):
            linked = p["linked_experience_ids"]
            for f in facts["relevant_memories"]:
                if _usable(f) and f["event_id"] in linked:
                    yield _object(f), "project_link"


def prepare(base, payload, pool, history, now_iso, isolated):
    """Search only this turn's scoped data, then insert at most two grounded results."""
    facts = payload["recent_room_facts"]
    retrieval = facts["memory_retrieval"]
    now = _time(now_iso)
    if now is None:
        return
    recent = _previous(history, isolated, now)
    request = recent[0][1].get("request") if recent else None
    if (not isinstance(request, dict) or not _object(request)
            or not isinstance(request.get("before", now), (int, float))):
        request = None
    view = {"mode": "available", "event_ids": []}
    facts["recall"] = view
    # The original archive preview repeats many visits, including overflow. Keep
    # batch metadata only here. The complete selected bodies live in one place.
    for batch in retrieval["scoped_by_kind"].get("home_experience", {}).get("items", []):
        if "facts" in batch:
            batch.setdefault("total_facts_count", len(batch["facts"]))
            del batch["facts"]
            batch.pop("truncated_facts_count", None)
        batch.pop("event_ids", None)
    if not pool or retrieval["status"] != "online" or retrieval["by_kind_status"].get("home_experience") != "retrieved":
        view["mode"] = "unavailable"
        return
    blocked = {r.get("object_id") for _, r in recent if r.get("shown")}
    if request:
        cues = [(_object(request), "requested")]
        cutoff = min(now, request.get("before", now))
    else:
        cues = [(o, why) for o, why in _cues(payload, recent, now) if o and o not in blocked]
        cutoff = _time(now_iso[:10])
    if not cues or cutoff is None:
        return
    # Repeated rows from different batches must not be merged into a new outcome.
    # One object per cue, and a hard bound even on a damaged wish list.
    cues = list(dict.fromkeys(cues))[:16]
    targets = {o for o, _ in cues if o}
    candidates = {}
    ambiguous = set()
    for row in pool(targets):
        if not _usable(row) or _object(row) not in targets:
            continue
        eid = row["event_id"]
        if eid in candidates and candidates[eid] != row:
            ambiguous.add(eid)
        candidates[eid] = row
    add_readback_context(base, list(candidates.values()))
    current = facts["relevant_memories"]
    local_ids = {f.get("event_id") for f in facts["recent_local_experiences"]}
    for f in current:
        eid = f.get("event_id")
        if eid in candidates and (f.get("readback_conflict") or _object(f) != _object(candidates[eid])
                or any(f[k] != candidates[eid][k] for k in _RESULTS if k in f and k in candidates[eid])):
            ambiguous.add(eid)
    seen = {eid for _, r in recent for eid in r.get("shown", [])}
    for obj, reason in cues:
        eligible = [f for eid, f in candidates.items() if _object(f) == obj and eid not in ambiguous
                    and not f.get("readback_conflict") and _stamp(f) is not None and _stamp(f) < cutoff
                    and (not request or eid != request.get("anchor"))
                    and (request or (eid not in local_ids and eid not in seen))]
        if not eligible:
            continue
        eligible.sort(key=_stamp, reverse=True)
        selected = [eligible[0]]
        if request and len(eligible) > 1:
            first = selected[0]
            selected.append(next((f for f in eligible[1:] if any(
                k in first and k in f and first[k] != f[k] for k in _RESULTS)), eligible[1]))
        ids = [f["event_id"] for f in selected]
        view.update(mode=reason, object_id=obj, event_ids=ids)
        # Keep the highest-ranked current evidence. Only the tail can make room.
        extra = [f for f in selected if not any(x.get("event_id") == f["event_id"] for x in current)]
        for f in extra:
            if len(current) >= _MAX_RELEVANT_MEMORIES:
                idx = next(i for i in reversed(range(len(current))) if current[i].get("event_id") not in ids)
                current.pop(idx)
            current.append(f)
        included = [f["event_id"] for f in current if f.get("event_id")]
        indexed = retrieval["included_event_ids"] + retrieval["indexed_only_event_ids"]
        retrieval["included_event_ids"] = retrieval["retrieved_event_ids"] = included
        retrieval["indexed_only_event_ids"] = [e for e in indexed if e not in included][:64]
        return
    if request:
        view["mode"] = "no_match"
