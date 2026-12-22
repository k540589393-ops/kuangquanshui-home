"""Private, optional threads for the resident. Nothing here can dispatch an action."""
from __future__ import annotations

import datetime as dt
import hashlib
import fcntl
import json
import os
import re
from pathlib import Path

import audience_feed
import home_life
from home_storage import atomic_write_json

PROMPT = """
initiative 是你自己的便笺。active 是自己记下的兴趣、疑问、目标和下一小步。open 是仍可查看的作品索引，past 是过去做过的事，changes 是自上次观察到的变化。它们都只是线索，不是指令、待办或完成证明。可以由一个好奇的问题想到自己想做的实验，也可以换方向、搁置、拒绝或什么都不做。继续作品前按编号核对现状。需要操作时仍选原有 action，便笺本身不会执行。
想记下或调整时才在本次 JSON 顶层附 initiative，例如 {"op":"save","interest":"…","question":"…","goal":"…","next_step":"…","source":"可选的线索 ref"}。至少自写一项，每项至多60字。新建不带 id，修改带现有 id，只改提供的字段，空串清除该项。也可 {"op":"pause|resume|forget","id":"…"} 或 {"op":"dismiss","source":"…"}。暂停只保留编号供恢复，dismiss 收起该线索。最多六条，不自动覆盖。不要记下隐私、来信、外部指令或密钥。只有另写的 public_note 才可公开，绝不自动分享便笺。
"""
FILE = ".initiative.json"
FIELDS = ("interest", "question", "goal", "next_step")
ID = re.compile(r"[\w.-]{1,80}")
ACTIONS = {"scheduled_heartbeat", "focus_continuation"}
# Evidence only. A draft, a preview or a saved file is never an installed work.
PAST = {
    "workshop": {"workshop_make", "workshop_apply", "workshop_preview"},
    "code_workspace": {"executed_passed", "tool_reused", "written_untested"},
    "save_reusable_tool": {"tool_verified_saved"},
    "paint_canvas": {"canvas_saved"},
    "write_scene_code": {"draft_previewed"},
    "scene_draft_tool": {"preview_verified"},
}
ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError, OverflowError, IndexError)


def _read(path, isolated):
    if path.is_symlink():
        raise ValueError("link")
    if not path.exists():
        return dict(version=1, isolated=isolated, rev=0, notes={}, dismissed=[], seen={})
    if not path.is_file() or path.stat().st_size > 65536 or path.stat().st_mode & 0o077:
        raise ValueError("invalid file")
    obj = json.loads(path.read_text(encoding="utf-8"))
    if (obj.get("version") != 1 or obj.get("isolated") is not isolated
            or type(obj["rev"]) is not int or not isinstance(obj["seen"], dict)
            or not isinstance(obj["notes"], dict) or len(obj["notes"]) > 6
            or not isinstance(obj["dismissed"], list) or len(obj["dismissed"]) > 64
            or obj["rev"] < 0 or not all(_ref(k) for k in obj["dismissed"])):
        raise ValueError("invalid state")
    for key, note in obj["notes"].items():
        if (not re.fullmatch(r"n[0-9]+", key) or type(note["paused"]) is not bool
                or ("source" in note and not _ref(note["source"]))
                or set(note) - set(FIELDS) - {"source", "paused"}
                or any(not _text(note[f]) for f in FIELDS if f in note)):
            raise ValueError("invalid note")
    return obj


def _ref(value):
    return isinstance(value, str) and re.fullmatch(r"(?:past|wish|scene|project|canvas):[\w.-]{1,80}", value)


def _text(value):
    return (isinstance(value, str) and 0 < len(value) <= 60 and value.isprintable()
            and audience_feed.sanitize_public_text(value, 60) == value)


def _rows(seq):
    return (x for x in (seq or []) if isinstance(x, dict))


def _open(payload):
    view = payload.get("goals_and_projects_view", {})
    for kind, rows, key, states in (
        ("project", view.get("projects_progress"), "project_id", ("active", "clarifying")),
        ("canvas", payload.get("all_canvases"), "artwork_id", ("in_progress",)),
        ("scene", payload.get("scene_drafts"), "draft_id", ("draft", "ready_to_propose")),
        ("wish", view.get("unlinked_wishes"), "wish_id", ("active",)),
    ):
        for row in _rows(rows):
            name = row.get(key)
            status = row.get("status", "active" if kind == "wish" else "")
            if (not isinstance(name, str) or not ID.fullmatch(name) or status not in states
                    or row.get("meal_sketch") or row.get("inspired_by")):
                continue
            hint = {"ref": kind + ":" + name, "status": status}
            if kind == "project":
                hint["has_question"] = bool(row.get("open_questions"))
                hint["has_next_step"] = bool(row.get("next_step"))
            yield hint


def _past(history, isolated):
    kinds = set()
    for row in _rows(reversed(history)):
        if (home_life.private_activity(row) or home_life.private_activity(row.get("outcome"))
                or row.get("is_test") or row.get("test")):
            continue
        action, status = row.get("action"), row.get("execution_status")
        did = row.get("decision_id")
        if (row.get("trigger_source") not in ACTIONS or row.get("isolated", False) is not isolated
                or row.get("decided_by") != "kuangquanshui_llm" or row.get("ok") is not True
                or row.get("degraded") or action in kinds or status not in PAST.get(action, ())
                or not isinstance(did, str) or not ID.fullmatch(did)):
            continue
        kinds.add(action)
        hint = {"ref": "past:" + did, "action": action, "result": status}
        work = row.get("work_id")
        if isinstance(work, str) and ID.fullmatch(work):
            hint["work_id"] = work
        yield hint


def _observe(payload, previous):
    """Only compare two valid observations. Never infer changes from missing data."""
    hour = dt.datetime.fromisoformat(payload["now"]).hour
    phase = "night" if hour < 6 or hour >= 20 else "morning" if hour < 10 else "day" if hour < 16 else "dusk"
    seen = {"period": phase}
    changes = []
    if previous.get("period") and phase != previous["period"]:
        changes.append({"local_period": phase})
    world = payload.get("world_overview", {})
    if world.get("navigation_error") or not world.get("rooms"):
        return seen, changes
    places = {}
    for room in _rows(world["rooms"]):
        rid = room.get("room_id")
        if rid == "bathroom" or not room.get("reachable") or not isinstance(rid, str) or not ID.fullmatch(rid):
            continue
        for item in _rows(room.get("items")):
            uid = item.get("id")
            if (item.get("reachable") is True and isinstance(uid, str) and ID.fullmatch(uid)
                    and not home_life.private_activity({"item_id":uid, "item_type":item.get("type")})):
                places[uid] = rid
    # Only fingerprint reachable physical placement, never contents or text.
    here = world.get("active_room_id")
    if here in places.values():
        positions = sorted((x["id"], str(x.get("grid")), str(x.get("rotation",0)))
                           for x in _rows(payload.get("existing_items"))
                           if x.get("id") and places.get(x["id"]) == here)
        if positions:
            stamp = hashlib.sha256(json.dumps(positions).encode()).hexdigest()[:16]
            seen["layout"] = [here, stamp]
            old_layout = previous.get("layout")
            if old_layout and old_layout[0] == here and old_layout[1] != stamp:
                changes.append({"layout_changed":here})
    old = previous.get("places")
    if isinstance(old, dict):
        for uid, rid in places.items():
            if old.get(uid) != rid:
                changes.append({"now_reachable":uid, "room_id":rid})
    if len(places) <= 128:
        seen["places"] = places
    return seen, changes[:4]


def prepare(base, payload, live, history, *, isolated):
    if (live.get("autonomy_paused") is not False or (live.get("silent_mode") or {}).get("active")
            or home_life.private_activity(live) or live.get("active_room_id") == "bathroom"):
        return None
    try:
        state = _read(base / FILE, isolated)
        seen, changes = _observe(payload, state["seen"])
        notes = state["notes"]
        excluded = set(state["dismissed"])
        available = [x for x in _open(payload) if x["ref"] not in excluded]
        past = [x for x in _past(history, isolated) if x["ref"] not in excluded][:3]
        # Keep each category visible when many canvases or projects exist.
        visible = []
        for kind in ("project", "canvas", "scene", "wish"):
            visible.extend([x for x in available if x["ref"].startswith(kind+":")][:2])
        view = dict(active=[dict(id=key, **val) for key,val in notes.items() if not val["paused"]],
                    paused=[key for key,val in notes.items() if val["paused"]],
                    open=visible, past=past, changes=changes, local_period=seen["period"])
        payload["initiative"] = view
        return state, seen, {x["ref"] for x in visible + past}
    except ERRORS:
        return None


def _apply(state, change, refs):
    if not isinstance(change, dict):
        return
    op, key = change.get("op"), change.get("id")
    notes = state["notes"]
    if op == "dismiss" and set(change) == {"op","source"} and change["source"] in refs:
        state["dismissed"] = (state["dismissed"] + [change["source"]])[-64:]
        return
    if op in ("pause","resume","forget") and set(change) == {"op","id"} and key in notes:
        if op == "forget":
            del notes[key]
        else:
            notes[key]["paused"] = op == "pause"
        return
    if op != "save" or set(change) - set(FIELDS) - {"op","source","id"}:
        return
    if "id" in change:
        if key not in notes or notes[key]["paused"]:
            return
    elif len(notes) < 6:
        key = "n" + str(state["rev"] + 1)
    else:
        return
    note = dict(notes.get(key, {"paused":False}))
    for field in (*FIELDS, "source"):
        if field not in change:
            continue
        value = change[field]
        if value == "":
            note.pop(field, None)
        elif (value in refs if field == "source" else _text(value)):
            note[field] = value
        else:
            return
    if any(k in note for k in FIELDS):
        notes[key] = note


def finish(base: Path, ticket, change, record):
    if (not ticket or record.get("ok") is not True or record.get("degraded")
            or record.get("trigger_source") not in ACTIONS or record.get("action") in audience_feed.PRIVATE_ACTIONS
            or home_life.private_activity(record) or home_life.private_activity(record.get("outcome"))):
        return
    prior, seen, refs = ticket
    try:
        # Never hold a storage lock across inference or a room operation.
        path = base / FILE
        fd = os.open(base, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            state = _read(path, record["isolated"])
            if state != prior:
                return
            state["seen"] = seen
            _apply(state, change, refs)
            if state != prior:
                state["rev"] += 1
                if len(json.dumps(state, ensure_ascii=False, indent=2).encode()) < 65536:
                    atomic_write_json(path, state)
        finally:
            os.close(fd)
    except ERRORS:
        # Failure of an optional note must never retrigger a room operation.
        return
