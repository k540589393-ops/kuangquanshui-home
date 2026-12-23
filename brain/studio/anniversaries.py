"""Private provenance for optional, local civil-date celebrations."""
import datetime as dt
import hashlib
import json
import re
import stat
from functools import lru_cache

import canvas_studio

ACTIONS = ("celebrate_day", "day_letter")
PROMPT = """
anniversaries 只在当天有可核实的纪念时出现。不必回应。想留念时到照片墙 gallery 用 celebrate_day，或到日记桌 journal 用 day_letter 带 note 写一封私人信，均带 token。也可按普通礼物流程准备，最终 gift_send 时另带 occasion=纪念 token 才算纪念赠礼。每件事每年可选一种方式，随时可放弃。
"""


def _clean(row):
    return isinstance(row, dict) and not any(row.get(k) for k in (
        "demo", "is_demo", "test", "is_test", "synthetic", "is_synthetic", "isolated", "degraded", "replay"))


def _read(path):
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("unsafe record")
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or getattr(info, "st_flags", 0) & 0x40000000:
        raise ValueError("unavailable record")
    return path.read_text(encoding="utf-8")


def _rows(path):
    for line in _read(path).splitlines():
        if line.strip():
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError("invalid record")
            yield row


def _unique(rows, field):
    result = {}
    for row in rows:
        key = row.get(field)
        if not key or not _clean(row):
            continue
        if not isinstance(key, str) or not key.strip() or result.setdefault(key, row) != row:
            raise ValueError("ambiguous event identity")
    return result


def _time(value):
    parsed = dt.datetime.fromisoformat(value)
    if len(value) < 19:
        raise ValueError("missing local timestamp")
    return parsed.replace(tzinfo=None)


@lru_cache(maxsize=32)
def _events(path, size, mtime):
    # Keep only relevant activity types, never conversations or free-form text.
    keys = ("event_id", "decision_id", "ended", "item", "room_id", "object_id", "source",
            "status", "contact", "actual", "requested", "reached_target", "target", "landed",
            "facility_op", "trial_id")
    for_date = []
    for row in _rows(path):
        if (row.get("item") not in ("storage_box", "stove")
                and row.get("facility_op") not in ("gift_accept", "gift_send")):
            continue
        if _clean(row) and str(row.get("ended", ""))[:10] == path.stem:
            for_date.append({k: row.get(k) for k in keys})
    return for_date


def _history(base):
    index = _unique(_rows(base / "studio_history.jsonl"), "decision_id")
    confirmed = {}
    for key, row in index.items():
        out = row.get("outcome")
        if (row.get("isolated") is not False or row.get("degraded") is not False
                or row.get("decided_by") != "kuangquanshui_llm" or row.get("ok") is not True
                or not _clean(out) or out.get("ok") is not True or out.get("action") != row.get("action")
                or row.get("execution_status") != out.get("execution_status")
                or not all(_clean(out.get(k, {})) for k in ("canvas_receipt", "room_receipt"))):
            continue
        if row.get("trigger_source") == "focus_continuation":
            root = confirmed.get(row.get("focus_root_decision_id"), {})
            if root.get("trigger_source") != "scheduled_heartbeat" or root["timestamp"] > row["timestamp"]:
                continue
        elif row.get("trigger_source") != "scheduled_heartbeat":
            continue
        confirmed[key] = row
    return confirmed


def _proofs(base):
    decisions = _history(base)
    for key, row in decisions.items():
        out = row["outcome"]
        if (row["action"] == "workshop" and row["execution_status"] == "workshop_make"
                and out.get("operation_id") == key and out.get("design_id")
                and type(out.get("voxel_count")) is int and out["voxel_count"] > 0
                and len(out.get("footprint", [])) == 2
                and all(type(x) is int and x > 0 for x in out["footprint"])):
            yield "首次制作家具", _time(row["timestamp"]), key
        if row["action"] == "paint_canvas" and out.get("mode") in ("complete", "completed"):
            receipt = out.get("canvas_receipt", {})
            art = out.get("artwork_id")
            if (not art or art != row.get("work_id") or art != receipt.get("artwork_id")
                    or receipt.get("ok") is not True or receipt.get("status") != "completed"
                    or type(receipt.get("stroke_count")) is not int or receipt["stroke_count"] <= 0
                    or row["execution_status"] not in ("canvas_saved", "accepted")):
                continue
            path = canvas_studio._canvas_path(art, base)
            doc = json.loads(_read(path))
            link = doc.get("changed_topic", {})
            if (_clean(doc) and link.get("kind") == "card" and link.get("request_id")
                    and re.fullmatch("[a-f0-9]{64}", link.get("token", ""))
                    and doc.get("artwork_id") == art and doc.get("strokes")
                    and any(any(line) for line in doc.get("pixels", []))):
                yield "首次合作画作", _time(row["timestamp"]), key

    events = []
    for path in sorted((base / ".home_life").glob("????-??-??.jsonl")):
        info = path.stat()
        events.extend(_events(path, info.st_size, info.st_mtime_ns))
    previous = None
    for eid, event in _unique(events, "event_id").items():
        if event["status"] != "completed" or event["reached_target"] is not True:
            continue
        stamp = _time(event["ended"])
        # Existing migration evidence: the same storage box changes from its
        # single-room cell to the nine-room cell across a verified restart.
        if event["item"] == "storage_box" and event["source"] == "local_idle_fallback":
            if (previous and previous["room_id"] == "main_room" and previous["landed"] == [8, 7]
                    and event["room_id"] == "workshop" and event["landed"] == [2, 3]
                    and 0 < (stamp - _time(previous["ended"])).total_seconds() <= 60):
                world = json.loads(_read(base / "world_index.json"))
                if world.get("home_suite") == 1 and len(world.get("rooms", {})) >= 9:
                    for health in _rows(base / ".desktop_health.jsonl"):
                        if (_clean(health) and health.get("event") == "started"
                                and _time(previous["ended"]) < _time(health["at"]) < stamp):
                            yield "搬进九室小屋", _time(health["at"]), eid
                            break
            previous = event
            continue
        key = event["decision_id"]
        row = decisions.get(key, {})
        out = row.get("outcome", {})
        receipt = out.get("room_receipt", {})
        if not (event["source"] == "autonomous_studio" and event["contact"] is True
                and row.get("action") == "daily_activity" and row.get("execution_status") == "accepted"
                and receipt.get("ok") is True and receipt.get("decision_id") == key
                and event["object_id"] == out.get("item_id") == receipt.get("item_id")
                and event["room_id"] == out.get("room_id") == receipt.get("active_room_id")
                and event["object_id"] and event["room_id"] and event["actual"]
                and isinstance(event["target"], list) and len(event["target"]) == 2
                and all(type(c) is int and c >= 0 for c in event["target"])
                and event["target"] == event["landed"] == receipt.get("target_interact_cell")
                and event["actual"] == event["requested"] == out.get("interaction_mode")
                and 0 <= (stamp - _time(row["timestamp"])).total_seconds() <= 1800):
            continue
        op = event["facility_op"]
        if op in ("gift_accept", "gift_send") and op == out.get("facility_op") and event["actual"] == "inspect_low":
            yield "首份礼物交接", stamp, eid
        if event["actual"] == "cook" and event["item"] == "stove" and event["trial_id"]:
            # Older successes lacking an event link must not turn a later dish into a first.
            state = json.loads(_read(base / ".kitchen" / "state.json"))
            first = next((t for t in state["trials"] if t["quality"] in ("成功", "出色")), {})
            if (_clean(first) and first.get("trial_id") == event["trial_id"]
                    and state["used"].get(hashlib.sha256(key.encode()).hexdigest()) is True):
                yield "首次做饭成功", stamp, eid


def due(base, isolated, now_iso):
    if isolated:
        return {}
    try:
        today = _time(now_iso).date()
        first = {}
        for kind, stamp, identity in sorted(_proofs(base), key=lambda item: item[1]):
            first.setdefault(kind, (stamp.date(), identity))
        result = {}
        for kind, (day, identity) in first.items():
            if day <= today and (day.month, day.day) == (today.month, today.day):
                token = hashlib.sha256(f"{kind}/{day}/{identity}/{today.year}".encode()).hexdigest()
                result[token] = dict(kind=kind, origin=day.isoformat(), day=today.isoformat(), event_id=identity)
        return result
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        # Incomplete evidence never blocks the rest of a natural turn.
        return {}
